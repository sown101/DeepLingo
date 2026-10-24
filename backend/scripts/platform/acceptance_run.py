"""M1 acceptance run: preflight, reconciliation and cleanup of one run's scope. Operator entry point; no AI call is made here.

- `preflight`: read-only. Checks the configuration the runtime will use (the settings validator has already refused the
  unsafe ones) and, with a DSN, the database facts: the scope kind is admitted, the budget RPCs exist, and no scope of this
  run exists yet. Writes preflight.json outside the repository.
- `reconcile`: read-only. Reads the run's journal and its one scope's ledger rows, classifies them, and writes
  accounting.json next to the journal.
- `cleanup`: from the journal folder only. Refuses without accounting.json; refuses while any call of the run is reserved;
  takes a snapshot, plans the run's scope with the enforce cleanup gate, then cleans it up. An unclear accounting needs
  --accept-unclear, which the owner gives after reading the report.

Every file lives outside the repository. The DSN is read from DEEPLINGO_ENFORCE_DSN and never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.platform import acceptance_reconcile
from scripts.platform.ai_cost_enforce_db import BudgetRows
from scripts.platform import smoke_ai_cost_enforce_cleanup as cleanup_cli

RUN_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
RPCS = ("ensure_ai_budget_scope", "reserve_ai_budget", "settle_ai_budget", "release_ai_budget")
CONSTRAINT = "ai_budget_scopes_kind_check"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"check": name, "ok": bool(ok), "detail": detail}


def preflight_checks(*, settings: Any, run_dir: Path, repo_root: Path, conn_facts: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The configuration checks. The settings validator refuses the unsafe values at startup; these checks say what the run
    will use, so the operator can compare it with the design before any send."""
    run_id = str(getattr(settings, "ACCEPTANCE_RUN_ID", ""))
    journal = Path(str(getattr(settings, "ACCEPTANCE_JOURNAL_PATH", "")) or ".")
    checks = [
        _check("run id is a UUID", bool(RUN_ID.match(run_id)), run_id or "unset"),
        _check("isolated runtime", bool(getattr(settings, "ACCEPTANCE_ISOLATED", False)), "ACCEPTANCE_ISOLATED"),
        _check("ledger mode is enforce", getattr(settings, "AI_COST_LEDGER_MODE", "") == "enforce", "AI_COST_LEDGER_MODE"),
        _check("cap within one run", 0 < float(getattr(settings, "ACCEPTANCE_CAP_USD", 0)) <= 0.5,
               f"{getattr(settings, 'ACCEPTANCE_CAP_USD', None)} USD"),
        _check("provider is gemini", getattr(settings, "AI_PROVIDER", "") == "gemini", str(getattr(settings, "AI_PROVIDER", ""))),
        _check("transcript source is caption_track", getattr(settings, "CONTENT_TRANSCRIPT_SOURCE", "") == "caption_track",
               str(getattr(settings, "CONTENT_TRANSCRIPT_SOURCE", ""))),
        _check("realtime companion is off", not getattr(settings, "COMPANION_REALTIME_ENABLED", True), "COMPANION_REALTIME_ENABLED"),
        _check("journal lives outside the repository", _outside(journal, repo_root), str(journal)),
        _check("run folder lives outside the repository", _outside(run_dir, repo_root), str(run_dir)),
    ]
    if conn_facts is None:
        checks.append(_check("database facts read", False, "no DSN: the database checks did not run"))
    else:
        checks += [
            _check("scope kind acceptance_run is admitted", conn_facts.get("kind_admitted", False), CONSTRAINT),
            _check("budget RPCs present", set(RPCS) <= set(conn_facts.get("rpcs", [])), "four RPCs"),
            _check("no scope exists for this run yet", conn_facts.get("scopes_for_run", 1) == 0,
                   f"{conn_facts.get('scopes_for_run')} scopes"),
        ]
    return checks


def _outside(path: Path, repo_root: Path) -> bool:
    try:
        path.resolve().relative_to(repo_root.resolve())
    except ValueError:
        return True
    return False


def read_journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"no journal at {path}; nothing to reconcile")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _conn_facts(conn: Any, run_id: str) -> dict[str, Any]:  # pragma: no cover - needs the real database
    with conn.cursor() as cur:
        cur.execute("select pg_get_constraintdef(c.oid) from pg_constraint c join pg_class t on t.oid = c.conrelid "
                    "join pg_namespace n on n.oid = t.relnamespace where n.nspname = 'v3' and t.relname = 'ai_budget_scopes' "
                    "and c.conname = %s", (CONSTRAINT,))
        row = cur.fetchone()
        cur.execute("select proname from pg_proc join pg_namespace n on n.oid = pronamespace "
                    "where n.nspname = 'v3' and proname = any(%s)", (list(RPCS),))
        rpcs = [r[0] for r in cur.fetchall()]
        cur.execute("select count(*) from v3.ai_budget_scopes where kind = 'acceptance_run' and scope_key = %s::uuid",
                    (run_id,))
        scopes = cur.fetchone()[0]
    return {"kind_admitted": bool(row and "acceptance_run" in row[0]), "rpcs": rpcs, "scopes_for_run": scopes}


def _rows(conn: Any, run_id: str) -> list[dict[str, Any]]:  # pragma: no cover - needs the real database
    with conn.cursor() as cur:
        cur.execute("select c.id::text as id, s.id::text as scope_id, c.kind, c.provider, c.model, c.state, "
                    "c.reserved_usd, c.charged_usd, c.actual_usd, c.http_status, c.bound_violation, c.settle_conflict, c.late_actual_usd "
                    "from v3.ai_cost_calls c join v3.ai_budget_scopes s on s.id = c.scope_id "
                    "where s.kind = 'acceptance_run' and s.scope_key = %s::uuid", (run_id,))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def write_pre_run_snapshot(run_dir: Path, state: dict[str, Any], ok: bool) -> str:
    """The pre-run snapshot is written only when preflight passes, and once: a later preflight never replaces it. The planner
    protects every scope in it, so a replaced snapshot would silently change what cleanup may delete."""
    path = run_dir / "pre_run_snapshot.json"
    if not ok:
        return "not written: preflight did not pass"
    if path.exists():
        return "kept: the first passing preflight's snapshot is never replaced"
    run_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
    return "written"


def cmd_preflight(args: argparse.Namespace) -> int:  # pragma: no cover - reads the live settings and database
    from app.platform.config import settings

    run_dir = Path(args.out) / args.run_id
    conn_facts = None
    state = None
    dsn = os.environ.get(cleanup_cli.DSN_ENV, "")
    if dsn:
        conn = cleanup_cli.connect(args.expected_host, args.project_ref)
        try:
            conn_facts = _conn_facts(conn, args.run_id)
            state = BudgetRows(conn).read_state()
        finally:
            conn.rollback()
            conn.close()
    checks = preflight_checks(settings=settings, run_dir=run_dir, repo_root=cleanup_cli.REPO_ROOT, conn_facts=conn_facts)
    ok = all(c["ok"] for c in checks)
    snapshot = (write_pre_run_snapshot(run_dir, state, ok) if state is not None
                else "not written: no database was read")
    report = {"run_id": args.run_id, "at": _now(), "checks": checks, "ok": ok, "pre_run_snapshot": snapshot}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "preflight.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 2


def cmd_reconcile(args: argparse.Namespace) -> int:  # pragma: no cover - reads the live database
    from app.platform.config import settings

    journal = Path(args.journal)
    events = read_journal(journal)
    conn = cleanup_cli.connect(args.expected_host, args.project_ref)
    try:
        rows = _rows(conn, args.run_id)
    finally:
        conn.rollback()
        conn.close()
    report = acceptance_reconcile.reconcile(run_id=args.run_id, cap_usd=float(settings.ACCEPTANCE_CAP_USD),
                                            events=events, rows=rows)
    out = journal.parent / "accounting.json"
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))
    return report["exit_code"]


def _run_rows_left(run_id: str, expected_host: str, project_ref: str) -> int:  # pragma: no cover - needs the database
    conn = cleanup_cli.connect(expected_host, project_ref)
    try:
        with conn.cursor() as cur:
            cur.execute("select count(*) from v3.ai_budget_scopes where kind = 'acceptance_run' and scope_key = %s::uuid",
                        (run_id,))
            scopes = cur.fetchone()[0]
            cur.execute("select count(*) from v3.ai_cost_calls c join v3.ai_budget_scopes s on s.id = c.scope_id "
                        "where s.kind = 'acceptance_run' and s.scope_key = %s::uuid", (run_id,))
            calls = cur.fetchone()[0]
        return scopes + calls
    finally:
        conn.rollback()
        conn.close()


def cmd_cleanup(args: argparse.Namespace) -> int:  # pragma: no cover - runs the enforce cleanup gate against the database
    run_dir = Path(args.out) / args.run_id
    accounting_path = run_dir / "accounting.json"
    if not accounting_path.exists():
        raise SystemExit("reconcile the run first: cleanup needs its accounting; nothing was deleted")
    accounting = json.loads(accounting_path.read_text(encoding="utf-8"))
    if accounting["counts"]["definite"]:
        raise SystemExit("the run has definite issues; cleanup refuses them")
    if accounting["status"] != "completed" and not args.accept_unclear:
        raise SystemExit(f"the run is {accounting['status']}; the owner accepts its unclear issues with --accept-unclear")
    pre_run = run_dir / "pre_run_snapshot.json"
    if not pre_run.exists():
        raise SystemExit("no pre-run snapshot: the run was not preflighted against the database; nothing was deleted")
    plan = run_dir / "plan.json"
    base = ["--expected-host", args.expected_host, "--project-ref", args.project_ref]
    cleanup_cli.main(["plan", *base, "--snapshot", str(pre_run), "--plan", str(plan), "--acceptance-id", args.run_id])
    planned = json.loads(plan.read_text(encoding="utf-8")).get("scopes", {})
    if not planned:
        raise SystemExit("the planner found no scope of this run; nothing was deleted")
    code = cleanup_cli.main(["cleanup", *base, "--snapshot", str(pre_run), "--plan", str(plan)])
    left = _run_rows_left(args.run_id, args.expected_host, args.project_ref)
    if left:
        raise SystemExit(f"cleanup returned {code} but {left} row(s) of the run remain; the run is not clean")
    print(json.dumps({"run_id": args.run_id, "scopes_planned": len(planned), "rows_remaining": 0}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "reconcile", "cleanup"):
        p = sub.add_parser(name)
        p.add_argument("--run-id", required=True)
        p.add_argument("--expected-host", required=True)
        p.add_argument("--project-ref", required=True)
        if name == "preflight":
            p.add_argument("--out", required=True, help="a folder outside the repository")
        if name == "reconcile":
            p.add_argument("--journal", required=True, help="the run's journal file, outside the repository")
        if name == "cleanup":
            p.add_argument("--out", required=True)
            p.add_argument("--accept-unclear", action="store_true")
    args = parser.parse_args(argv)
    return {"preflight": cmd_preflight, "reconcile": cmd_reconcile, "cleanup": cmd_cleanup}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

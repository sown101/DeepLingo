"""M2.3c enforce run, end to end: preflight, run, reconcile and cleanup from a saved manifest.

Steps, in order, each a separate command:
- `preflight`: read-only checks on the environment, the project, the price table, the RPCs and the open work. Writes a
  report. Any failed check refuses; nothing is run.
- `run`: requires `--confirm-run-id` equal to `--run-id`. Re-runs the preflight, saves the manifest BEFORE the snapshot,
  takes the snapshot, runs the four cases through the app's recording client (enforce mode) with the journal and the
  run's own caps, and saves the run's results into the manifest.
- `reconcile`: reads the journal and the ledger rows of the run's keys, and reports accounting apart from the verdict.
- `cleanup`: from the saved manifest only: plans the trial's identity if not planned, then cleans up in one transaction.

Every file lives outside the repository. The run ID names every file of the run. Live wiring (the Supabase client, the
provider transport, the key) is used only by `run`, and `run` refuses without `--confirm-run-id`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform import smoke_ai_cost_enforce_cleanup as cleanup_cli
from scripts.platform.ai_cost_enforce_db import BudgetRows, same_project
from scripts.platform.ai_cost_enforce_journal import Journal, Caps
from scripts.platform.ai_cost_enforce_runner import CASES, run_cases

RUN_ID = re.compile(r"^m23c-[a-z0-9-]{6,40}$")
RPCS = ("ensure_ai_budget_scope", "reserve_ai_budget", "settle_ai_budget", "release_ai_budget")
OPEN_INTENT_STATES = ("pending", "dispatched", "running")
# The package ceilings for one run (approved with the runbook); a run may ask for less, never more.
PACKAGE_MAX_REQUESTS = 8
PACKAGE_MAX_USD = 0.05


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _run_dir(out: str, run_id: str) -> Path:
    if not RUN_ID.match(run_id):
        raise SystemExit(f"run id {run_id!r} is not in the form m23c-<name>")
    directory = cleanup_cli.outside_repository(out) / run_id
    return directory


def check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"check": name, "ok": bool(ok), "detail": detail}


def preflight_checks(*, env: dict[str, str], settings: dict[str, Any], rows: BudgetRows | None, conn_info: dict[str, Any],
                     args: argparse.Namespace) -> list[dict[str, Any]]:
    """The checks a run needs before anything has effect. `settings` holds the AI settings the app will use; `conn_info`
    holds the connected database's facts (host, project, RPC names, columns, open intents) read read-only."""
    checks = []
    url, dsn = env.get(cleanup_cli.URL_ENV, ""), env.get(cleanup_cli.DSN_ENV, "")
    checks.append(check("run id", bool(RUN_ID.match(args.run_id)), args.run_id))
    checks.append(check("caps within the package ceilings",
                        0 < args.max_requests <= PACKAGE_MAX_REQUESTS and 0 < args.max_usd <= PACKAGE_MAX_USD,
                        f"{args.max_requests} requests, {args.max_usd} USD (ceilings {PACKAGE_MAX_REQUESTS}, {PACKAGE_MAX_USD})"))
    checks.append(check("model is the one the app uses", settings.get("model") == args.model,
                        f"settings {settings.get('model')!r}, package {args.model!r}"))
    checks.append(check("price table names the model and version",
                        args.model in settings.get("priced_models", []) and settings.get("price_version") == args.price_version,
                        f"price_version {settings.get('price_version')!r}, package {args.price_version!r}"))
    checks.append(check("AI base URL is the one the package names", settings.get("base_url") == args.ai_base_url,
                        f"settings {settings.get('base_url')!r}"))
    if not url or not dsn:
        checks.append(check("connection strings set", False, f"set {cleanup_cli.URL_ENV} and {cleanup_cli.DSN_ENV}"))
        return checks
    try:
        same_project(url, dsn, args.project_ref)
        checks.append(check("both channels name the project", True, args.project_ref))
    except SystemExit as exc:
        checks.append(check("both channels name the project", False, str(exc)))
        return checks
    checks.append(check("connected to the expected host", conn_info.get("host") == args.expected_host,
                        f"connected to {conn_info.get('host')!r}"))
    missing = [r for r in RPCS if r not in conn_info.get("rpcs", [])]
    checks.append(check("budget RPCs present", not missing, f"missing {missing}" if missing else "all four present"))
    checks.append(check("call rows carry the work key", conn_info.get("has_work_key", False), "v3.ai_cost_calls.work_key"))
    checks.append(check("no open work intents on the project", conn_info.get("open_intents", 1) == 0,
                        f"{conn_info.get('open_intents')} open"))
    return checks


def _settings_facts() -> dict[str, Any]:  # pragma: no cover - reads the live configuration
    from app.platform.config import settings
    from app.platform.llm.pricing import parse_price_table

    table = parse_price_table(settings.AI_COST_PRICES) if settings.AI_COST_PRICES else {}
    version = next(iter(table.values())).price.price_version if table else None
    return {"model": settings.AI_EXTRACTION_MODEL, "priced_models": list(table), "price_version": version,
            "base_url": settings.AI_BASE_URL}


def _database_facts(dsn: str) -> dict[str, Any]:  # pragma: no cover - needs the real database
    import psycopg2

    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("select inet_server_addr()::text, current_setting('server_version_num')")
            cur.execute("select proname from pg_proc join pg_namespace n on n.oid = pronamespace "
                        "where n.nspname = 'v3' and proname = any(%s)", (list(RPCS),))
            rpcs = [r[0] for r in cur.fetchall()]
            cur.execute("select count(*) from information_schema.columns where table_schema='v3' "
                        "and table_name='ai_cost_calls' and column_name='work_key'")
            has_work_key = cur.fetchone()[0] == 1
            cur.execute("select count(*) from v3.video_work_intents where state = any(%s)", (list(OPEN_INTENT_STATES),))
            open_intents = cur.fetchone()[0]
        return {"host": conn.info.host, "rpcs": rpcs, "has_work_key": has_work_key, "open_intents": open_intents}
    finally:
        conn.rollback()
        conn.close()


def cmd_preflight(args: argparse.Namespace) -> int:  # pragma: no cover - the live checks are exercised by the package
    run_dir = _run_dir(args.out, args.run_id)
    settings_facts = _settings_facts()
    conn_info = _database_facts(os.environ[cleanup_cli.DSN_ENV])
    checks = preflight_checks(env=dict(os.environ), settings=settings_facts, rows=None, conn_info=conn_info, args=args)
    report = {"run_id": args.run_id, "at": _now(), "checks": checks, "ok": all(c["ok"] for c in checks)}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "preflight.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 2


# --- accounting: pure, from the journal and the ledger rows ---------------------------------------------------------

def account(events: list[dict[str, Any]], rows: list[dict[str, Any]], *, price_version: str) -> dict[str, Any]:
    """Reconciliation of one run, apart from the verdict. Issues are listed, never folded into a pass."""
    issues: list[str] = []
    by_case: dict[str, dict[str, Any]] = {}
    keys = {e["key"]: e["case"] for e in events if e["event"] == "case_end"}
    for event in events:
        case = event.get("case")
        if case is None:
            continue
        bucket = by_case.setdefault(case, {"intents": 0, "provider_sends": 0, "answered": 0, "provider_errors": 0,
                                           "refused": 0, "unknown_outcomes": 0, "tokens_answered": 0})
        if event["event"] == "intent":
            bucket["intents"] += 1
        elif event["event"] == "provider_send":
            bucket["provider_sends"] += 1
        elif event["event"] == "provider_answer":
            bucket["answered"] += 1
            usage = event.get("usage") or {}
            bucket["tokens_answered"] += int(usage.get("total_tokens") or 0)
        elif event["event"] == "provider_error":
            bucket["provider_errors"] += 1
        elif event["event"] == "refused":
            bucket["refused"] += 1
        elif event["event"] == "unknown_outcome":
            bucket["unknown_outcomes"] += 1
    rows_by_case: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        case = keys.get(str(row.get("work_key")))
        if case is None:
            issues.append(f"ledger row {row.get('id')} is under a key this run did not record")
            continue
        rows_by_case.setdefault(case, []).append(row)
    for case, bucket in by_case.items():
        case_rows = rows_by_case.get(case, [])
        states = {s: sum(1 for r in case_rows if r["state"] == s) for s in ("reserved", "settled", "released", "expired")}
        bucket.update(calls=len(case_rows), states=states,
                      reserved_usd=round(sum(float(r["reserved_usd"]) for r in case_rows), 8),
                      charged_usd=round(sum(float(r["charged_usd"] or 0) for r in case_rows), 8),
                      actual_usd=round(sum(float(r["actual_usd"] or 0) for r in case_rows), 8),
                      unknown_cost_calls=sum(1 for r in case_rows if r["state"] == "settled" and r["actual_usd"] is None),
                      overruns=sum(1 for r in case_rows if r.get("bound_violation")),
                      settle_conflicts=sum(1 for r in case_rows if r.get("settle_conflict")),
                      late_actuals=sum(1 for r in case_rows if r.get("late_actual_usd") is not None),
                      tokens_recorded=sum(int(r.get("total_tokens") or 0) for r in case_rows))
        if bucket["provider_sends"] != bucket["calls"]:
            issues.append(f"{case}: {bucket['provider_sends']} provider sends but {bucket['calls']} ledger calls")
        if bucket["answered"] != states["settled"] + states["expired"] and bucket["unknown_outcomes"] == 0:
            issues.append(f"{case}: {bucket['answered']} answers but {states['settled']} settled calls")
        if bucket["tokens_answered"] != bucket["tokens_recorded"] and bucket["unknown_outcomes"] == 0:
            issues.append(f"{case}: tokens answered {bucket['tokens_answered']} but recorded {bucket['tokens_recorded']}")
        for r in case_rows:
            if r.get("price_version") != price_version:
                issues.append(f"{case}: call {r['id']} priced with {r.get('price_version')!r}, expected {price_version!r}")
    return {"by_case": by_case, "issues": issues}


def cmd_reconcile(args: argparse.Namespace) -> int:  # pragma: no cover - needs the real database
    import os

    run_dir = _run_dir(args.out, args.run_id)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    events = Journal(Path(manifest["journal"]), args.run_id).read()
    conn = cleanup_cli.connect(args.expected_host, args.project_ref)
    try:
        with conn.cursor() as cur:
            cur.execute(f"select {_call_columns()}, work_key::text from v3.ai_cost_calls where work_key = any(%s::uuid[])",
                        (manifest["keys"]["region_ids"] + manifest["keys"]["video_ids"],))
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        conn.rollback()
        conn.close()
    report = {"run_id": args.run_id, "verdict": manifest.get("verdict"),
              "accounting": account(events, rows, price_version=manifest["price_version"])}
    (run_dir / "accounting.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))
    return 0 if not report["accounting"]["issues"] else 3


def _call_columns() -> str:
    from scripts.platform.ai_cost_enforce_db import CALL_COLUMNS

    return CALL_COLUMNS


def cmd_cleanup(args: argparse.Namespace) -> int:
    run_dir = _run_dir(args.out, args.run_id)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    plan = Path(manifest["plan"])
    if not plan.exists():
        cleanup_cli.main(["plan", "--expected-host", args.expected_host, "--project-ref", args.project_ref,
                          "--snapshot", manifest["snapshot"], *sum((["--region-id", r] for r in manifest["keys"]["region_ids"]), []),
                          *sum((["--video-id", v] for v in manifest["keys"]["video_ids"]), []), "--plan", str(plan)])
    return cleanup_cli.main(["cleanup", "--expected-host", args.expected_host, "--project-ref", args.project_ref,
                             "--snapshot", manifest["snapshot"], "--plan", str(plan)])


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    temporary = run_dir / "manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8")
    os.replace(temporary, run_dir / "manifest.json")


def _code_fingerprint() -> dict[str, str]:
    """The revision and a digest of the files that make the run: the run can be matched to exactly this code."""
    root = Path(__file__).resolve().parents[3]
    names = ["backend/scripts/platform/ai_cost_enforce_gate.py", "backend/scripts/platform/ai_cost_enforce_db.py",
             "backend/scripts/platform/ai_cost_enforce_runner.py", "backend/scripts/platform/ai_cost_enforce_journal.py",
             "backend/scripts/platform/smoke_ai_cost_enforce_run.py", "backend/scripts/platform/smoke_ai_cost_enforce_cleanup.py"]
    digest = hashlib.sha256()
    for name in names:
        digest.update((root / name).read_bytes())
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        revision = "unknown"
    return {"revision": revision, "sha256_of_enforce_files": digest.hexdigest()}


def cmd_run(args: argparse.Namespace) -> int:  # pragma: no cover - the live path runs only in the approved step
    from urllib.parse import urlparse

    from app.platform.config import settings
    from app.platform.llm.pricing import parse_price_table
    from app.platform.supabase import supabase_service
    from scripts.platform.ai_cost_enforce_runner import run_cases

    run_dir = _run_dir(args.out, args.run_id)
    if (run_dir / "manifest.json").exists():
        raise SystemExit("this run id was already used; choose a new one")
    run_dir.mkdir(parents=True, exist_ok=True)
    conn_info = _database_facts(os.environ[cleanup_cli.DSN_ENV])
    checks = preflight_checks(env=dict(os.environ), settings=_settings_facts(), rows=None, conn_info=conn_info, args=args)
    failed = [c for c in checks if not c["ok"]]
    (run_dir / "preflight.json").write_text(json.dumps({"checks": checks}, indent=1), encoding="utf-8")
    if failed:
        raise SystemExit("preflight refused the run: " + "; ".join(f"{c['check']} ({c['detail']})" for c in failed))

    manifest = {"run_id": args.run_id, "created_at": _now(), "state": "created", **_code_fingerprint(),
                "model": args.model, "price_version": args.price_version, "ai_base_url": args.ai_base_url,
                "project_ref": args.project_ref, "expected_host": args.expected_host,
                "caps": {"max_requests": args.max_requests, "max_usd": args.max_usd},
                "cases": [c.name for c in CASES], "journal": str(run_dir / "journal.jsonl"),
                "snapshot": str(run_dir / "snapshot.json"), "plan": str(run_dir / "plan.json"), "keys": {}, "verdict": None}
    _save_manifest(run_dir, manifest)  # saved before the snapshot and before any request

    conn = cleanup_cli.connect(args.expected_host, args.project_ref)
    try:
        snapshot = BudgetRows(conn).read_state()
    finally:
        conn.rollback()
        conn.close()
    (run_dir / "snapshot.json").write_text(json.dumps(snapshot, indent=1, default=str), encoding="utf-8")
    manifest["state"] = "snapshot_taken"
    _save_manifest(run_dir, manifest)

    journal = Journal(run_dir / "journal.jsonl", args.run_id)
    caps = Caps(max_requests=args.max_requests, max_usd=args.max_usd)
    key = settings.AI_API_KEY or settings.GEMINI_API_KEY
    result = run_cases(client=supabase_service, inner=httpx_transport(), journal=journal, caps=caps,
                       ai_base_url=args.ai_base_url, ai_host=urlparse(args.ai_base_url).hostname or "",
                       model=args.model, prices=parse_price_table(settings.AI_COST_PRICES),
                       provider=settings.AI_PROVIDER, api_key=key)
    manifest.update(state="ran", keys=result["keys"], observed=result["observed"],
                    verdict={"problems": result["problems"]})
    _save_manifest(run_dir, manifest)
    print(json.dumps({"run_id": args.run_id, "verdict_problems": result["problems"]}, indent=2))
    return 0 if not result["problems"] else 4


def httpx_transport():  # pragma: no cover - the provider boundary of the approved live step
    import httpx

    return httpx.HTTPTransport(timeout=30.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "run", "reconcile", "cleanup"):
        p = sub.add_parser(name)
        p.add_argument("--run-id", required=True)
        p.add_argument("--out", required=True, help="a directory outside the repository")
        p.add_argument("--expected-host", required=True)
        p.add_argument("--project-ref", required=True)
        if name in ("preflight", "run"):
            p.add_argument("--model", required=True)
            p.add_argument("--price-version", required=True)
            p.add_argument("--ai-base-url", required=True)
            p.add_argument("--max-requests", type=int, required=True)
            p.add_argument("--max-usd", type=float, required=True)
        if name == "run":
            p.add_argument("--confirm-run-id", required=True)
    args = parser.parse_args(argv)
    handlers = {"preflight": cmd_preflight, "reconcile": cmd_reconcile, "cleanup": cmd_cleanup}
    if args.command == "run":
        if args.confirm_run_id != args.run_id:
            raise SystemExit("--confirm-run-id must equal --run-id; nothing was run")
        return cmd_run(args)
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

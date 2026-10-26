"""M2.3c enforce run, end to end: preflight, run, reconcile and cleanup from a saved manifest.

Order of the steps, each a separate command:
- `preflight`: read-only checks. Writes a report. Any failed check refuses; nothing is run.
- `run`: requires `--confirm-run-id` equal to `--run-id`. Checks the project from the SUPABASE_URL the app uses to build its
  client, BEFORE any connection; chooses the four keys; saves the manifest with those keys BEFORE the snapshot and before
  any database write; takes the snapshot; runs the cases through the app's recording client (enforce mode) with the
  journal and the run's own caps; saves the results. A run that stops part-way is saved as `interrupted`.
- `reconcile`: reads the journal and the ledger rows of the run's keys and reports accounting apart from the verdict.
  Totals with an unknown cost stay null. The status is `completed`, `needs_reconciliation` or `failed`.
- `cleanup`: from the saved manifest only: plans the trial's identity if not planned, then cleans up in one transaction.

Every file lives outside the repository. Journal entries prove intent (`intent`, `provider_attempt`) and what the provider
answered or what error came back; an attempt with neither is an unknown outcome.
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
from uuid import uuid4

from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform import ai_cost_enforce_package as package
from scripts.platform import smoke_ai_cost_enforce_cleanup as cleanup_cli
from scripts.platform.ai_cost_enforce_db import BudgetRows, dsn_project_ref, same_project
from scripts.platform.ai_cost_enforce_accounting import account
from scripts.platform.ai_cost_enforce_journal import Caps, Journal, atomic_write_text
from scripts.platform.ai_cost_enforce_runner import CASES, run_cases

RUN_ID = re.compile(r"^m23c-[a-z0-9-]{6,40}$")
RPCS = ("ensure_ai_budget_scope", "reserve_ai_budget", "settle_ai_budget", "release_ai_budget")
OPEN_INTENT_STATES = ("pending", "dispatched", "running")
PACKAGE_MAX_REQUESTS = package.RUN_MAX_REQUESTS
PACKAGE_MAX_USD = package.RUN_MAX_USD
ENFORCE_FILES = ("ai_cost_enforce_gate.py", "ai_cost_enforce_db.py", "ai_cost_enforce_runner.py",
                 "ai_cost_enforce_journal.py", "smoke_ai_cost_enforce_run.py", "smoke_ai_cost_enforce_cleanup.py")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _run_dir(out: str, run_id: str) -> Path:
    if not RUN_ID.match(run_id):
        raise SystemExit(f"run id {run_id!r} is not in the form m23c-<name>")
    return cleanup_cli.outside_repository(out) / run_id


def check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"check": name, "ok": bool(ok), "detail": detail}


def guard_project(*, client_url: str, dsn: str, project_ref: str, env_url: str | None) -> None:
    """Before ANY connection: the URL that builds the app's client and the DSN both name the expected project, and the
    environment's PostgREST URL (if set) is that same URL. Raises SystemExit naming the mismatch."""
    if env_url is not None and env_url != client_url:
        raise SystemExit(f"{cleanup_cli.URL_ENV} differs from the SUPABASE_URL the app uses to build its client")
    same_project(client_url, dsn, project_ref)


def preflight_checks(*, env: dict[str, str], settings: dict[str, Any], conn_info: dict[str, Any] | None,
                     args: argparse.Namespace, reviewed: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """`reviewed` is the identity the run must equal: the package's by default; a test passes its own."""
    reviewed = package.reviewed_identity() if reviewed is None else reviewed
    checks = [
        check("run id", bool(RUN_ID.match(args.run_id)), args.run_id),
        check("caps within the package ceilings",
              0 < args.max_requests <= PACKAGE_MAX_REQUESTS and 0 < args.max_usd <= PACKAGE_MAX_USD,
              f"{args.max_requests} requests, {args.max_usd} USD (ceilings {PACKAGE_MAX_REQUESTS}, {PACKAGE_MAX_USD})"),
        check("model is the one the app uses", settings.get("model") == args.model, f"settings {settings.get('model')!r}"),
        check("price table names the model and version",
              args.model in settings.get("priced_models", []) and settings.get("price_version") == args.price_version,
              f"price_version {settings.get('price_version')!r}, package {args.price_version!r}"),
        check("AI base URL is the one the package names", settings.get("base_url") == args.ai_base_url,
              f"settings {settings.get('base_url')!r}"),
        check("arguments are the reviewed package", (args.model, args.price_version, args.ai_base_url)
              == (reviewed["model"], reviewed["price_version"], reviewed["base_url"]),
              f"model, price version and base URL; reviewed {reviewed['model']!r}, {reviewed['price_version']!r}, "
              f"{reviewed['base_url']!r}"),
        check("provider is the reviewed one", settings.get("provider") == reviewed["provider"],
              f"settings {settings.get('provider')!r}, reviewed {reviewed['provider']!r}"),
        check("unit prices and both bounds are the reviewed ones",
              _price_of(settings, args.model) == reviewed["price"],
              f"settings {_price_of(settings, args.model)}, reviewed {reviewed['price']}"),
    ]
    dsn = env.get(cleanup_cli.DSN_ENV, "")
    if not dsn or not settings.get("supabase_url"):
        checks.append(check("connection and client configuration present", False,
                            f"set {cleanup_cli.DSN_ENV} and SUPABASE_URL"))
        return checks
    try:
        guard_project(client_url=settings["supabase_url"], dsn=dsn, project_ref=args.project_ref,
                      env_url=env.get(cleanup_cli.URL_ENV))
        checks.append(check("client and DSN name the project", True, args.project_ref))
    except SystemExit as exc:
        checks.append(check("client and DSN name the project", False, str(exc)))
        return checks
    if conn_info is None:
        checks.append(check("database facts read", False, "not read"))
        return checks
    checks.append(check("connected to the expected host", conn_info.get("host") == args.expected_host,
                        f"connected to {conn_info.get('host')!r}"))
    missing = [r for r in RPCS if r not in conn_info.get("rpcs", [])]
    checks.append(check("budget RPCs present", not missing, f"missing {missing}" if missing else "all four present"))
    checks.append(check("call rows carry the work key", conn_info.get("has_work_key", False), "v3.ai_cost_calls.work_key"))
    checks.append(check("no open work intents on the project", conn_info.get("open_intents", 1) == 0,
                        f"{conn_info.get('open_intents')} open"))
    return checks


def _price_of(facts: dict[str, Any], model: str) -> dict[str, Any] | None:
    """The unit prices and both bounds the configuration gives the model, without its price version (checked separately)."""
    entry = facts.get("prices", {}).get(model)
    if entry is None:
        return None
    return {k: v for k, v in entry.items() if k != "price_version"}


def _settings_facts() -> dict[str, Any]:
    """Read through the app's own settings object and its own price parser: the same path the run's client takes."""
    from app.platform.config import settings
    from app.platform.llm.pricing import parse_price_table

    table = parse_price_table(settings.AI_COST_PRICES) if settings.AI_COST_PRICES else {}
    version = next(iter(table.values())).price.price_version if table else None
    prices = {name: {"input_usd_per_million": b.price.input_usd_per_million,
                     "output_usd_per_million": b.price.output_usd_per_million,
                     "max_input_tokens": b.max_input_tokens, "max_output_tokens": b.max_output_tokens,
                     "price_version": b.price.price_version} for name, b in table.items()}
    return {"model": settings.AI_EXTRACTION_MODEL, "provider": settings.AI_PROVIDER, "priced_models": list(table),
            "price_version": version, "prices": prices, "base_url": settings.AI_BASE_URL,
            "supabase_url": settings.SUPABASE_URL}


def _database_facts(dsn: str) -> dict[str, Any]:  # pragma: no cover - needs the real database
    import psycopg2

    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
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


def cmd_preflight(args: argparse.Namespace) -> int:
    run_dir = _run_dir(args.out, args.run_id)
    settings = _settings_facts()
    env = dict(os.environ)
    dsn = env.get(cleanup_cli.DSN_ENV, "")
    conn_info = None
    if dsn and settings.get("supabase_url"):
        try:
            guard_project(client_url=settings["supabase_url"], dsn=dsn, project_ref=args.project_ref,
                          env_url=env.get(cleanup_cli.URL_ENV))
            conn_info = _database_facts(dsn)  # only after the project check has passed
        except SystemExit:
            conn_info = None
    checks = preflight_checks(env=env, settings=settings, conn_info=conn_info, args=args)
    report = {"run_id": args.run_id, "at": _now(), "checks": checks, "ok": all(c["ok"] for c in checks)}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "preflight.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 2


# --- accounting: see ai_cost_enforce_accounting.py (classified issues, exit codes, null totals)


def fetch_call_rows(conn: Any, keys: list[str], scope_ids: list[str]) -> list[dict[str, Any]]:  # pragma: no cover
    from scripts.platform.ai_cost_enforce_db import CALL_COLUMNS

    with conn.cursor() as cur:
        cur.execute(f"select {CALL_COLUMNS}, work_key::text from v3.ai_cost_calls where work_key = any(%s::uuid[]) "
                    "or scope_id = any(%s::uuid[])", (keys, scope_ids))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def cmd_reconcile(args: argparse.Namespace) -> int:  # pragma: no cover - needs the real database
    run_dir = _run_dir(args.out, args.run_id)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    events = Journal(Path(manifest["journal"]), args.run_id).read()
    scope_ids = sorted({str(e["scope_id"]) for e in events if e["event"] == "rpc_reserve_ok" and e.get("scope_id")})
    keys = list(manifest.get("case_keys", {}).values())
    conn = cleanup_cli.connect(args.expected_host, args.project_ref)
    try:
        rows = fetch_call_rows(conn, keys, scope_ids)
    finally:
        conn.rollback()
        conn.close()
    return write_accounting(run_dir, args.run_id, manifest, events, rows)


def prices_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """The price table the run was priced with, saved in its manifest: reconciliation recomputes each cost from it,
    without reading the configuration that may have changed since."""
    from app.platform.llm.pricing import ModelPrice

    return {name: ModelPrice(name, float(p["input_usd_per_million"]), float(p["output_usd_per_million"]), p["price_version"])
            for name, p in manifest.get("prices", {}).items()}


def write_accounting(run_dir: Path, run_id: str, manifest: dict[str, Any], events: list[dict[str, Any]],
                     rows: list[dict[str, Any]]) -> int:
    accounting = account(manifest, events, rows, prices=prices_from_manifest(manifest))
    report = {"run_id": run_id, "at": _now(), "verdict": manifest.get("verdict"), "accounting": accounting}
    atomic_write_text(run_dir / "accounting.json", json.dumps(report, indent=1, default=str))
    print(json.dumps(report, indent=2, default=str))
    return accounting["exit_code"]


def cmd_cleanup(args: argparse.Namespace) -> int:
    run_dir = _run_dir(args.out, args.run_id)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    if not (run_dir / "accounting.json").exists():
        raise SystemExit("reconcile the run first: cleanup needs its accounting; nothing was deleted")
    plan = Path(manifest["plan"])
    keys = manifest["keys"]
    if not plan.exists():
        argv = ["plan", "--expected-host", args.expected_host, "--project-ref", args.project_ref,
                "--snapshot", manifest["snapshot"], "--plan", str(plan)]
        for key in keys["region_ids"]:
            argv += ["--region-id", key]
        for key in keys["video_ids"]:
            argv += ["--video-id", key]
        cleanup_cli.main(argv)
    return cleanup_cli.main(["cleanup", "--expected-host", args.expected_host, "--project-ref", args.project_ref,
                             "--snapshot", manifest["snapshot"], "--plan", str(plan)])


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    atomic_write_text(run_dir / "manifest.json", json.dumps(manifest, indent=1, default=str))


def _code_fingerprint() -> dict[str, str]:
    root = Path(__file__).resolve().parents[3]
    digest = hashlib.sha256()
    for name in ENFORCE_FILES:
        digest.update((Path(__file__).resolve().parent / name).read_bytes())
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
                                  check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        revision = "unknown"
    return {"revision": revision, "sha256_of_enforce_files": digest.hexdigest()}


def run_package(args: argparse.Namespace, *, settings: dict[str, Any], env: dict[str, str], conn_info_of, connect,
                snapshot_of, client, transport, api_key: str, prices: dict, provider: str,
                reviewed: dict[str, Any] | None = None) -> dict[str, Any]:
    """The run itself, with every outside dependency passed in, so the CLI path is the same whether the caller is the
    live command or a test. Returns the manifest's final state."""
    reviewed = package.reviewed_identity() if reviewed is None else reviewed
    run_dir = _run_dir(args.out, args.run_id)
    if (run_dir / "manifest.json").exists():
        raise SystemExit("this run id was already used; choose a new one")
    run_dir.mkdir(parents=True, exist_ok=True)
    dsn = env.get(cleanup_cli.DSN_ENV, "")
    guard_project(client_url=settings["supabase_url"], dsn=dsn, project_ref=args.project_ref,
                  env_url=env.get(cleanup_cli.URL_ENV))  # before any connection
    conn_info = conn_info_of(dsn)
    checks = preflight_checks(env=env, settings=settings, conn_info=conn_info, args=args, reviewed=reviewed)
    (run_dir / "preflight.json").write_text(json.dumps({"checks": checks}, indent=1), encoding="utf-8")
    failed = [c for c in checks if not c["ok"]]
    if failed:
        raise SystemExit("preflight refused the run: " + "; ".join(f"{c['check']} ({c['detail']})" for c in failed))

    keys = {case.name: str(uuid4()) for case in CASES}  # chosen before any database write
    manifest = {"run_id": args.run_id, "created_at": _now(), "state": "identity_saved", **_code_fingerprint(),
                "reviewed": reviewed,
                "boundary": {"max_attempts": package.BOUNDARY_MAX_ATTEMPTS,
                             "per_attempt_usd": package.boundary_per_attempt_usd(), "max_usd": package.RUN_MAX_USD},
                "prices": {name: {"input_usd_per_million": b.price.input_usd_per_million,
                                  "output_usd_per_million": b.price.output_usd_per_million,
                                  "price_version": b.price.price_version, "max_input_tokens": b.max_input_tokens,
                                  "max_output_tokens": b.max_output_tokens} for name, b in prices.items()},
                "model": args.model, "price_version": args.price_version, "ai_base_url": args.ai_base_url,
                "project_ref": args.project_ref, "expected_host": args.expected_host,
                "caps": {"max_requests": args.max_requests, "max_usd": args.max_usd},
                "cases": [c.name for c in CASES], "journal": str(run_dir / "journal.jsonl"),
                "snapshot": str(run_dir / "snapshot.json"), "plan": str(run_dir / "plan.json"),
                "keys": {"region_ids": [keys[c.name] for c in CASES if c.kind == "region_preparation"],
                         "video_ids": [keys[c.name] for c in CASES if c.kind == "video_preparation"]},
                "case_keys": keys, "verdict": None}
    _save_manifest(run_dir, manifest)  # the identity is durable before the snapshot and before any creation
    try:
        conn = connect(args.expected_host, args.project_ref)
        try:
            snapshot = snapshot_of(conn)
        finally:
            conn.rollback()
            conn.close()
        (run_dir / "snapshot.json").write_text(json.dumps(snapshot, indent=1, default=str), encoding="utf-8")
        manifest["state"] = "snapshot_taken"
        _save_manifest(run_dir, manifest)
        journal = Journal(run_dir / "journal.jsonl", args.run_id)
        result = run_cases(client=client, inner=transport, journal=journal,
                           caps=Caps(max_requests=args.max_requests, max_usd=args.max_usd), ai_base_url=args.ai_base_url,
                           ai_host=_host_of(args.ai_base_url), model=args.model, prices=prices, provider=provider,
                           keys=keys, api_key=api_key)
    except BaseException as exc:  # a run that stops part-way is saved as such; its keys stay for recovery
        manifest.update(state="interrupted", interrupted_by=type(exc).__name__)
        _save_manifest(run_dir, manifest)
        raise
    manifest.update(state="ran", observed=result["observed"], verdict={"problems": result["problems"],
                                                                        "stopped_run": result["stopped_run"]})
    _save_manifest(run_dir, manifest)
    return manifest


def _host_of(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url).hostname or ""


def cmd_package(args: argparse.Namespace) -> int:
    """The reviewed package and its offline checks. No connection, no configuration read, no key read. With
    `--price-table` it prints only the price table, for the run's process environment (AI_COST_PRICES)."""
    if args.price_table:
        print(package.price_table_json())
        return 0
    report = package.verify()
    print(json.dumps(report, indent=2))
    return 0 if all(report["rules"].values()) else 2


def cmd_run(args: argparse.Namespace) -> int:  # pragma: no cover - the live wiring; tests call run_package with fakes
    from app.platform.config import settings
    from app.platform.llm.pricing import parse_price_table
    from app.platform.supabase import supabase_service

    facts = _settings_facts()
    manifest = run_package(
        args, settings=facts, env=dict(os.environ), conn_info_of=_database_facts,
        connect=cleanup_cli.connect, snapshot_of=lambda conn: BudgetRows(conn).read_state(),
        client=supabase_service, transport=_provider_transport(), api_key=settings.AI_API_KEY or settings.GEMINI_API_KEY,
        prices=parse_price_table(settings.AI_COST_PRICES), provider=settings.AI_PROVIDER)
    print(json.dumps({"run_id": args.run_id, "state": manifest["state"], "verdict": manifest["verdict"]}, indent=2))
    return 0 if not manifest["verdict"]["problems"] else 4


def _provider_transport():  # pragma: no cover - the provider boundary of the approved live step
    import httpx

    return httpx.HTTPTransport()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pkg = sub.add_parser("package", help="print the reviewed enforce package and its offline checks; no connection")
    pkg.add_argument("--price-table", action="store_true", help="print only the package's price table")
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
    if args.command == "run":
        if args.confirm_run_id != args.run_id:
            raise SystemExit("--confirm-run-id must equal --run-id; nothing was run")
        return cmd_run(args)
    handlers = {"package": cmd_package, "preflight": cmd_preflight, "reconcile": cmd_reconcile, "cleanup": cmd_cleanup}
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

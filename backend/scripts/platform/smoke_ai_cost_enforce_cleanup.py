"""M2.3c enforce cleanup, run by hand in three steps. Each step is a separate command, so the identity is fixed before any
delete and each delete is one approved action:

1. `snapshot --out F`: read the budget rows before the enforce run and save them (outside the repository).
2. `plan --snapshot F --region-id R [--video-id V] --plan P`: after the run, work out the trial's budget scopes and calls
   from the snapshot and a fresh read, and save that identity to P. Nothing is deleted. Refuses anything it cannot prove.
3. `cleanup --snapshot F --plan P`: delete exactly the planned calls and scopes, in one transaction; any surprise rolls
   the whole cleanup back and leaves the plan in place for a rerun.

The database is named by an environment variable (DEEPLINGO_ENFORCE_DSN by default) and must be the host given with
`--expected-host`. Evidence files must be outside the repository.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform.ai_cost_enforce_db import BudgetRows

REPO_ROOT = Path(__file__).resolve().parents[3]
DSN_ENV = "DEEPLINGO_ENFORCE_DSN"


class FileStore:
    """The saved plan as one JSON file. `save` writes a temporary file and replaces the plan in one step."""

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, Any] | None:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else None

    def save(self, plan: dict[str, Any]) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(plan, indent=1, default=str), encoding="utf-8")
        os.replace(temporary, self.path)


def outside_repository(path: str) -> Path:
    resolved = Path(path).resolve()
    if resolved.is_relative_to(REPO_ROOT):
        raise SystemExit("evidence must be written outside the repository")
    return resolved


def connect(expected_host: str) -> Any:
    import psycopg2

    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        raise SystemExit(f"set {DSN_ENV} to the database connection string")
    conn = psycopg2.connect(dsn)
    if conn.info.host != expected_host:
        conn.close()
        raise SystemExit(f"connected to host {conn.info.host!r}, expected {expected_host!r}; nothing was done")
    conn.autocommit = False
    return conn


def _trial_keys(region_id: str, video_id: str | None) -> dict[str, str]:
    keys = {region_id: "region_preparation"}
    if video_id:
        keys[video_id] = "video_preparation"
    return keys


def cmd_snapshot(args: argparse.Namespace) -> int:
    out = outside_repository(args.out)
    if out.exists():
        raise SystemExit(f"{out} already exists; choose a new file so no snapshot is overwritten")
    conn = connect(args.expected_host)
    try:
        state = BudgetRows(conn).read_state()
    finally:
        conn.rollback()
        conn.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"snapshot": str(out), "scopes": len(state["scopes"])}, indent=2))
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    plan_path = outside_repository(args.plan)
    if plan_path.exists():
        raise SystemExit(f"{plan_path} already exists; a saved identity is never replaced")
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    keys = _trial_keys(args.region_id, args.video_id)
    conn = connect(args.expected_host)
    try:
        rows = BudgetRows(conn)
        plan = gate.plan_trial_budget(snapshot, rows.read_state(), trial_keys=keys, read_calls=rows.read_calls)
    finally:
        conn.rollback()
        conn.close()
    plan["trial_keys"] = keys
    FileStore(plan_path).save(plan)
    summary = {scope: {"kind": e["kind"], "calls": [c["id"] for c in e["calls"]]} for scope, e in plan["scopes"].items()}
    print(json.dumps({"plan": str(plan_path), "scopes": summary}, indent=2))
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    plan_path = outside_repository(args.plan)
    store = FileStore(plan_path)
    plan = store.load()
    if plan is None:
        raise SystemExit("no saved plan: run the plan step first; nothing was deleted")
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    conn = connect(args.expected_host)
    try:
        rows = BudgetRows(conn)
        summary = gate.cleanup_trial_budget(
            snapshot=snapshot, current=rows.read_state(), trial_keys=plan["trial_keys"], store=store,
            read_calls=rows.read_calls, read_state=rows.read_state, delete_call=rows.delete_call,
            delete_scope=rows.delete_scope,
        )
        conn.commit()
    except BaseException:
        conn.rollback()  # any refusal or error leaves the database as it was; the saved plan stays for a rerun
        raise
    finally:
        conn.close()
    print(json.dumps(summary, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("snapshot", "plan", "cleanup"):
        p = sub.add_parser(name)
        p.add_argument("--expected-host", required=True, help="the host the connection string must point at")
        if name == "snapshot":
            p.add_argument("--out", required=True)
        if name == "plan":
            p.add_argument("--snapshot", required=True)
            p.add_argument("--region-id", required=True)
            p.add_argument("--video-id")
            p.add_argument("--plan", required=True)
        if name == "cleanup":
            p.add_argument("--snapshot", required=True)
            p.add_argument("--plan", required=True)
    args = parser.parse_args(argv)
    return {"snapshot": cmd_snapshot, "plan": cmd_plan, "cleanup": cmd_cleanup}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

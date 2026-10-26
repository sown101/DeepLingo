"""M2.3c enforce cleanup, run by hand in three steps. Each step is a separate command, so the identity is fixed before any
delete and each delete is one approved action:

1. `snapshot --out F`: read the budget rows before the enforce run and save them (outside the repository).
2. `plan --snapshot F --region-id R ... [--video-id V ...] --plan P`: after the run, work out the trial's budget scopes and
   calls from the snapshot and a fresh read, and save that identity to P. Nothing is deleted. Refuses what it cannot prove.
3. `cleanup --snapshot F --plan P`: lock the planned rows, save their evidence (P.evidence.json), check each row against
   its evidence before its delete, delete exactly the planned calls and scopes, check that the evidence reconciles, and
   commit once. Any refusal or error rolls back the whole transaction; the plan and the evidence stay for a rerun.

Before any connection is made, the Supabase project named by DEEPLINGO_ENFORCE_SUPABASE_URL (PostgREST) and the one named
by DEEPLINGO_ENFORCE_DSN (PostgreSQL) must both be `--project-ref`. The connection must reach `--expected-host`.
Evidence and plan files must be outside the repository.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform.ai_cost_enforce_db import BudgetRows, same_project
from scripts.platform.ai_cost_enforce_journal import atomic_write_text

REPO_ROOT = Path(__file__).resolve().parents[3]
DSN_ENV = "DEEPLINGO_ENFORCE_DSN"
URL_ENV = "DEEPLINGO_ENFORCE_SUPABASE_URL"
LOCK_TIMEOUT = "30s"  # a planned row that stays locked this long stops the cleanup rather than hanging it


class FileStore:
    """The identity (the plan) and the evidence, as two JSON files beside each other. Each save writes a temporary file and
    replaces the old one in one step. Evidence is merged: a call recorded earlier keeps its record after it is gone."""

    def __init__(self, plan_path: Path):
        self.plan_path = plan_path
        self.evidence_path = plan_path.with_name(plan_path.stem + ".evidence.json")

    @staticmethod
    def _write(path: Path, data: Any) -> None:
        atomic_write_text(path, json.dumps(data, indent=1, default=str))

    def load(self) -> dict[str, Any] | None:
        return json.loads(self.plan_path.read_text(encoding="utf-8")) if self.plan_path.exists() else None

    def save(self, plan: dict[str, Any]) -> None:
        self._write(self.plan_path, plan)

    def load_evidence(self) -> dict[str, Any]:
        if not self.evidence_path.exists():
            return {"scopes": {}, "calls": {}}
        return json.loads(self.evidence_path.read_text(encoding="utf-8"))

    def record_evidence(self, scopes: dict[str, Any], calls: dict[str, Any]) -> None:
        merged = self.load_evidence()
        merged["scopes"].update(json.loads(json.dumps(scopes, default=str)))
        merged["calls"].update(json.loads(json.dumps(calls, default=str)))
        self._write(self.evidence_path, merged)


def outside_repository(path: str) -> Path:
    resolved = Path(path).resolve()
    if resolved.is_relative_to(REPO_ROOT):
        raise SystemExit("evidence must be written outside the repository")
    return resolved


def connect(expected_host: str, project_ref: str) -> Any:
    """The only way this module opens a database connection. The project check runs first, on both channels."""
    url, dsn = os.environ.get(URL_ENV), os.environ.get(DSN_ENV)
    if not url or not dsn:
        raise SystemExit(f"set {URL_ENV} (the PostgREST URL) and {DSN_ENV} (the PostgreSQL connection string)")
    same_project(url, dsn, project_ref)
    import psycopg2

    conn = psycopg2.connect(dsn)
    if conn.info.host != expected_host:
        conn.close()
        raise SystemExit(f"connected to host {conn.info.host!r}, expected {expected_host!r}; nothing was done")
    conn.autocommit = False
    with conn.cursor() as cur:
        cur.execute(f"set lock_timeout = '{LOCK_TIMEOUT}'")
    return conn


def _trial_keys(region_ids: list[str], video_ids: list[str], acceptance_ids: list[str] | None = None) -> dict[str, str]:
    keys = {region: "region_preparation" for region in region_ids}
    keys.update({video: "video_preparation" for video in video_ids})
    keys.update({run: "acceptance_run" for run in acceptance_ids or []})
    return keys


def cmd_snapshot(args: argparse.Namespace) -> int:
    out = outside_repository(args.out)
    if out.exists():
        raise SystemExit(f"{out} already exists; choose a new file so no snapshot is overwritten")
    conn = connect(args.expected_host, args.project_ref)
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
    keys = _trial_keys(args.region_id, args.video_id or [], args.acceptance_id or [])
    if not keys:
        raise SystemExit("plan needs at least one --region-id, --video-id or --acceptance-id; nothing was planned")
    conn = connect(args.expected_host, args.project_ref)
    try:
        rows = BudgetRows(conn)
        plan = gate.plan_trial_budget(snapshot, rows.read_state(), trial_keys=keys, read_calls=rows.read_calls)
    finally:
        conn.rollback()
        conn.close()
    plan["trial_keys"] = keys
    FileStore(plan_path).save(plan)
    summary = {scope: {"kind": e["kind"], "call_ids": e["call_ids"]} for scope, e in plan["scopes"].items()}
    print(json.dumps({"plan": str(plan_path), "scopes": summary}, indent=2))
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    plan_path = outside_repository(args.plan)
    store = FileStore(plan_path)
    plan = store.load()
    if plan is None:
        raise SystemExit("no saved plan: run the plan step first; nothing was deleted")
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    conn = connect(args.expected_host, args.project_ref)
    try:
        rows = BudgetRows(conn)
        summary = gate.cleanup_trial_budget(
            snapshot=snapshot, current=rows.read_state(), trial_keys=plan["trial_keys"], store=store,
            read_calls=rows.read_calls, read_state=rows.read_state, delete_call=rows.delete_call,
            delete_scope=rows.delete_scope,
        )
        conn.commit()  # the only commit: every delete above is undone by a rollback if anything refused
    except BaseException:
        conn.rollback()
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
        p.add_argument("--expected-host", required=True, help="the host the connection string must reach")
        p.add_argument("--project-ref", required=True, help="the Supabase project both channels must name")
        if name == "snapshot":
            p.add_argument("--out", required=True)
        if name == "plan":
            p.add_argument("--snapshot", required=True)
            p.add_argument("--region-id", action="append", default=[])
            p.add_argument("--video-id", action="append")
            p.add_argument("--acceptance-id", action="append", help="the acceptance run key (its run UUID)")
            p.add_argument("--plan", required=True)
        if name == "cleanup":
            p.add_argument("--snapshot", required=True)
            p.add_argument("--plan", required=True)
    args = parser.parse_args(argv)
    return {"snapshot": cmd_snapshot, "plan": cmd_plan, "cleanup": cmd_cleanup}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

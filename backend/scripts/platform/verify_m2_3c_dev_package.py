"""M2.3c Dev Approval Package verification & reconciliation tool.

Provides unified, strict checks for `20261021150000_ai_budget_failure_codes_m2_3c.sql`:
- `preflight`: Read-only check that the database is at the exact pre-M2.3c BASE state (migration history,
  full `video_work_failure_metadata_chk` constraint definition, full `v3.record_content_work_failure` body,
  signature, return type, language, SECURITY INVOKER, `search_path=""`, role grants, no active migration
  session, and 0 fixture residue). Any discrepancy fails closed.
- `rollback-rehearsal`: Runs the M2.3c migration DDL and all 19 cases from `verify_content_failure_pg_m2_3c.py`
  inside a single transaction using savepoints, verifies 0 fixture residue by tracked UUIDs and fixture markers
  after every case, rolls back the outer transaction, and verifies the database remains in the exact BASE state.
- `reconcile`: Reconciles an uncertain COMMIT outcome using the same full state inspection. Permits retry ONLY
  when no `m23c-migration-apply` session is active, ledger entry `20261021150000` is absent, and both constraint
  and RPC match the exact BASE definitions. Confirms commit ONLY when no apply session is active, ledger entry
  is present, and both constraint and RPC match the exact M23C definitions. Any other state fails closed.
- `post-apply`: Verifies the full M23C state after commit, then runs all 19 cases in per-case rolled-back
  transactions, verifying 0 fixture residue after every case and writing a JSON report.
- `verify-cleanup`: Confirms 0 fixture residue across all 5 tables using tracked fixture UUIDs from the manifest
  and fixture markers (`external_video_id = 'm23c'`, `preparation_version = 'm23c-check'`), reporting whole-table
  counts as supplementary information only.
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
FIXTURE_MODULE_NAME = "scripts.platform.verify_content_failure_pg_m2_3c"
FIXTURE_MODULE_PATH = Path(__file__).resolve().with_name("verify_content_failure_pg_m2_3c.py")
MIGRATIONS = BACKEND / "supabase" / "migrations"
BASE_CONSTRAINT_FILE = MIGRATIONS / "20261001115831_content_retry_policy_v6b2e_corrective.sql"
BASE_RPC_FILE = MIGRATIONS / "20261019120000_region_preparation_m1s2.sql"
M23C_FILE = MIGRATIONS / "20261021150000_ai_budget_failure_codes_m2_3c.sql"

DEV_PROJECT_REF = "sqlcckgdfxyrepqawahn"
APPLY_APP_NAME = "m23c-migration-apply"
FIXTURE_VIDEO_EXTERNAL_ID = "m23c"
FIXTURE_REGION_VERSION = "m23c-check"
FIXTURE_CLAIM_TOKEN = "11111111-1111-4111-8111-111111111111"

EXPECTED_RPC_ARGS = (
    "p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, "
    "p_failure_class text, p_failure_code text, p_explicit_retry boolean"
)
EXPECTED_RPC_RESULT = "text"
EXPECTED_RPC_LANG = "plpgsql"
EXPECTED_RPC_PROCONFIG = ['search_path=""']
EXPECTED_RPC_GRANTS = {
    "public": False,
    "anon": False,
    "authenticated": False,
    "service_role": True,
}

EXPECTED_BASE_CONSTRAINT_DEF = (
    "CHECK ((((failure_class IS NULL) AND (failure_code IS NULL) AND (last_error_at IS NULL)) "
    "OR ((failure_class IS NOT NULL) AND (failure_class = ANY (ARRAY['transient'::text, 'permanent'::text, 'unknown'::text])) "
    "AND (failure_code IS NOT NULL) AND (failure_code = ANY (ARRAY['transient_timeout'::text, 'transient_network'::text, "
    "'provider_rate_limit'::text, 'provider_temporary'::text, 'database_temporary'::text, 'content_unavailable'::text, "
    "'validation_failed'::text, 'invariant_violation'::text, 'configuration_error'::text, 'unknown_failure'::text, "
    "'lease_lost'::text, 'retry_exhausted'::text])) AND (last_error_at IS NOT NULL))))"
)

EXPECTED_M23C_CONSTRAINT_DEF = (
    "CHECK ((((failure_class IS NULL) AND (failure_code IS NULL) AND (last_error_at IS NULL)) "
    "OR ((failure_class IS NOT NULL) AND (failure_class = ANY (ARRAY['transient'::text, 'permanent'::text, 'unknown'::text])) "
    "AND (failure_code IS NOT NULL) AND (failure_code = ANY (ARRAY['transient_timeout'::text, 'transient_network'::text, "
    "'provider_rate_limit'::text, 'provider_temporary'::text, 'database_temporary'::text, 'content_unavailable'::text, "
    "'validation_failed'::text, 'invariant_violation'::text, 'configuration_error'::text, 'unknown_failure'::text, "
    "'lease_lost'::text, 'retry_exhausted'::text, 'budget_exhausted'::text, 'budget_unavailable'::text])) "
    "AND (last_error_at IS NOT NULL))))"
)

psycopg2: Any = None


class VerificationFailed(RuntimeError):
    """Raised when any preflight, reconciliation, post-apply, or cleanup check fails."""


def check(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationFailed(message)


def load_driver(driver_path: str | None) -> None:
    global psycopg2
    if driver_path:
        sys.path.insert(0, driver_path)
    import psycopg2 as drv  # noqa: PLC0415

    psycopg2 = drv


def load_fixture_module() -> Any:
    """Load `verify_content_failure_pg_m2_3c` deterministically from `__file__` (safe under `python -I`)."""
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    existing = sys.modules.get(FIXTURE_MODULE_NAME)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(FIXTURE_MODULE_NAME, FIXTURE_MODULE_PATH)
    check(spec is not None and spec.loader is not None, f"Cannot load fixture module from {FIXTURE_MODULE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[FIXTURE_MODULE_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def norm_sql(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def norm_ws(text: str) -> str:
    return " ".join(text.strip().split())


def extract_rpc_prosrc(sql_text: str) -> str:
    marker = "create or replace function v3.record_content_work_failure("
    start = sql_text.index(marker)
    body_start = sql_text.index("as $$", start) + len("as $$")
    body_end = sql_text.index("end $$;", body_start) + len("end")
    return norm_sql(sql_text[body_start:body_end])


def expected_definitions() -> dict[str, str]:
    base_sql = BASE_RPC_FILE.read_text(encoding="utf-8")
    m23c_sql = M23C_FILE.read_text(encoding="utf-8")
    base_con_sql = BASE_CONSTRAINT_FILE.read_text(encoding="utf-8")
    check(
        "'configuration_error', 'unknown_failure', 'lease_lost', 'retry_exhausted')" in base_con_sql,
        "Base constraint migration file does not match expected code list",
    )
    check(
        "'lease_lost', 'retry_exhausted',\n      'budget_exhausted', 'budget_unavailable')" in m23c_sql,
        "M2.3c migration file does not match expected constraint code list",
    )
    return {
        "base_prosrc": extract_rpc_prosrc(base_sql),
        "m23c_prosrc": extract_rpc_prosrc(m23c_sql),
        "base_constraint": norm_ws(EXPECTED_BASE_CONSTRAINT_DEF),
        "m23c_constraint": norm_ws(EXPECTED_M23C_CONSTRAINT_DEF),
    }


def empty_tracked_ids() -> dict[str, list[str]]:
    return {
        "videos": [],
        "video_work_intents": [],
        "video_region_preparations": [],
        "video_transcripts": [],
        "transcript_segments": [],
    }


def query_fixture_residue(cur, tracked_ids: dict[str, list[str]] | None = None) -> dict[str, int]:
    ids = tracked_ids or empty_tracked_ids()
    cur.execute(
        """
        SELECT
          (SELECT count(*) FROM v3.videos
           WHERE id = ANY(%s::uuid[]) OR external_video_id = %s),
          (SELECT count(*) FROM v3.video_work_intents
           WHERE id = ANY(%s::uuid[])
              OR claim_token = %s::uuid
              OR video_id IN (SELECT id FROM v3.videos WHERE external_video_id = %s)),
          (SELECT count(*) FROM v3.video_region_preparations
           WHERE id = ANY(%s::uuid[])
              OR preparation_version = %s
              OR video_id IN (SELECT id FROM v3.videos WHERE external_video_id = %s)),
          (SELECT count(*) FROM v3.video_transcripts
           WHERE id = ANY(%s::uuid[])
              OR video_id IN (SELECT id FROM v3.videos WHERE external_video_id = %s)),
          (SELECT count(*) FROM v3.transcript_segments
           WHERE id = ANY(%s::uuid[])
              OR transcript_id IN (
                  SELECT id FROM v3.video_transcripts
                  WHERE video_id IN (SELECT id FROM v3.videos WHERE external_video_id = %s)
              ))
        """,
        (
            ids["videos"],
            FIXTURE_VIDEO_EXTERNAL_ID,
            ids["video_work_intents"],
            FIXTURE_CLAIM_TOKEN,
            FIXTURE_VIDEO_EXTERNAL_ID,
            ids["video_region_preparations"],
            FIXTURE_REGION_VERSION,
            FIXTURE_VIDEO_EXTERNAL_ID,
            ids["video_transcripts"],
            FIXTURE_VIDEO_EXTERNAL_ID,
            ids["transcript_segments"],
            FIXTURE_VIDEO_EXTERNAL_ID,
        ),
    )
    row = cur.fetchone()
    names = ("videos", "video_work_intents", "video_region_preparations", "video_transcripts", "transcript_segments")
    return {name: int(val) for name, val in zip(names, row)}


def inspect_state(conn, tracked_ids: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Inspect all migration, constraint, RPC, privilege, session, and fixture-residue invariants."""
    exp = expected_definitions()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT pid, state
            FROM pg_stat_activity
            WHERE application_name = %s AND pid <> pg_backend_pid()
            ORDER BY pid
            """,
            (APPLY_APP_NAME,),
        )
        active_apply_sessions = [{"pid": int(r[0]), "state": r[1]} for r in cur.fetchall()]

        cur.execute(
            """
            SELECT
              EXISTS (
                SELECT 1 FROM supabase_migrations.schema_migrations
                WHERE (version = '20261018204617' AND name = 'region_preparation_m1s2')
                   OR version = '20261019120000'
              ) AS m1s2_ok,
              EXISTS (
                SELECT 1 FROM supabase_migrations.schema_migrations
                WHERE version = '20261021130000' AND name = 'ai_cost_ledger_m2_3a'
              ) AS m23a_ok,
              EXISTS (
                SELECT 1 FROM supabase_migrations.schema_migrations
                WHERE version = '20261021140000' AND name = 'ai_cost_ledger_m2_3b'
              ) AS m23b_ok,
              EXISTS (
                SELECT 1 FROM supabase_migrations.schema_migrations
                WHERE version = '20261021150000' AND name = 'ai_budget_failure_codes_m2_3c'
              ) AS m23c_exact
            """
        )
        m1s2_ok, m23a_ok, m23b_ok, m23c_exact = cur.fetchone()

        cur.execute(
            """
            SELECT version, name FROM supabase_migrations.schema_migrations
            WHERE version = '20261021150000' OR name = 'ai_budget_failure_codes_m2_3c'
            ORDER BY version
            """
        )
        m23c_rows = [(r[0], r[1]) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT c.contype, c.convalidated, pg_get_constraintdef(c.oid)
            FROM pg_constraint c
            JOIN pg_class t ON c.conrelid = t.oid
            JOIN pg_namespace n ON t.relnamespace = n.oid
            WHERE n.nspname = 'v3' AND t.relname = 'video_work_intents'
              AND c.conname = 'video_work_failure_metadata_chk'
            """
        )
        con_rows = cur.fetchall()

        cur.execute(
            """
            SELECT p.prosrc, p.prosecdef, p.proconfig, l.lanname,
                   pg_get_function_identity_arguments(p.oid) AS args,
                   pg_get_function_result(p.oid) AS result_type,
                   p.proacl IS NOT NULL AS has_explicit_acl
            FROM pg_proc p
            JOIN pg_namespace n ON p.pronamespace = n.oid
            JOIN pg_language l ON p.prolang = l.oid
            WHERE n.nspname = 'v3' AND p.proname = 'record_content_work_failure'
            """
        )
        rpc_rows = cur.fetchall()

        cur.execute(
            """
            SELECT
              has_function_privilege('public', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'),
              has_function_privilege('anon', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'),
              has_function_privilege('authenticated', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'),
              has_function_privilege('service_role', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute')
            """
        )
        pub_exec, anon_exec, auth_exec, srv_exec = cur.fetchone()
        grants = {
            "public": bool(pub_exec),
            "anon": bool(anon_exec),
            "authenticated": bool(auth_exec),
            "service_role": bool(srv_exec),
        }

        fixture_residue = query_fixture_residue(cur, tracked_ids)

    problems: list[str] = []
    if not (m1s2_ok and m23a_ok and m23b_ok):
        problems.append(f"Prerequisite migrations missing: m1s2={m1s2_ok}, m23a={m23a_ok}, m23b={m23b_ok}")

    if m23c_rows and not (len(m23c_rows) == 1 and m23c_exact):
        problems.append(f"Unexpected M2.3c ledger rows: {m23c_rows}")

    constraint_state = "MISSING"
    constraint_def_norm = ""
    if len(con_rows) != 1:
        problems.append(f"Expected 1 video_work_failure_metadata_chk constraint, found {len(con_rows)}")
    else:
        contype, convalidated, con_def = con_rows[0]
        if isinstance(contype, bytes):
            contype = contype.decode()
        constraint_def_norm = norm_ws(con_def)
        if contype != "c" or not convalidated:
            problems.append(f"Constraint metadata invalid: contype={contype}, convalidated={convalidated}")
        if constraint_def_norm == exp["base_constraint"]:
            constraint_state = "BASE"
        elif constraint_def_norm == exp["m23c_constraint"]:
            constraint_state = "M23C"
        else:
            constraint_state = "DRIFT"
            problems.append(f"Constraint definition matches neither BASE nor M23C: {constraint_def_norm}")

    rpc_state = "MISSING"
    live_prosrc_md5 = ""
    rpc_meta: dict[str, Any] = {}
    if len(rpc_rows) != 1:
        problems.append(f"Expected 1 overload of v3.record_content_work_failure, found {len(rpc_rows)}")
    else:
        prosrc, prosecdef, proconfig, lanname, args, result_type, has_acl = rpc_rows[0]
        norm_live = norm_sql(prosrc)
        live_prosrc_md5 = hashlib.md5(norm_live.encode("utf-8")).hexdigest()
        rpc_meta = {
            "args": args,
            "result_type": result_type,
            "language": lanname,
            "security_definer": bool(prosecdef),
            "proconfig": list(proconfig) if proconfig else [],
            "has_explicit_acl": bool(has_acl),
            "norm_prosrc_md5": live_prosrc_md5,
        }
        if args != EXPECTED_RPC_ARGS:
            problems.append(f"RPC args mismatch: {args!r} != {EXPECTED_RPC_ARGS!r}")
        if result_type != EXPECTED_RPC_RESULT:
            problems.append(f"RPC return type mismatch: {result_type!r} != {EXPECTED_RPC_RESULT!r}")
        if lanname != EXPECTED_RPC_LANG:
            problems.append(f"RPC language mismatch: {lanname!r} != {EXPECTED_RPC_LANG!r}")
        if bool(prosecdef) is not False:
            problems.append("RPC must be SECURITY INVOKER (prosecdef=False), found SECURITY DEFINER")
        if (list(proconfig) if proconfig else []) != EXPECTED_RPC_PROCONFIG:
            problems.append(f"RPC proconfig mismatch: {proconfig!r} != {EXPECTED_RPC_PROCONFIG!r}")
        if not has_acl or grants != EXPECTED_RPC_GRANTS:
            problems.append(f"RPC grants mismatch: has_acl={has_acl}, grants={grants} != {EXPECTED_RPC_GRANTS}")

        if norm_live == exp["base_prosrc"]:
            rpc_state = "BASE"
        elif norm_live == exp["m23c_prosrc"]:
            rpc_state = "M23C"
        else:
            rpc_state = "DRIFT"
            problems.append(f"RPC prosrc (md5={live_prosrc_md5}) matches neither BASE nor M23C")

    if any(fixture_residue.values()):
        problems.append(f"Fixture residue non-zero: {fixture_residue}")

    if active_apply_sessions:
        overall = "ACTIVE_APPLY_SESSION"
    elif problems:
        overall = "DRIFT_OR_INVALID"
    elif not m23c_exact and constraint_state == "BASE" and rpc_state == "BASE":
        overall = "BASE"
    elif m23c_exact and constraint_state == "M23C" and rpc_state == "M23C":
        overall = "M23C_APPLIED"
    else:
        overall = "PARTIAL_OR_MISMATCH"
        problems.append(
            f"Inconsistent version state: ledger_m23c={m23c_exact}, "
            f"constraint={constraint_state}, rpc={rpc_state}"
        )

    return {
        "overall": overall,
        "active_apply_sessions": active_apply_sessions,
        "prerequisites": {"m1s2": bool(m1s2_ok), "m23a": bool(m23a_ok), "m23b": bool(m23b_ok)},
        "ledger_m23c": bool(m23c_exact),
        "constraint_state": constraint_state,
        "constraint_def": constraint_def_norm,
        "rpc_state": rpc_state,
        "rpc_meta": rpc_meta,
        "grants": grants,
        "fixture_residue": fixture_residue,
        "problems": problems,
    }


def load_tracked_ids(manifest_path: Path | None) -> dict[str, list[str]]:
    tracked = empty_tracked_ids()
    if manifest_path and manifest_path.exists():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for k in tracked:
            tracked[k] = list(dict.fromkeys(data.get("tracked_ids", {}).get(k, [])))
    return tracked


def save_tracked_ids(manifest_path: Path | None, tracked_ids: dict[str, list[str]]) -> None:
    if manifest_path:
        deduped = {k: list(dict.fromkeys(v)) for k, v in tracked_ids.items()}
        manifest_path.write_text(json.dumps({"tracked_ids": deduped}, indent=2), encoding="utf-8")


def instrument_fixture_tracking(
    m23c_mod: Any,
    tracked_ids: dict[str, list[str]],
    manifest_path: Path | None = None,
) -> None:
    """Wrap fixture builders in verify_content_failure_pg_m2_3c so every created UUID is recorded and flushed."""
    orig_video = m23c_mod._video
    orig_learning = m23c_mod._learning_intent
    orig_region = m23c_mod._region_intent

    m23c_mod._m23c_tracked_ids = tracked_ids
    m23c_mod._m23c_manifest_path = manifest_path
    if getattr(m23c_mod, "_m23c_instrumented", False):
        return

    def _flush() -> None:
        save_tracked_ids(m23c_mod._m23c_manifest_path, m23c_mod._m23c_tracked_ids)

    def tracked_video(cur) -> str:
        vid = orig_video(cur)
        m23c_mod._m23c_tracked_ids["videos"].append(vid)
        _flush()
        return vid

    def tracked_learning_intent(cur, **kwargs):
        vid, iid = orig_learning(cur, **kwargs)
        m23c_mod._m23c_tracked_ids["video_work_intents"].append(iid)
        _flush()
        return vid, iid

    def tracked_region_intent(cur, **kwargs):
        vid, rid, iid = orig_region(cur, **kwargs)
        m23c_mod._m23c_tracked_ids["video_region_preparations"].append(rid)
        m23c_mod._m23c_tracked_ids["video_work_intents"].append(iid)
        cur.execute("SELECT id::text FROM v3.video_transcripts WHERE video_id = %s", (vid,))
        for (tid,) in cur.fetchall():
            m23c_mod._m23c_tracked_ids["video_transcripts"].append(tid)
        cur.execute(
            """
            SELECT s.id::text FROM v3.transcript_segments s
            JOIN v3.video_transcripts t ON s.transcript_id = t.id
            WHERE t.video_id = %s
            """,
            (vid,),
        )
        for (sid,) in cur.fetchall():
            m23c_mod._m23c_tracked_ids["transcript_segments"].append(sid)
        _flush()
        return vid, rid, iid

    m23c_mod._video = tracked_video
    m23c_mod._learning_intent = tracked_learning_intent
    m23c_mod._region_intent = tracked_region_intent
    m23c_mod._m23c_instrumented = True


def supplementary_counts(cur, m23c_mod: Any) -> dict[str, int]:
    cur.execute(m23c_mod.COUNTS_SQL)
    return {k: int(v) for k, v in zip(m23c_mod.COUNT_NAMES, cur.fetchone())}


def run_rollback_rehearsal(conn, manifest_path: Path | None = None) -> dict[str, Any]:
    """Step 2: Apply M2.3c DDL and run all 19 cases inside one rolled-back transaction."""
    m23c = load_fixture_module()

    m23c.psycopg2 = psycopg2
    tracked_ids = load_tracked_ids(manifest_path)
    instrument_fixture_tracking(m23c, tracked_ids, manifest_path=manifest_path)

    pre_state = inspect_state(conn, tracked_ids)
    check(
        pre_state["overall"] == "BASE",
        f"Preflight before rollback-rehearsal must be BASE, got {pre_state['overall']}: {pre_state['problems']}",
    )

    ddl_sql = M23C_FILE.read_text(encoding="utf-8")
    conn.autocommit = False
    case_results: list[dict[str, Any]] = []
    try:
        with conn.cursor() as cur:
            before_table_counts = supplementary_counts(cur, m23c)
            cur.execute(ddl_sql)

            for idx, (name, body) in enumerate(m23c.ALL_CASES, 1):
                sp = f"m23c_rehearsal_{idx}"
                cur.execute(f"SAVEPOINT {sp}")
                try:
                    observed = body(cur)
                    status = "PASS"
                    error = None
                except Exception as exc:  # noqa: BLE001
                    status = "FAIL"
                    error = f"{type(exc).__name__}: {exc}"
                finally:
                    cur.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                    cur.execute(f"RELEASE SAVEPOINT {sp}")
                    cur.execute("RESET ROLE")

                f_res = query_fixture_residue(cur, tracked_ids)
                if any(f_res.values()):
                    status = "FAIL"
                    error = f"{error or ''} | fixture_residue={f_res}".strip(" |")
                entry: dict[str, Any] = {"case": name, "status": status, "fixture_residue": f_res}
                if status == "PASS":
                    entry["observed"] = observed
                else:
                    entry["error"] = error
                case_results.append(entry)
    finally:
        conn.rollback()
        conn.autocommit = True

    save_tracked_ids(manifest_path, tracked_ids)

    post_state = inspect_state(conn, tracked_ids)
    with conn.cursor() as cur:
        after_table_counts = supplementary_counts(cur, m23c)

    passed = sum(1 for c in case_results if c["status"] == "PASS")
    check(passed == len(m23c.ALL_CASES), f"Rollback rehearsal cases failed: {[c for c in case_results if c['status'] != 'PASS']}")
    check(
        post_state["overall"] == "BASE",
        f"Post-rollback state must return to BASE, got {post_state['overall']}: {post_state['problems']}",
    )
    return {
        "mode": "rollback-rehearsal",
        "passed": passed,
        "total": len(case_results),
        "post_rollback_overall": post_state["overall"],
        "fixture_residue": post_state["fixture_residue"],
        "supplementary_table_counts": {
            "before": before_table_counts,
            "after": after_table_counts,
        },
        "cases": case_results,
    }


def run_post_apply(conn, manifest_path: Path | None = None, report_path: Path | None = None) -> dict[str, Any]:
    """Step 4: Verify full M23C_APPLIED state and run all 19 cases in per-case rolled-back transactions."""
    m23c = load_fixture_module()

    m23c.psycopg2 = psycopg2
    tracked_ids = load_tracked_ids(manifest_path)
    instrument_fixture_tracking(m23c, tracked_ids, manifest_path=manifest_path)

    state = inspect_state(conn, tracked_ids)
    check(
        state["overall"] == "M23C_APPLIED",
        f"Post-apply state check failed: expected M23C_APPLIED, got {state['overall']}: {state['problems']}",
    )

    conn.autocommit = True
    with conn.cursor() as cur:
        before_table_counts = supplementary_counts(cur, m23c)

    case_results: list[dict[str, Any]] = []
    for name, body in m23c.ALL_CASES:
        with conn.cursor() as cur:
            cur.execute("BEGIN")
            try:
                observed = body(cur)
                status = "PASS"
                error = None
            except Exception as exc:  # noqa: BLE001
                status = "FAIL"
                error = f"{type(exc).__name__}: {exc}"
            finally:
                cur.execute("ROLLBACK")
            f_res = query_fixture_residue(cur, tracked_ids)
        if any(f_res.values()):
            status = "FAIL"
            error = f"{error or ''} | fixture_residue={f_res}".strip(" |")
        entry: dict[str, Any] = {"case": name, "status": status, "fixture_residue": f_res}
        if status == "PASS":
            entry["observed"] = observed
        else:
            entry["error"] = error
        case_results.append(entry)

    save_tracked_ids(manifest_path, tracked_ids)

    final_state = inspect_state(conn, tracked_ids)
    with conn.cursor() as cur:
        after_table_counts = supplementary_counts(cur, m23c)

    passed = sum(1 for c in case_results if c["status"] == "PASS")
    report = {
        "verified_utc": datetime.now(UTC).isoformat(),
        "mode": "post-apply",
        "state": final_state,
        "passed": passed,
        "failed": len(case_results) - passed,
        "fixture_residue": final_state["fixture_residue"],
        "supplementary_table_counts": {
            "before": before_table_counts,
            "after": after_table_counts,
        },
        "cases": case_results,
    }
    if report_path:
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")

    check(passed == len(m23c.ALL_CASES), f"Post-apply cases failed: {[c for c in case_results if c['status'] != 'PASS']}")
    check(final_state["overall"] == "M23C_APPLIED", f"Final state after cases invalid: {final_state['problems']}")
    return report


def reconcile_uncertain_commit(conn, tracked_ids: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Step 5.3: Reconcile an uncertain COMMIT using the full state inspection."""
    state = inspect_state(conn, tracked_ids)
    if state["overall"] == "BASE":
        decision = "SAFE_TO_RETRY_APPLY"
    elif state["overall"] == "M23C_APPLIED":
        decision = "COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY"
    else:
        raise VerificationFailed(
            f"STOP: Uncertain commit cannot continue automatically (overall={state['overall']}, "
            f"active_sessions={state['active_apply_sessions']}, problems={state['problems']})"
        )
    return {"decision": decision, "state": state}


def verify_cleanup(conn, manifest_path: Path | None = None) -> dict[str, Any]:
    """Step 5.1: Verify 0 fixture residue by tracked fixture UUIDs and fixture markers."""
    m23c = load_fixture_module()

    tracked_ids = load_tracked_ids(manifest_path)

    with conn.cursor() as cur:
        residue = query_fixture_residue(cur, tracked_ids)
        table_counts = supplementary_counts(cur, m23c)

    clean = not any(residue.values())
    check(clean, f"Cleanup verification failed: fixture residue is non-zero: {residue}")
    return {
        "mode": "verify-cleanup",
        "clean": clean,
        "tracked_id_counts": {k: len(v) for k, v in tracked_ids.items()},
        "fixture_residue": residue,
        "supplementary_table_counts": table_counts,
    }


def resolve_dsn(args: argparse.Namespace, env: dict[str, str]) -> str:
    if args.target == "dev":
        check(args.confirm_dev, "--target dev requires --confirm-dev (owner approval required)")
        ref = env.get("DEEPLINGO_IT_PROJECT_REF", "")
        dsn = env.get("DEEPLINGO_LEDGER_PG_DSN", "")
        check(ref == DEV_PROJECT_REF, f"DEEPLINGO_IT_PROJECT_REF must be {DEV_PROJECT_REF!r}, got {ref!r}")
        check(bool(dsn) and ref in dsn, "DEEPLINGO_LEDGER_PG_DSN is missing or does not contain the dev project ref")
        check(":6543" not in dsn and "port=6543" not in dsn, "Transaction pooler (port 6543) is forbidden")
        return dsn
    check(bool(args.local_dsn), "--target local requires --local-dsn")
    check(
        bool(re.search(r"/tmp/deeplingo-m23a-pg\.[A-Za-z0-9]{6}/socket", args.local_dsn))
        and "55433" in args.local_dsn,
        "--local-dsn must point to the disposable /tmp/deeplingo-m23a-pg.XXXXXX/socket on port 55433",
    )
    return args.local_dsn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=("local", "dev"), required=True)
    ap.add_argument("--confirm-dev", action="store_true")
    ap.add_argument("--local-dsn", default="")
    ap.add_argument("--driver-path", default=os.environ.get("DRIVER_PATH", ""))
    ap.add_argument(
        "--mode",
        choices=("preflight", "rollback-rehearsal", "reconcile", "post-apply", "verify-cleanup"),
        required=True,
    )
    ap.add_argument("--manifest", type=Path, default=Path("it-m23c-manifest.json"))
    ap.add_argument("--report", type=Path, default=Path("it-m23c-dev-results.json"))
    args = ap.parse_args(argv)

    try:
        dsn = resolve_dsn(args, os.environ)
        load_driver(args.driver_path)
        conn = psycopg2.connect(dsn, application_name=f"m23c-{args.mode}")
        conn.autocommit = True
        try:
            if args.mode == "preflight":
                conn.set_session(readonly=True, autocommit=True)
                state = inspect_state(conn)
                print(json.dumps(state, indent=2, ensure_ascii=False))
                check(
                    state["overall"] == "BASE",
                    f"Preflight failed: expected BASE state, got {state['overall']}: {state['problems']}",
                )
            elif args.mode == "rollback-rehearsal":
                out = run_rollback_rehearsal(conn, manifest_path=args.manifest)
                print(json.dumps({k: v for k, v in out.items() if k != "cases"}, indent=2, ensure_ascii=False))
            elif args.mode == "reconcile":
                conn.set_session(readonly=True, autocommit=True)
                out = reconcile_uncertain_commit(conn)
                print(json.dumps(out, indent=2, ensure_ascii=False))
            elif args.mode == "post-apply":
                out = run_post_apply(conn, manifest_path=args.manifest, report_path=args.report)
                print(json.dumps({k: v for k, v in out.items() if k != "cases"}, indent=2, ensure_ascii=False))
            elif args.mode == "verify-cleanup":
                conn.set_session(readonly=True, autocommit=True)
                out = verify_cleanup(conn, manifest_path=args.manifest)
                print(json.dumps(out, indent=2, ensure_ascii=False))
        finally:
            conn.close()
        return 0
    except VerificationFailed as exc:
        print(f"VERIFICATION_FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

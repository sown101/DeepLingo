"""M2.3c: check the draft failure-code migration (`20261021150000`) on a disposable local PostgreSQL.

It replays ONLY the content migrations the work-failure RPC depends on, in repository order, each in its own
transaction, and reports every file it applied. It does not replay the whole legacy chain (numbered 001-035 and the
Supabase-dependent product migrations), and it never touches a development database.

Run inside WSL from backend/, against a cluster from ledger_pg_runtime_m2_3a.sh:
  python3 -I scripts/platform/verify_content_failure_pg_m2_3c.py --runtime /tmp/deeplingo-m23a-pg.XXXXXX
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "supabase" / "migrations"
DB = "deeplingo_m23c_it"
PORT = 55433
# Only what the failure RPC needs, in repository order. Each entry is a file name under supabase/migrations.
# Every migration in repository (filename) order up to the M2.3c draft, as Supabase applies them. The M2.3a/M2.3b ledger
# drafts are not needed by the failure RPC and are left out here; each is checked by its own harness.
EXCLUDED = frozenset({"20261021130000_ai_cost_ledger_m2_3a.sql", "20261021140000_ai_cost_ledger_m2_3b.sql",
                       # Reviewed but failed; 20261001115831 is its replacement and the repo says never replay both.
                       "20261001041627_content_retry_policy_v6b2e.sql"})
# Skipped, not replayed: each needs the legacy `public` baseline, which is NOT in this repository (see
# docs/runbooks/supabase-security-and-migration-ledger.md). The report names every skip; the rehearsal is partial.
SKIPPED_LEGACY = {
    "20260920155040_v5l1_supabase_security_hardening.sql": "alters public.language_config (legacy table, not in repo)",
}
LAST = "20261021150000_ai_budget_failure_codes_m2_3c.sql"


LEDGER_DRAFTS = frozenset({"20261021130000_ai_cost_ledger_m2_3a.sql", "20261021140000_ai_cost_ledger_m2_3b.sql"})


def replay_files(include_ledger: bool = False) -> tuple[str, ...]:
    """The ordered chain. `include_ledger` adds the M2.3a/M2.3b ledger drafts, which the integration suite needs."""
    names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    skipped = EXCLUDED - LEDGER_DRAFTS if include_ledger else EXCLUDED
    return tuple(name for name in names
                 if name <= LAST and name not in skipped and name not in SKIPPED_LEGACY)


REPLAY = replay_files()
ROLES = """
create role anon nologin noinherit;
create role authenticated nologin noinherit;
create role service_role nologin noinherit bypassrls;
create role authenticator login noinherit;
grant anon, authenticated, service_role to authenticator;
"""


def connect(dsn: str):
    global psycopg2
    import psycopg2  # noqa: PLC0415 - the run host's psycopg2 (the runtime's), loaded by the caller

    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def replay(runtime: Path, log: list[dict], db_name: str = DB, files: tuple[str, ...] | None = None) -> None:
    admin = connect(f"host={runtime}/socket port={PORT} dbname=postgres user=postgres")
    with admin.cursor() as cur:
        cur.execute("select count(*) from pg_roles where rolname in ('anon','authenticated','service_role','authenticator')")
        if cur.fetchone()[0] == 0:
            cur.execute(ROLES)
        cur.execute(f"drop database if exists {db_name}")
        cur.execute(f"create database {db_name} encoding 'UTF8' template template0")
    admin.close()
    db = connect(f"host={runtime}/socket port={PORT} dbname={db_name} user=postgres")
    with db.cursor() as cur:
        # Supabase provides `auth` (users, uid()); plain PostgreSQL does not. A minimal local stand-in only.
        cur.execute("create schema auth; create table auth.users (id uuid primary key);"
                    "create function auth.uid() returns uuid language sql stable as $$ select null::uuid $$;")
        cur.execute("create schema v3; grant usage on schema v3 to anon, authenticated, service_role;"
                    "create schema extensions; grant usage on schema extensions to anon, authenticated, service_role;"
                    "alter default privileges for role postgres in schema v3 grant all on tables to anon, authenticated;"
                    "alter default privileges for role postgres in schema v3 grant execute on functions to anon, authenticated;")
    for name in (files or REPLAY):
        sql = (MIGRATIONS / name).read_text(encoding="utf-8")
        try:  # each file manages its own begin/commit, as the migration runner applies it
            with db.cursor() as cur:
                cur.execute(sql)
            log.append({"migration": name, "status": "applied"})
        except Exception as exc:  # noqa: BLE001 - the replay reports the first failing file and stops
            with db.cursor() as cur:
                cur.execute("rollback")  # a failed file may leave its own transaction open
            log.append({"migration": name, "status": "failed", "error": " | ".join(str(exc).strip().splitlines())})
            break
    db.close()


FUTURE = "now() + interval '1 hour'"
PAST_LEASE = "now() - interval '1 minute'"
RPC = "select v3.record_content_work_failure(%s::uuid, %s::uuid, %s::bigint, %s::text, %s::text, %s::boolean)"
TOKEN = "11111111-1111-4111-8111-111111111111"


def _video(cur) -> str:
    cur.execute("insert into v3.videos (external_video_id, original_language_code, title, processing_status, "
                "learning_status) values ('m23c', 'en', 'M2.3c check', 'learning_objects_ready', 'processing') "
                "returning id::text")
    return cur.fetchone()[0]


def _learning_intent(cur, *, lease=FUTURE, claimed="now() - interval '2 hours'", epoch=1):
    video = _video(cur)
    cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, claim_token, claim_epoch, "
                "claimed_at, lease_expires_at) values (%s, 'learning_preparation', 1, 'running', %s, "
                + str(epoch) + ", " + claimed + ", " + lease + ") returning id::text", (video, TOKEN))
    return video, cur.fetchone()[0]


def _call(cur, intent, token, epoch, cls, code, explicit):
    cur.execute(RPC, (intent, token, epoch, cls, code, explicit))
    return cur.fetchone()[0]


def _intent_row(cur, intent) -> dict:
    cur.execute("select state, failure_class, failure_code, next_retry_at is not null "
                "from v3.video_work_intents where id = %s", (intent,))
    state, cls, code, retry = cur.fetchone()
    return {"state": state, "failure_class": cls, "failure_code": code, "retry_scheduled": retry}


def _video_status(cur, video) -> str:
    cur.execute("select learning_status from v3.videos where id = %s", (video,))
    return cur.fetchone()[0]


def _refused(cur, sqlstate, sql, params):
    cur.execute("savepoint m23c")
    try:
        cur.execute(sql, params)
    except psycopg2.Error as exc:  # noqa: F821 - psycopg2 is loaded by replay()/main()
        cur.execute("rollback to savepoint m23c")
        assert exc.pgcode == sqlstate, f"expected {sqlstate}, got {exc.pgcode}: {exc.pgerror}"
        return exc.pgcode
    raise AssertionError(f"expected SQLSTATE {sqlstate}, the call succeeded")


def case_permanent_budget_exhausted_fails_the_video(cur):
    video, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 1, "permanent", "budget_exhausted", False)
    row = _intent_row(cur, intent)
    assert result == "failed" and row == {"state": "failed", "failure_class": "permanent",
                                          "failure_code": "budget_exhausted", "retry_scheduled": False}, (result, row)
    assert _video_status(cur, video) == "failed"
    return {"result": result, **row}


def case_transient_budget_unavailable_is_retried_later(cur):
    video, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 1, "transient", "budget_unavailable", True)
    row = _intent_row(cur, intent)
    assert result == "pending" and row["state"] == "pending" and row["failure_code"] == "budget_unavailable", (result, row)
    assert row["retry_scheduled"] is True
    assert _video_status(cur, video) == "not_started"  # the migration's retry-due state, not failed
    return {"result": result, **row}


def case_permanent_configuration_error_fails_the_video(cur):
    _video_id, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 1, "permanent", "configuration_error", False)
    assert result == "failed" and _intent_row(cur, intent)["failure_code"] == "configuration_error"
    return {"result": result}


def case_permanent_with_explicit_retry_is_refused(cur):
    _video_id, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    return {"sqlstate": _refused(cur, "22023", RPC, (intent, TOKEN, 1, "permanent", "budget_exhausted", True))}


def case_unknown_budget_code_is_refused(cur):
    _video_id, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    return {"sqlstate": _refused(cur, "22023", RPC, (intent, TOKEN, 1, "permanent", "budget_bogus", False))}


def case_expired_lease_loses_ownership(cur):
    _video_id, intent = _learning_intent(cur, lease=PAST_LEASE)
    cur.execute("set local role service_role")
    code = _refused(cur, "DL001", RPC, (intent, TOKEN, 1, "transient", "budget_unavailable", True))
    cur.execute("reset role")
    assert _intent_row(cur, intent)["state"] == "running"  # nothing was recorded
    return {"sqlstate": code}


def case_wrong_token_loses_ownership(cur):
    _video_id, intent = _learning_intent(cur)
    cur.execute("set local role service_role")
    code = _refused(cur, "DL001", RPC, (intent, "22222222-2222-4222-8222-222222222222", 1, "permanent",
                                        "budget_exhausted", False))
    cur.execute("reset role")
    assert _intent_row(cur, intent)["state"] == "running"
    return {"sqlstate": code}


def case_wrong_epoch_loses_ownership(cur):
    _video_id, intent = _learning_intent(cur, epoch=2)
    cur.execute("set local role service_role")
    return {"sqlstate": _refused(cur, "DL001", RPC, (intent, TOKEN, 1, "permanent", "budget_exhausted", False))}


def case_the_table_accepts_the_budget_codes_and_refuses_others(cur):
    _video_id, intent = _learning_intent(cur)
    accept = ("update v3.video_work_intents set state = 'failed', claim_token = null, lease_expires_at = null, "
              "failure_class = 'permanent', failure_code = %s, last_error_at = now() where id = %s")
    cur.execute("savepoint m23c")
    cur.execute(accept, ("budget_exhausted", intent))  # accepted
    cur.execute("rollback to savepoint m23c")
    code = _refused(cur, "23514", accept, ("budget_bogus", intent))
    return {"budget_exhausted_accepted": True, "budget_bogus_sqlstate": code}


def case_grants_keep_the_rpc_service_role_only(cur):
    cur.execute("select has_function_privilege('anon', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', "
                "'execute'), has_function_privilege('authenticated', "
                "'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', 'execute'), "
                "has_function_privilege('service_role', 'v3.record_content_work_failure(uuid,uuid,bigint,text,text,boolean)', "
                "'execute')")
    anon, authenticated, service = cur.fetchone()
    assert (anon, authenticated, service) == (False, False, True), (anon, authenticated, service)
    return {"anon": anon, "authenticated": authenticated, "service_role": service}


CASES = (
    ("permanent_budget_exhausted_fails_the_video", case_permanent_budget_exhausted_fails_the_video),
    ("transient_budget_unavailable_is_retried_later", case_transient_budget_unavailable_is_retried_later),
    ("permanent_configuration_error_fails_the_video", case_permanent_configuration_error_fails_the_video),
    ("permanent_with_explicit_retry_is_refused", case_permanent_with_explicit_retry_is_refused),
    ("unknown_budget_code_is_refused", case_unknown_budget_code_is_refused),
    ("expired_lease_loses_ownership", case_expired_lease_loses_ownership),
    ("wrong_token_loses_ownership", case_wrong_token_loses_ownership),
    ("wrong_epoch_loses_ownership", case_wrong_epoch_loses_ownership),
    ("the_table_accepts_the_budget_codes_and_refuses_others", case_the_table_accepts_the_budget_codes_and_refuses_others),
    ("grants_keep_the_rpc_service_role_only", case_grants_keep_the_rpc_service_role_only),
)


def _region_intent(cur, *, epoch: int = 1, lease: str = FUTURE, claimed: str = "now() - interval '2 hours'"):
    """A video with one transcript segment, one region over it (status processing), and its running region intent."""
    video = _video(cur)
    cur.execute("insert into v3.video_transcripts (video_id, language_code, is_original) values (%s, 'en', true) "
                "returning id::text", (video,))
    transcript = cur.fetchone()[0]
    cur.execute("insert into v3.transcript_segments (transcript_id, sequence_number, start_ms, end_ms, text) "
                "values (%s, 1, 0, 4000, 'ended up at') returning id::text", (transcript,))
    segment = cur.fetchone()[0]
    cur.execute("insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id, "
                "start_sequence, end_sequence, support_language_code, preparation_version, status) "
                "values (%s, %s, %s, %s, 1, 1, 'vi', 'm23c-check', 'processing') returning id::text",
                (video, transcript, segment, segment))
    region = cur.fetchone()[0]
    cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, claim_token, claim_epoch, "
                "claimed_at, lease_expires_at, region_preparation_id) values (%s, 'region_preparation', 1, 'running', "
                "%s, " + str(epoch) + ", " + claimed + ", " + lease + ", %s) returning id::text",
                (video, TOKEN, region))
    return video, region, cur.fetchone()[0]


def _region_row(cur, region) -> dict:
    cur.execute("select status, failure_code, retryable from v3.video_region_preparations where id = %s", (region,))
    status, code, retryable = cur.fetchone()
    return {"status": status, "failure_code": code, "retryable": retryable}


def case_region_budget_exhausted_fails_the_region(cur):
    _video_id, region, intent = _region_intent(cur)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 1, "permanent", "budget_exhausted", False)
    intent_row, region_row = _intent_row(cur, intent), _region_row(cur, region)
    assert result == "failed", result
    assert intent_row == {"state": "failed", "failure_class": "permanent", "failure_code": "budget_exhausted",
                          "retry_scheduled": False}, intent_row
    assert region_row == {"status": "failed", "failure_code": "preparation_failed", "retryable": False}, region_row
    return {"result": result, "intent": intent_row, "region": region_row}


def case_region_budget_unavailable_is_retried_later(cur):
    _video_id, region, intent = _region_intent(cur)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 1, "transient", "budget_unavailable", True)
    intent_row, region_row = _intent_row(cur, intent), _region_row(cur, region)
    assert result == "pending", result
    assert intent_row["state"] == "pending" and intent_row["failure_code"] == "budget_unavailable"
    assert intent_row["retry_scheduled"] is True, intent_row
    # retryable means "retry by hand after a terminal failure"; while the intent holds a scheduled retry it is false
    assert region_row == {"status": "pending", "failure_code": None, "retryable": False}, region_row
    return {"result": result, "intent": intent_row, "region": region_row}


def case_region_retries_exhausted_fails_the_region(cur):
    _video_id, region, intent = _region_intent(cur, epoch=3)  # the third claim: no retry budget left
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 3, "transient", "budget_unavailable", True)
    intent_row, region_row = _intent_row(cur, intent), _region_row(cur, region)
    assert result == "failed", result
    assert intent_row["state"] == "failed" and intent_row["failure_code"] == "budget_unavailable"
    assert intent_row["retry_scheduled"] is False, intent_row
    assert region_row == {"status": "failed", "failure_code": "preparation_failed", "retryable": True}, region_row
    return {"result": result, "intent": intent_row, "region": region_row}


def case_region_expired_claim_loses_ownership(cur):
    _video_id, region, intent = _region_intent(cur, lease=PAST_LEASE)
    cur.execute("set local role service_role")
    code = _refused(cur, "DL001", RPC, (intent, TOKEN, 1, "transient", "budget_unavailable", True))
    cur.execute("reset role")
    assert _intent_row(cur, intent)["state"] == "running"
    assert _region_row(cur, region)["status"] == "processing"  # the region was not touched
    return {"sqlstate": code}


def case_region_wrong_token_loses_ownership(cur):
    _video_id, region, intent = _region_intent(cur)
    cur.execute("set local role service_role")
    code = _refused(cur, "DL001", RPC, (intent, "22222222-2222-4222-8222-222222222222", 1, "permanent",
                                        "budget_exhausted", False))
    cur.execute("reset role")
    assert _region_row(cur, region)["status"] == "processing"
    return {"sqlstate": code}


def case_region_permanent_with_explicit_retry_is_refused(cur):
    _video_id, region, intent = _region_intent(cur)
    cur.execute("set local role service_role")
    return {"sqlstate": _refused(cur, "22023", RPC, (intent, TOKEN, 1, "permanent", "budget_exhausted", True))}


def case_video_retries_exhausted_fails_the_video(cur):
    video, intent = _learning_intent(cur, epoch=3)
    cur.execute("set local role service_role")
    result = _call(cur, intent, TOKEN, 3, "transient", "budget_unavailable", True)
    assert result == "failed" and _intent_row(cur, intent)["state"] == "failed"
    assert _video_status(cur, video) == "failed"
    return {"result": result}


def _denied_for(role: str):
    def case(cur):
        _video_id, intent = _learning_intent(cur)
        cur.execute(f"set local role {role}")
        code = _refused(cur, "42501", RPC, (intent, TOKEN, 1, "permanent", "budget_exhausted", False))
        cur.execute("reset role")
        assert _intent_row(cur, intent)["state"] == "running"  # the refused call changed nothing
        return {"role": role, "sqlstate": code}
    case.__name__ = f"case_{role}_cannot_call_the_rpc"
    return case


REGION_CASES = (
    ("region_budget_exhausted_fails_the_region", case_region_budget_exhausted_fails_the_region),
    ("region_budget_unavailable_is_retried_later", case_region_budget_unavailable_is_retried_later),
    ("region_retries_exhausted_fails_the_region", case_region_retries_exhausted_fails_the_region),
    ("region_expired_claim_loses_ownership", case_region_expired_claim_loses_ownership),
    ("region_wrong_token_loses_ownership", case_region_wrong_token_loses_ownership),
    ("region_permanent_with_explicit_retry_is_refused", case_region_permanent_with_explicit_retry_is_refused),
    ("video_retries_exhausted_fails_the_video", case_video_retries_exhausted_fails_the_video),
    ("anon_cannot_call_the_rpc", _denied_for("anon")),
    ("authenticated_cannot_call_the_rpc", _denied_for("authenticated")),
)
ALL_CASES = CASES + REGION_CASES

COUNTS_SQL = ("select (select count(*) from v3.videos), (select count(*) from v3.video_work_intents), "
              "(select count(*) from v3.video_region_preparations), (select count(*) from v3.video_transcripts), "
              "(select count(*) from v3.transcript_segments)")
COUNT_NAMES = ("videos", "video_work_intents", "video_region_preparations", "video_transcripts", "transcript_segments")


def _counts(db) -> dict:
    with db.cursor() as cur:
        cur.execute(COUNTS_SQL)
        return dict(zip(COUNT_NAMES, cur.fetchone()))


def run_cases(runtime: Path) -> tuple[list[dict], dict]:
    """Each case runs in one transaction that is always rolled back. A case PASSES only when its assertions hold AND the
    table counts after the rollback equal the baseline taken before any case: residue is a failure, never a note."""
    db = connect(f"host={runtime}/socket port={PORT} dbname={DB} user=postgres")
    baseline = _counts(db)
    results = []
    for name, body in ALL_CASES:
        with db.cursor() as cur:
            cur.execute("begin")
            try:
                observed = body(cur)
                entry = {"case": name, "status": "PASS", "observed": observed}
            except Exception as exc:  # noqa: BLE001 - every case is reported; the run continues
                entry = {"case": name, "status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}
            finally:
                cur.execute("rollback")
        residue = {key: value - baseline[key] for key, value in _counts(db).items()}
        entry["residue_after_rollback"] = residue
        if any(residue.values()):
            entry["status"] = "FAIL"
            entry["error"] = (entry.get("error", "") + f" | residue left after rollback: {residue}").strip(" |")
        results.append(entry)
    db.close()
    return results, baseline


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", required=True, type=Path)
    ap.add_argument("--report", required=True, type=Path, help="where the full JSON report is written")
    args = ap.parse_args(argv)
    if not re.fullmatch(r"/tmp/deeplingo-m23a-pg\.[A-Za-z0-9]{6}", str(args.runtime)):
        print("REFUSED: --runtime must be the disposable /tmp/deeplingo-m23a-pg.XXXXXX directory", file=sys.stderr)
        return 2
    sys.path.insert(0, f"{args.runtime}/runtime/usr/lib/python3/dist-packages")  # the runtime's psycopg2
    started = datetime.now(UTC).isoformat()
    log: list[dict] = []
    replay(args.runtime, log)
    report = {"started_utc": started, "database": DB, "replay": log, "cases": [], "baseline_counts": None,
              "passed": 0, "failed": 0, "ok": False}
    if log and log[-1]["status"] == "applied":
        results, baseline = run_cases(args.runtime)
        report.update(cases=results, baseline_counts=baseline)
        report["passed"] = sum(1 for item in results if item["status"] == "PASS")
        report["failed"] = len(results) - report["passed"]
        report["ok"] = report["failed"] == 0
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"replay: {[item['status'] for item in log][-1] if log else 'none'}; cases passed={report['passed']} "
          f"failed={report['failed']}; report={args.report}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

"""Offline checks of the M2.3a PostgreSQL harness: coverage of the database-only cases, target guards, the
write-ahead manifest and cleanup scoping. Nothing here connects to a database (psycopg2 is never imported)."""
import json
import re
from datetime import UTC, datetime
from typing import Any

import pytest

from scripts.platform import verify_ledger_pg_m2_3a as harness
from tests.platform.test_ai_cost_ledger import DB_ONLY_CASES

DSN = "postgresql://postgres.abcdefghijklmnopqrst:secret@aws-0-eu.pooler.supabase.com:5432/postgres"
REF = "abcdefghijklmnopqrst"


def test_the_harness_covers_every_database_only_case_exactly_once():
    assert sorted(case.covers for case in harness.CASES) == sorted(DB_ONLY_CASES)
    assert len({case.id for case in harness.CASES}) == len(harness.CASES) == 14


def test_every_case_declares_whether_it_writes_and_how():
    modes = {case.id: case.mode for case in harness.CASES}
    assert set(modes.values()) <= {"no-write", "rollback", "commit"}
    assert modes["grants"] == "no-write"
    # Cases with a second session need a committed fixture; they are never described as one rolled-back transaction.
    for concurrent in ("scope_serializes", "same_id_scoped", "same_id_unscoped", "ensure_twins",
                       "settle_vs_reserve", "sweep_vs_settle"):
        assert modes[concurrent] == "commit"


def test_the_harness_calls_exactly_the_functions_the_migration_defines():
    sql = harness.MIGRATION.read_text(encoding="utf-8") + harness.MIGRATION_B.read_text(encoding="utf-8")
    defined = set(re.findall(r"create or replace function v3\.(\w+)\(", sql))
    assert set(harness.FUNCTIONS) == defined
    for name, types in harness.FUNCTIONS.items():
        assert f"v3.{name}({', '.join(types)})" in sql.replace("\n", " ") or \
            f"function v3.{name}({', '.join(types)})" in sql  # the grant lines name the exact signature


def test_business_roles_are_application_roles_never_postgres():
    assert harness.APP_ROLES == ("service_role", "anon", "authenticated")
    assert "postgres" not in harness.APP_ROLES


def test_local_target_needs_the_disposable_runtime_socket():
    target = harness.resolve_target("local", runtime="/tmp/deeplingo-m23a-pg.Ab12Cd", env={})
    assert "user=authenticator" in target.app_dsn and "/tmp/deeplingo-m23a-pg.Ab12Cd/socket" in target.app_dsn
    assert "user=postgres" in target.admin_dsn
    for bad in (None, "/tmp/other", "/tmp/deeplingo-m23a-pg.Ab12Cd/../x", "/home/x/deeplingo-m23a-pg.Ab12Cd"):
        with pytest.raises(harness.RefusedTarget):
            harness.resolve_target("local", runtime=bad, env={})


@pytest.mark.parametrize("env, confirm, reason", [
    ({"DEEPLINGO_LEDGER_PG_DSN": DSN, "DEEPLINGO_IT_PROJECT_REF": REF}, False, "--confirm-dev"),
    ({"DEEPLINGO_IT_PROJECT_REF": REF}, True, "DEEPLINGO_LEDGER_PG_DSN"),
    ({"DEEPLINGO_LEDGER_PG_DSN": DSN, "DEEPLINGO_IT_PROJECT_REF": "zzzzzzzzzzzzzzzzzzzz"}, True, "does not name"),
    ({"DEEPLINGO_LEDGER_PG_DSN": DSN.replace(":5432", ":6543"), "DEEPLINGO_IT_PROJECT_REF": REF}, True, "6543"),
])
def test_dev_target_is_refused_without_every_guard(env, confirm, reason):
    with pytest.raises(harness.RefusedTarget, match=reason):
        harness.resolve_target("dev", env=env, confirm_dev=confirm)


def test_dev_target_has_no_superuser_bootstrap():
    target = harness.resolve_target("dev", env={"DEEPLINGO_LEDGER_PG_DSN": DSN, "DEEPLINGO_IT_PROJECT_REF": REF},
                                    confirm_dev=True)
    assert target.admin_dsn is None


def test_manifest_is_written_before_rows_and_reloads(tmp_path):
    run_id = harness.new_run_id(datetime(2026, 10, 21, 12, 0, tzinfo=UTC))
    manifest = harness.Manifest.create(tmp_path, run_id, "local")
    key = manifest.scope_key("ensure_twins", "commit")
    call = manifest.call_id("ensure_twins", "commit")
    on_disk = json.loads(manifest.path.read_text(encoding="utf-8"))
    assert on_disk["marker"] == f"it-m23a-{run_id}"
    assert on_disk["scope_keys"] == [{"key": key, "case": "ensure_twins", "mode": "commit"}]
    assert on_disk["call_ids"] == [{"id": call, "case": "ensure_twins", "mode": "commit"}]
    assert harness.Manifest.load(manifest.path).ids() == [call]


def test_scope_keys_are_unique_per_run(tmp_path):
    a = harness.Manifest.create(tmp_path, harness.new_run_id(), "local")
    b = harness.Manifest.create(tmp_path, harness.new_run_id(), "local")
    keys = [a.scope_key("x", "commit"), a.scope_key("x", "commit"), b.scope_key("x", "commit")]
    assert len(set(keys)) == 3


def test_a_foreign_manifest_is_refused(tmp_path):
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"run_id": "r", "marker": "prod-data", "scope_keys": [], "call_ids": []}))
    with pytest.raises(ValueError):
        harness.Manifest.load(path)


def test_cleanup_deletes_only_rows_of_this_run(tmp_path):
    manifest = harness.Manifest.create(tmp_path, harness.new_run_id(), "dev")
    manifest.scope_key("scope_serializes", "commit")
    manifest.call_id("scope_serializes", "commit")
    statements = harness.cleanup_statements(manifest)
    assert [sql.split()[2] for sql, _ in statements] == ["v3.ai_cost_calls", "v3.ai_budget_scopes"]  # FK order
    calls_sql, params = statements[0]
    assert "provider = %(marker)s and" in calls_sql  # every call delete is bound to the run marker
    assert params["marker"] == manifest.marker and params["ids"] == manifest.ids()
    scopes_sql, params = statements[1]
    assert "scope_key = any(%(keys)s::uuid[])" in scopes_sql and params["keys"] == manifest.keys()
    for sql, _ in statements:
        assert " where " in sql and "truncate" not in sql


def test_per_case_residue_looks_only_at_that_case(tmp_path):
    manifest = harness.Manifest.create(tmp_path, harness.new_run_id(), "local")
    mine = manifest.call_id("replay_after_expiry", "rollback")
    manifest.call_id("scope_serializes", "commit")
    for _, _, params in harness.residue_statements(manifest, "replay_after_expiry"):
        assert params["ids"] == [mine] and params["keys"] == []


def test_every_wait_has_a_timeout():
    assert 0 < harness.LOCK_TIMEOUT_MS < harness.STATEMENT_TIMEOUT_MS
    assert 0 < harness.BLOCK_WAIT_S < harness.JOIN_S and 0 < harness.BARRIER_S < harness.JOIN_S
    assert harness.EXPIRY_SLEEP_S > harness.EXPIRY_TTL_S


def test_the_local_bootstrap_is_permissive_so_the_migration_revokes_are_tested():
    assert "grant all on tables to anon, authenticated;" in harness.LOCAL_BOOTSTRAP_DB
    assert "grant execute on functions to anon, authenticated;" in harness.LOCAL_BOOTSTRAP_DB
    # service_role gets nothing by default: a grant the migration forgets must fail (61bdc9e helper).
    assert "revoke execute on functions from public" in harness.LOCAL_BOOTSTRAP_DB
    assert "service_role" not in "".join(line for line in harness.LOCAL_BOOTSTRAP_DB.splitlines()
                                         if line.startswith("alter default privileges"))
    assert "service_role nologin noinherit bypassrls" in harness.LOCAL_BOOTSTRAP_ROLES  # as on Supabase
    assert "authenticator login noinherit" in harness.LOCAL_BOOTSTRAP_ROLES


def test_the_runtime_script_stays_socket_only_and_removes_only_its_directory():
    script = (harness.BACKEND / "scripts" / "platform" / "ledger_pg_runtime_m2_3a.sh").read_text(encoding="utf-8")
    assert "-h ''" in script and "apt-get install" not in script and "sudo" not in script
    assert r"^/tmp/deeplingo-m23a-pg\.[A-Za-z0-9]{6}$" in script
    assert str(harness.LOCAL_PORT) in script


def test_contention_uses_sql_backend_pid_and_refuses_foreign_cancel(tmp_path):
    """Simulate a pooler (like Supavisor) where the driver-reported backend PID differs from PostgreSQL's
    actual pg_backend_pid(). Contention tracking must query pg_blocking_pids with the SQL PID, and cancel must
    refuse any PID not actively held by the harness."""
    run_id = harness.new_run_id(datetime(2026, 10, 21, 12, 0, tzinfo=UTC))
    manifest = harness.Manifest.create(tmp_path, run_id, "local")
    target = harness.resolve_target("local", runtime="/tmp/deeplingo-m23a-pg.Ab12Cd", env={})

    executed_queries: list[tuple[str, tuple]] = []

    class FakeCursor:
        def __init__(self, responses: list[Any]):
            self._responses = list(responses)
            self._last_row: Any = None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query: str, params: tuple = ()):
            executed_queries.append((query, params))
            if "select pg_backend_pid()" in query:
                self._last_row = (501,)
            elif "select current_user, current_setting('is_superuser'), pg_backend_pid()" in query:
                # Alternate between holder (502) and waiter (503)
                pid = 502 if 502 not in [p[1] for p in run.pid_evidence if p["role"] == "service_role"] else 503
                self._last_row = ("service_role", "off", pid)
            elif "pg_blocking_pids" in query:
                # Return True when checking holder 502 blocking waiter 503
                self._last_row = (params[0] == 502 and params[1] == 503,)
            elif "pg_cancel_backend" in query:
                self._last_row = (True,)

        def fetchone(self):
            return self._last_row

    class FakeConn:
        def __init__(self, driver_pid: int):
            self._driver_pid = driver_pid
            self.closed = False

        def get_backend_pid(self):
            return self._driver_pid

        def cursor(self):
            return FakeCursor([])

        def close(self):
            self.closed = True

        def commit(self):
            pass

        def rollback(self):
            pass

    # Instantiate Run without connecting to real DB by stubbing plain()
    run = harness.Run.__new__(harness.Run)
    run.target, run.manifest = target, manifest
    run.sql_pids = {}
    run.driver_pids = {}
    run.active_test_pids = set()
    run.pid_evidence = []

    obs_conn = FakeConn(driver_pid=101)  # Driver sees proxy PID 101, SQL returns 501
    run.observer = obs_conn
    with obs_conn.cursor() as cur:
        cur.execute("select pg_backend_pid()")
        sql_pid = int(cur.fetchone()[0])
    run.sql_pids[obs_conn] = sql_pid
    run.driver_pids[obs_conn] = 101
    run.pid_evidence.append({"role": "observer", "driver_pid": 101, "sql_pid": sql_pid, "differs": 101 != sql_pid})

    assert run.pid_evidence[0] == {"role": "observer", "driver_pid": 101, "sql_pid": 501, "differs": True}

    # Connect holder (driver 102, SQL 502)
    holder = FakeConn(driver_pid=102)
    with holder.cursor() as cur:
        cur.execute("select current_user, current_setting('is_superuser'), pg_backend_pid()")
        user, superuser, h_pid = cur.fetchone()
    run.sql_pids[holder] = h_pid
    run.driver_pids[holder] = 102
    run.active_test_pids.add(h_pid)
    run.pid_evidence.append({"role": "service_role", "driver_pid": 102, "sql_pid": h_pid, "differs": True})

    # Test cancel:
    # 1. Foreign PID or driver proxy PID (102, 999) must be refused
    with pytest.raises(harness.CaseFailed, match="refusing to cancel unknown or non-test pid"):
        run.cancel(102)  # Driver proxy PID is not a test backend PID
    with pytest.raises(harness.CaseFailed, match="refusing to cancel unknown or non-test pid"):
        run.cancel(999)

    # 2. Known SQL PID held by harness (502) must succeed
    run.cancel(502)
    assert any("pg_cancel_backend" in q and p == (502,) for q, p in executed_queries)

    # Test blocked_by with SQL PIDs (503 waiter, 502 holder)
    blocked, _ = run.blocked_by(waiter=503, holder=502)
    assert blocked is True
    # Verify pg_blocking_pids was invoked with SQL PIDs (502, 503), not driver proxy PIDs (102, 103)
    assert any("pg_blocking_pids" in q and p == (502, 503) for q, p in executed_queries)

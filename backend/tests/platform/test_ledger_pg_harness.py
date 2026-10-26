"""Offline checks of the M2.3a PostgreSQL harness: coverage of the database-only cases, target guards, the
write-ahead manifest and cleanup scoping. Nothing here connects to a database (psycopg2 is never imported)."""
import json
import re
import time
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


class FakeCursor:
    def __init__(self, conn: "FakeConnection"):
        self.conn = conn
        self.pooler = conn.pooler
        self._last_row: Any = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, query: str, params: tuple = ()):
        self.pooler.executed_queries.append((query, params))
        if "select pg_backend_pid()" in query:
            self._last_row = (self.conn.sql_pid,)
        elif "select current_user, current_setting('is_superuser'), pg_backend_pid()" in query:
            role = self.conn.current_role or "service_role"
            self._last_row = (role, "off", self.conn.sql_pid)
        elif "pg_blocking_pids" in query:
            # Query in harness: "select %s = any(pg_blocking_pids(%s))" -> params: (holder_pid, waiter_pid)
            h_arg, w_arg = params[0], params[1]
            self._last_row = ((h_arg, w_arg) in self.pooler.blocking_relations,)
        elif "pg_cancel_backend" in query:
            self.pooler.cancelled_pids.append(params[0])
            self._last_row = (True,)
        elif query.startswith("set role "):
            self.conn.current_role = query.split("set role ")[1].strip()
        else:
            self._last_row = (1,)

    def fetchone(self):
        return self._last_row


class FakeConnection:
    def __init__(self, pooler: "FakePooler", driver_pid: int, sql_pid: int, app_name: str | None):
        self.pooler = pooler
        self.driver_pid = driver_pid
        self.sql_pid = sql_pid
        self.app_name = app_name
        self.current_role: str | None = None
        self.autocommit = True
        self.closed = False
        self.committed = False
        self.rolled_back = False

    def get_backend_pid(self):
        return self.driver_pid

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class FakePooler:
    def __init__(self):
        self.conn_count = 0
        self.connections: list[FakeConnection] = []
        self.executed_queries: list[tuple[str, tuple]] = []
        self.blocking_relations: set[tuple[int, int]] = set()  # (holder_sql_pid, waiter_sql_pid)
        self.cancelled_pids: list[int] = []

    def connect(self, dsn: str, application_name: str | None = None):
        self.conn_count += 1
        driver_pid = 1000 + self.conn_count  # Virtual proxy PID from pooler (1001, 1002...)
        sql_pid = 5000 + self.conn_count     # Real PostgreSQL server backend PID (5001, 5002...)
        conn = FakeConnection(self, driver_pid, sql_pid, application_name)
        self.connections.append(conn)
        return conn


def test_harness_connect_and_contend_use_sql_pids_through_pooler(tmp_path, monkeypatch):
    """Prove that connect() records both driver proxy PIDs and real SQL PIDs, contend() passes SQL
    backend PIDs (not driver proxy PIDs) to blocked_by(), records divergence in box evidence, and
    cancels stuck contenders using the SQL backend PID."""
    run_id = harness.new_run_id(datetime(2026, 10, 21, 12, 0, tzinfo=UTC))
    manifest = harness.Manifest.create(tmp_path, run_id, "local")
    target = harness.resolve_target("local", runtime="/tmp/deeplingo-m23a-pg.Ab12Cd", env={})

    pooler = FakePooler()
    monkeypatch.setattr(harness, "psycopg2", pooler)
    monkeypatch.setattr(harness, "BLOCK_WAIT_S", 0.05)
    monkeypatch.setattr(harness, "JOIN_S", 0.05)

    run = harness.Run(target, manifest)
    # Observer connection (conn 1): driver 1001, SQL 5001
    assert run.observer.driver_pid == 1001
    assert run.sql_pids[run.observer] == 5001
    assert run.driver_pids[run.observer] == 1001
    assert run.pid_evidence[0] == {"role": "observer", "driver_pid": 1001, "sql_pid": 5001, "differs": True}

    holder = run.connect("service_role")
    # Holder connection (conn 2): driver 1002, SQL 5002
    assert holder.driver_pid == 1002
    assert run.sql_pids[holder] == 5002
    assert run.driver_pids[holder] == 1002
    assert 5002 in run.active_test_pids
    assert 1002 not in run.active_test_pids

    # Contender created inside contend() will be conn 3: driver 1003, SQL 5003.
    # In PostgreSQL catalogs, only real SQL PIDs block each other: (5002 blocks 5003).
    pooler.blocking_relations.add((5002, 5003))

    def successful_contender(cur):
        while not holder.committed:
            time.sleep(0.005)
        return {"contended": True}

    box = run.contend(holder, successful_contender, finish="commit")
    assert box["result"] == {"contended": True}
    assert box["holder_pid"] == {"sql": 5002, "driver": 1002, "differs": True}
    assert box["waiter_pid"] == {"sql": 5003, "driver": 1003, "differs": True}

    # Verify pg_blocking_pids was queried with SQL PIDs (5002, 5003), NOT proxy PIDs (1002, 1003)
    assert any("pg_blocking_pids" in q and p == (5002, 5003) for q, p in pooler.executed_queries)
    assert not any("pg_blocking_pids" in q and (1002 in p or 1003 in p) for q, p in pooler.executed_queries)

    # Negative proof 1: passing driver proxy PIDs (1002, 1003) directly to blocked_by() fails to establish contention
    blocked, _ = run.blocked_by(waiter=1003, holder=1002)
    assert blocked is False

    # Negative proof 2: if contention in contend() were evaluated against driver proxy PIDs (1004, 1005),
    # contend() fails with CaseFailed because contend() sends real SQL PIDs (5004, 5005)
    holder2 = run.connect("service_role")  # conn 4: driver 1004, SQL 5004
    pooler.blocking_relations = {(1004, 1005)}  # Only proxy PIDs in mock
    with pytest.raises(harness.CaseFailed, match="contention not established"):
        run.contend(holder2, lambda cur: {"done": True})

    # Test stuck contender in contend():
    # When holder2 finishes, contender 6 hangs past JOIN_S. contend() must cancel it using its SQL PID (5006).
    pooler.blocking_relations = {(5004, 5006)}

    def hanging_contender(cur):
        time.sleep(1.0)

    with pytest.raises(harness.CaseFailed, match="the contender did not finish within"):
        run.contend(holder2, hanging_contender)

    # Verify cancellation was issued for SQL PID 5006, NOT driver proxy PID 1006
    assert 5006 in pooler.cancelled_pids
    assert 1006 not in pooler.cancelled_pids


def test_harness_race_uses_sql_pids_for_cleanup_and_cancel(tmp_path, monkeypatch):
    """Prove that race() establishes connections via connect(), tracks their SQL backend PIDs,
    and cancels any stuck race thread using its SQL backend PID (not driver proxy PID)."""
    run_id = harness.new_run_id(datetime(2026, 10, 21, 12, 0, tzinfo=UTC))
    manifest = harness.Manifest.create(tmp_path, run_id, "local")
    target = harness.resolve_target("local", runtime="/tmp/deeplingo-m23a-pg.Ab12Cd", env={})

    pooler = FakePooler()
    monkeypatch.setattr(harness, "psycopg2", pooler)
    monkeypatch.setattr(harness, "JOIN_S", 0.05)
    monkeypatch.setattr(harness, "BARRIER_S", 0.5)

    run = harness.Run(target, manifest)

    def fast_body(cur):
        return {"fast": True}

    def stuck_body(cur):
        time.sleep(1.0)
        return {"stuck": True}

    # conns: observer (1001, 5001), fast body (1002, 5002), stuck body (1003, 5003)
    with pytest.raises(harness.CaseFailed, match=r"race threads \[1\] did not finish"):
        run.race([fast_body, stuck_body])

    # The stuck thread was index 1 (conn 3: SQL PID 5003, driver proxy PID 1003)
    assert 5003 in pooler.cancelled_pids
    assert 1003 not in pooler.cancelled_pids


def test_harness_cancel_refuses_foreign_or_driver_proxy_pids(tmp_path, monkeypatch):
    """Prove that cancel() strictly verifies the PID is an active test connection SQL PID,
    and refuses driver proxy PIDs or foreign backend PIDs."""
    run_id = harness.new_run_id(datetime(2026, 10, 21, 12, 0, tzinfo=UTC))
    manifest = harness.Manifest.create(tmp_path, run_id, "local")
    target = harness.resolve_target("local", runtime="/tmp/deeplingo-m23a-pg.Ab12Cd", env={})

    pooler = FakePooler()
    monkeypatch.setattr(harness, "psycopg2", pooler)

    run = harness.Run(target, manifest)
    conn = run.connect("service_role")
    sql_pid = run.sql_pids[conn]
    driver_pid = run.driver_pids[conn]

    assert sql_pid != driver_pid

    # Foreign PID (not in active_test_pids)
    with pytest.raises(harness.CaseFailed, match="refusing to cancel unknown or non-test pid 9999"):
        run.cancel(9999)

    # Driver proxy PID (not in active_test_pids)
    with pytest.raises(harness.CaseFailed, match=f"refusing to cancel unknown or non-test pid {driver_pid}"):
        run.cancel(driver_pid)

    # Known active SQL PID
    run.cancel(sql_pid)
    assert sql_pid in pooler.cancelled_pids

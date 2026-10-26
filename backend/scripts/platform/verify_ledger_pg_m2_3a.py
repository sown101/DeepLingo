"""M2.3a: run the 13 database-only cases of the AI cost ledger against a real PostgreSQL.

The cases are `DB_ONLY_CASES` in tests/platform/test_ai_cost_ledger.py; the in-memory reference model there cannot
prove them. No AI is called, nothing in the application is wired. Runbook: docs/runbooks/ai-cost-ledger-pg-verification.md.

Who runs what:
- Every business case runs on connections that `set role service_role` and then assert `current_user = 'service_role'`
  and `is_superuser = off`. The grant case (no-write) really runs as `anon` and as `authenticated`. Superuser
  (`postgres`) is used ONLY on the local target, for bootstrap and applying the migration; it never proves an
  application right.
- Rollback cases run on one connection inside a transaction that is always rolled back; afterwards a fresh connection
  checks none of their rows exist.
- Commit cases need other connections to see their fixture, so the fixture is COMMITTED. Contention is made
  deterministic: session A holds the lock in an open transaction, session B is started, and the run waits until
  `pg_blocking_pids(B)` contains A before A commits (or rolls back). Free races start every thread on a barrier.
  Every wait has a timeout (lock, statement, barrier, block detection, thread join); a contender that never blocks,
  or never finishes, fails the case.

Test data: every call row carries provider `it-m23a-<run id>`; scope keys are uuid5 values derived from the run id.
Ids are written to the manifest `it-m23a-<run id>.json` BEFORE the row is created (write-ahead), so a crashed run can
be cleaned with `--cleanup`. Cleanup deletes only rows matching the manifest AND the run's marker, then verifies none
remain. Targets:

  local  a disposable cluster from ledger_pg_runtime_m2_3a.sh (UNIX socket under /tmp/deeplingo-m23a-pg.*):
         creates Supabase-like roles, applies the migration file, runs the cases. Default privileges in v3 are made
         deliberately PERMISSIVE for anon and authenticated (the migration's revokes must deny them) and EMPTY for
         service_role (the migration's explicit grants must be enough).
  dev    an already-migrated development database (DEEPLINGO_LEDGER_PG_DSN, direct or session-pooler connection).
         Never applies the migration. Refuses unless --confirm-dev, the DSN names DEEPLINGO_IT_PROJECT_REF, and the
         ledger tables hold no rows at start (the expiry sweep is global).

Run inside WSL, from backend/:
  python3 -I scripts/platform/verify_ledger_pg_m2_3a.py --target local --runtime /tmp/deeplingo-m23a-pg.XXXXXX
  python3 -I scripts/platform/verify_ledger_pg_m2_3a.py --target local --runtime ... --cleanup it-m23a-<run id>.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION = BACKEND / "supabase" / "migrations" / "20261021130000_ai_cost_ledger_m2_3a.sql"
MIGRATION_B = BACKEND / "supabase" / "migrations" / "20261021140000_ai_cost_ledger_m2_3b.sql"
LOCAL_SOCKET_DIR = re.compile(r"^/tmp/deeplingo-m23a-pg\.[A-Za-z0-9]{6}$")
LOCAL_PORT = 55433
LOCAL_DB = "deeplingo_m23a_it"
NAMESPACE = uuid.UUID("6f1c2a9e-4d3b-4f0a-9a57-2e8d5c1b7a30")
APP_ROLES = ("service_role", "anon", "authenticated")
TABLES = ("v3.ai_budget_scopes", "v3.ai_cost_calls")
VIEWS = ("v3.ai_cost_call_charges",)  # M2.3b reporting read rule: service_role only
KIND = "video_preparation"

# Exact signatures and the SQL type of every argument (explicit casts pin the function and keep NaN numeric).
FUNCTIONS: dict[str, tuple[str, ...]] = {
    "ensure_ai_budget_scope": ("text", "uuid", "numeric"),
    "reserve_ai_budget": ("uuid", "uuid", "text", "text", "text", "text", "numeric", "integer", "uuid"),
    "settle_ai_budget": ("uuid", "numeric", "integer", "bigint", "bigint", "bigint"),
    "release_ai_budget": ("uuid",),
    "expire_ai_budget": ("integer",),
}

LOCK_TIMEOUT_MS = 10_000
STATEMENT_TIMEOUT_MS = 15_000
BLOCK_WAIT_S = 5.0
BARRIER_S = 10.0
JOIN_S = 20.0
EXPIRY_TTL_S = 1
EXPIRY_SLEEP_S = 1.3

LOCAL_BOOTSTRAP_ROLES = """
create role anon nologin noinherit;
create role authenticated nologin noinherit;
create role service_role nologin noinherit bypassrls;
create role authenticator login noinherit;
grant anon, authenticated, service_role to authenticator;
"""
LOCAL_BOOTSTRAP_DB = """
create schema extensions;
create extension pgcrypto with schema extensions;
grant usage on schema extensions to anon, authenticated, service_role;
create schema v3;
grant usage on schema v3 to anon, authenticated, service_role;
-- Deliberately permissive for anon and authenticated: the migration's own revokes must be what denies them.
-- Deliberately NOTHING by default for service_role: it holds only what the migration grants explicitly, so a
-- function or table the migration forgets to grant fails here (a default would hide it, as the 61bdc9e helper showed).
alter default privileges for role postgres in schema v3 grant all on tables to anon, authenticated;
alter default privileges for role postgres in schema v3 grant execute on functions to anon, authenticated;
alter default privileges for role postgres in schema v3 revoke execute on functions from public;
"""


class CaseFailed(Exception):
    pass


class RefusedTarget(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise CaseFailed(message)


def same(a: Any, b: Any) -> bool:
    return a is not None and b is not None and math.isclose(float(a), float(b), abs_tol=1e-9)


# --- target, manifest and cleanup (pure; covered offline by tests/platform/test_ledger_pg_harness.py) ------------

@dataclass(frozen=True)
class Target:
    name: str
    app_dsn: str          # the login every role connection uses before `set role`
    admin_dsn: str | None  # local bootstrap only


def resolve_target(name: str, *, runtime: str | None = None, env: dict[str, str] | None = None,
                   confirm_dev: bool = False) -> Target:
    env = os.environ if env is None else env
    if name == "local":
        if not runtime or not LOCAL_SOCKET_DIR.match(runtime):
            raise RefusedTarget("local needs --runtime /tmp/deeplingo-m23a-pg.XXXXXX from ledger_pg_runtime_m2_3a.sh")
        host = f"{runtime}/socket"
        return Target("local", f"host={host} port={LOCAL_PORT} dbname={LOCAL_DB} user=authenticator client_encoding=UTF8",
                      f"host={host} port={LOCAL_PORT} dbname=postgres user=postgres client_encoding=UTF8")
    if name == "dev":
        dsn, ref = env.get("DEEPLINGO_LEDGER_PG_DSN", ""), env.get("DEEPLINGO_IT_PROJECT_REF", "")
        if not confirm_dev:
            raise RefusedTarget("dev needs --confirm-dev (owner approval for this run)")
        if not dsn or not re.fullmatch(r"[a-z0-9]{20}", ref):
            raise RefusedTarget("dev needs DEEPLINGO_LEDGER_PG_DSN and a 20-character DEEPLINGO_IT_PROJECT_REF")
        if ref not in dsn:
            raise RefusedTarget("the DSN does not name DEEPLINGO_IT_PROJECT_REF")
        if re.search(r"(:|port=)6543\b", dsn):
            raise RefusedTarget("the transaction pooler (6543) cannot hold a session role; use direct or session mode")
        return Target("dev", dsn, None)
    raise RefusedTarget(f"unknown target {name!r}")


def new_run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"


class Manifest:
    """Write-ahead record of every scope key and call id the run may create."""

    def __init__(self, path: Path, data: dict):
        self.path, self.data = path, data

    @classmethod
    def create(cls, out_dir: Path, run_id: str, target: str) -> "Manifest":
        data = {"run_id": run_id, "target": target, "marker": f"it-m23a-{run_id}",
                "created_at": datetime.now(UTC).isoformat(), "scope_keys": [], "call_ids": []}
        manifest = cls(out_dir / f"it-m23a-{run_id}.json", data)
        manifest.save()
        return manifest

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not re.fullmatch(r"it-m23a-\d{8}T\d{6}Z-[0-9a-f]{6}", data.get("marker", "")) \
                or data["marker"] != f"it-m23a-{data.get('run_id')}":
            raise ValueError("not an M2.3a ledger harness manifest")
        return cls(path, data)

    @property
    def marker(self) -> str:
        return self.data["marker"]

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def scope_key(self, case: str, mode: str) -> str:
        key = str(uuid.uuid5(NAMESPACE, f"{self.marker}:{case}:{len(self.data['scope_keys'])}"))
        self.data["scope_keys"].append({"key": key, "case": case, "mode": mode})
        self.save()
        return key

    def call_id(self, case: str, mode: str) -> str:
        call = str(uuid.uuid4())
        self.data["call_ids"].append({"id": call, "case": case, "mode": mode})
        self.save()
        return call

    def keys(self) -> list[str]:
        return [entry["key"] for entry in self.data["scope_keys"]]

    def ids(self) -> list[str]:
        return [entry["id"] for entry in self.data["call_ids"]]


def cleanup_statements(manifest: Manifest) -> list[tuple[str, dict]]:
    """Every delete is bound to this run's marker and manifest; shared or foreign rows are never matched."""
    params = {"marker": manifest.marker, "ids": manifest.ids(), "keys": manifest.keys()}
    return [
        ("delete from v3.ai_cost_calls where provider = %(marker)s and (id = any(%(ids)s::uuid[]) or scope_id in "
         "(select id from v3.ai_budget_scopes where scope_key = any(%(keys)s::uuid[])))", params),
        ("delete from v3.ai_budget_scopes where scope_key = any(%(keys)s::uuid[])", params),
    ]


def residue_statements(manifest: Manifest, case: str | None = None) -> list[tuple[str, str, dict]]:
    ids = [e["id"] for e in manifest.data["call_ids"] if case is None or e["case"] == case]
    keys = [e["key"] for e in manifest.data["scope_keys"] if case is None or e["case"] == case]
    params = {"marker": manifest.marker, "ids": ids, "keys": keys}
    if case is not None:  # one case: its own ids only (other cases' committed rows may still exist)
        return [("calls", "select count(*) from v3.ai_cost_calls where id = any(%(ids)s::uuid[])", params),
                ("scopes", "select count(*) from v3.ai_budget_scopes where scope_key = any(%(keys)s::uuid[])", params)]
    return [
        ("calls", "select count(*) from v3.ai_cost_calls where provider = %(marker)s or id = any(%(ids)s::uuid[])",
         params),
        ("scopes", "select count(*) from v3.ai_budget_scopes where scope_key = any(%(keys)s::uuid[])", params),
    ]


# --- database plumbing --------------------------------------------------------------------------------------------

psycopg2: Any = None


def load_driver(extra_path: str | None) -> None:
    global psycopg2
    if extra_path:
        sys.path.insert(0, extra_path)
    import psycopg2 as driver  # noqa: PLC0415 - only on the run host, never in the offline test suite
    import psycopg2.extras  # noqa: F401,PLC0415
    psycopg2 = driver


class Run:
    def __init__(self, target: Target, manifest: Manifest):
        self.target, self.manifest = target, manifest
        self.sql_pids: dict[Any, int] = {}
        self.driver_pids: dict[Any, int] = {}
        self.active_test_pids: set[int] = set()
        self.pid_evidence: list[dict[str, Any]] = []
        self.observer = self.plain()

    def plain(self):
        conn = psycopg2.connect(self.target.app_dsn, application_name="it-m23a-observer")
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("select pg_backend_pid()")
            sql_pid = int(cur.fetchone()[0])
        driver_pid = conn.get_backend_pid()
        self.sql_pids[conn] = sql_pid
        self.driver_pids[conn] = driver_pid
        self.pid_evidence.append({
            "role": "observer",
            "driver_pid": driver_pid,
            "sql_pid": sql_pid,
            "differs": driver_pid != sql_pid,
        })
        return conn

    def connect(self, role: str):
        if role not in APP_ROLES:
            raise ValueError(role)
        conn = psycopg2.connect(self.target.app_dsn, application_name=f"it-m23a-{role}")
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(f"set role {role}")
            cur.execute(f"set lock_timeout = {LOCK_TIMEOUT_MS}")
            cur.execute(f"set statement_timeout = {STATEMENT_TIMEOUT_MS}")
            cur.execute("select current_user, current_setting('is_superuser'), pg_backend_pid()")
            user, superuser, sql_pid = cur.fetchone()
            sql_pid = int(sql_pid)
        if user != role or superuser != "off":
            conn.close()
            raise CaseFailed(f"connection runs as {user} (superuser={superuser}), not {role}")
        driver_pid = conn.get_backend_pid()
        self.sql_pids[conn] = sql_pid
        self.driver_pids[conn] = driver_pid
        self.active_test_pids.add(sql_pid)
        self.pid_evidence.append({
            "role": role,
            "driver_pid": driver_pid,
            "sql_pid": sql_pid,
            "differs": driver_pid != sql_pid,
        })
        return conn

    # The marker is the provider of every call row this run creates.
    def ensure(self, cur, key: str, cap: Any) -> dict:
        return rpc(cur, "ensure_ai_budget_scope", KIND, key, cap)

    def reserve(self, cur, call: str, scope: str | None, amount: Any, ttl: int = 600, work_key: str | None = None) -> dict:
        return rpc(cur, "reserve_ai_budget", call, scope, KIND, self.manifest.marker, "it-model", "it-p1", amount, ttl,
                   work_key)

    def settle(self, cur, call: str, actual: Any) -> dict:
        return rpc(cur, "settle_ai_budget", call, actual, 200, 10, 5, 15)

    def scope_row(self, cur, scope: str) -> dict:
        cur.execute("select to_jsonb(s) from v3.ai_budget_scopes s where id = %s", (scope,))
        row = cur.fetchone()
        return row[0] if row else {}

    def call_row(self, cur, call: str) -> dict:
        cur.execute("select to_jsonb(c) from v3.ai_cost_calls c where id = %s", (call,))
        row = cur.fetchone()
        return row[0] if row else {}

    def count_calls(self, cur, call: str) -> int:
        cur.execute("select count(*) from v3.ai_cost_calls where id = %s", (call,))
        return cur.fetchone()[0]

    def spend(self, cur, scope: str) -> float:
        cur.execute("select coalesce(sum(charged_usd), 0) + coalesce(sum(reserved_usd) filter (where state = "
                    "'reserved'), 0) from v3.ai_cost_calls where scope_id = %s", (scope,))
        return float(cur.fetchone()[0])

    def blocked_by(self, waiter: int, holder: int) -> tuple[bool, float]:
        start = time.monotonic()
        with self.observer.cursor() as cur:
            while time.monotonic() - start < BLOCK_WAIT_S:
                cur.execute("select %s = any(pg_blocking_pids(%s))", (holder, waiter))
                if cur.fetchone()[0]:
                    return True, round(time.monotonic() - start, 3)
                time.sleep(0.02)
        return False, BLOCK_WAIT_S

    def cancel(self, pid: int) -> None:
        check(pid in self.active_test_pids, f"refusing to cancel unknown or non-test pid {pid}")
        with self.observer.cursor() as cur:
            cur.execute("select pg_cancel_backend(%s)", (pid,))

    def contend(self, holder, contender: Callable[[Any], Any], finish: str = "commit") -> dict:
        """`holder` has an open transaction holding the lock. Start the contender, PROVE it waits on the holder,
        then finish the holder; return the contender's result or SQLSTATE."""
        waiter = self.connect("service_role")
        waiter_pid = self.sql_pids[waiter]
        holder_pid = self.sql_pids[holder]
        box: dict = {
            "holder_pid": {"sql": holder_pid, "driver": self.driver_pids.get(holder), "differs": holder_pid != self.driver_pids.get(holder)},
            "waiter_pid": {"sql": waiter_pid, "driver": self.driver_pids.get(waiter), "differs": waiter_pid != self.driver_pids.get(waiter)},
        }

        def body():
            try:
                with waiter.cursor() as cur:
                    box["result"] = contender(cur)
            except Exception as exc:  # noqa: BLE001 - reported as the case outcome
                box["error"], box["code"] = exc, getattr(exc, "pgcode", None)

        thread = threading.Thread(target=body, daemon=True)
        thread.start()
        blocked, waited = self.blocked_by(waiter_pid, holder_pid)
        if not blocked:
            holder.rollback()
            thread.join(JOIN_S)
            self.active_test_pids.discard(waiter_pid)
            waiter.close()
            raise CaseFailed(f"contention not established: the contender never waited on the holder ({box})")
        getattr(holder, finish)()
        thread.join(JOIN_S)
        if thread.is_alive():
            self.cancel(waiter_pid)
            thread.join(5)
            self.active_test_pids.discard(waiter_pid)
            waiter.close()
            raise CaseFailed(f"the contender did not finish within {JOIN_S}s after the holder's {finish}")
        self.active_test_pids.discard(waiter_pid)
        waiter.close()
        box["waited_s"] = waited
        return box

    def race(self, bodies: list[Callable[[Any], Any]]) -> list[dict]:
        conns = [self.connect("service_role") for _ in bodies]
        sql_pids = [self.sql_pids[c] for c in conns]
        barrier = threading.Barrier(len(bodies), timeout=BARRIER_S)
        out: list[dict] = [{} for _ in bodies]

        def run(i):
            try:
                barrier.wait()
                with conns[i].cursor() as cur:
                    out[i]["result"] = bodies[i](cur)
            except Exception as exc:  # noqa: BLE001
                out[i]["error"], out[i]["code"] = repr(exc), getattr(exc, "pgcode", None)

        threads = [threading.Thread(target=run, args=(i,), daemon=True) for i in range(len(bodies))]
        for t in threads:
            t.start()
        deadline = time.monotonic() + JOIN_S
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))
        stuck = [i for i, t in enumerate(threads) if t.is_alive()]
        for i in stuck:
            self.cancel(sql_pids[i])
        for c in conns:
            self.active_test_pids.discard(self.sql_pids.get(c))
            c.close()
        check(not stuck, f"race threads {stuck} did not finish within {JOIN_S}s")
        check(not any(o.get("code") == "40P01" for o in out), "a deadlock (40P01) was raised")
        return out


def rpc(cur, name: str, *args: Any) -> Any:
    types = FUNCTIONS[name]
    if len(args) != len(types):
        raise ValueError(name)
    cur.execute(f"select v3.{name}({', '.join(f'%s::{t}' for t in types)})", args)
    return cur.fetchone()[0]


def expect_error(conn, code: str, body: Callable[[Any], Any]) -> str:
    in_txn = not conn.autocommit
    with conn.cursor() as cur:
        if in_txn:
            cur.execute("savepoint it_expect")
        try:
            body(cur)
        except psycopg2.Error as exc:
            if in_txn:
                cur.execute("rollback to savepoint it_expect")
            check(exc.pgcode == code, f"expected SQLSTATE {code}, got {exc.pgcode}: {exc.pgerror}")
            return exc.pgcode
        if in_txn:
            cur.execute("release savepoint it_expect")
    raise CaseFailed(f"expected SQLSTATE {code}, the call succeeded")


# --- the 13 cases -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Case:
    id: str
    mode: str  # "no-write" | "rollback" | "commit"
    covers: str  # the DB_ONLY_CASES entry, verbatim
    body: Callable[[Run, str], dict]


def in_rollback(run: Run, role: str = "service_role"):
    conn = run.connect(role)
    conn.autocommit = False
    return conn


def case_overdue_paths(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        a, b, c = (run.manifest.call_id(cid, "rollback") for _ in range(3))
        for call in (a, b, c):
            check(run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)["state"] == "reserved", "reserve failed")
        cur.execute("select pg_sleep(%s)", (EXPIRY_SLEEP_S,))
        settled = run.settle(cur, a, 0.05)
        released = rpc(cur, "release_ai_budget", b)
        swept = rpc(cur, "expire_ai_budget", 1000)
        rows = {k: run.call_row(cur, v) for k, v in (("settle", a), ("release", b), ("sweep", c))}
        for path, row in rows.items():
            check(row["state"] == "expired" and same(row["charged_usd"], row["reserved_usd"]),
                  f"{path} of an overdue reservation did not expire it in full: {row}")
        check(same(settled["late_actual_usd"], 0.05), "the late settle lost its cost")
        check(released["state"] == "expired" and swept >= 1, "release/sweep result")
        return {"swept": swept, "states": {k: v["state"] for k, v in rows.items()}}
    finally:
        conn.rollback()
        conn.close()


def case_replay_after_expiry(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        call = run.manifest.call_id(cid, "rollback")
        run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)
        cur.execute("select pg_sleep(%s)", (EXPIRY_SLEEP_S,))
        replay = run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)
        check(replay["state"] == "expired", f"a replay past expiry was answered {replay['state']}")
        check(same(replay["charged_usd"], 0.1), "the expired replay is not charged in full")
        again = run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)
        check(again["state"] == "expired", "a second replay changed state")
        check(run.count_calls(cur, call) == 1 and same(run.spend(cur, scope), 0.1), "charged more than once")
        return {"replay_state": replay["state"], "spend": run.spend(cur, scope)}
    finally:
        conn.rollback()
        conn.close()


def case_late_overrun_locks(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        call = run.manifest.call_id(cid, "rollback")
        run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)
        cur.execute("select pg_sleep(%s)", (EXPIRY_SLEEP_S,))
        late = run.settle(cur, call, 0.5)
        check(late["state"] == "expired" and same(late["charged_usd"], 0.1), "the charge is not the reservation")
        check(same(late["late_actual_usd"], 0.5) and late["bound_violation"], "the late overrun is not flagged")
        locked = run.scope_row(cur, scope)
        check(locked["locked_at"] is not None and locked["lock_reason"] == "bound_violation", "the scope is not locked")
        nxt = run.manifest.call_id(cid, "rollback")
        code = expect_error(conn, "DL103", lambda c: run.reserve(c, nxt, scope, 0.1))
        check(run.count_calls(cur, nxt) == 0, "a refused reservation left a row")
        return {"lock_reason": locked["lock_reason"], "next_reserve": code}
    finally:
        conn.rollback()
        conn.close()


def case_definite_error(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        key = run.manifest.scope_key(cid, "rollback")
        codes = [expect_error(conn, "22023", lambda c: run.ensure(c, key, 0))]
        cur.execute("select count(*) from v3.ai_budget_scopes where scope_key = %s", (key,))
        check(cur.fetchone()[0] == 0, "a refused scope left a row")
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        call = run.manifest.call_id(cid, "rollback")
        codes.append(expect_error(conn, "22023", lambda c: run.reserve(c, call, scope, 0.1, 0)))
        codes.append(expect_error(conn, "22023", lambda c: run.reserve(c, call, scope, -1)))
        codes.append(expect_error(conn, "22023", lambda c: run.settle(c, call, 0.1)))  # unknown id
        check(run.count_calls(cur, call) == 0 and same(run.spend(cur, scope), 0), "a refused call left a row")
        return {"codes": codes}
    finally:
        conn.rollback()
        conn.close()


def case_work_key_and_read_rule(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        work = uuid.uuid4()
        call = run.manifest.call_id(cid, "rollback")
        first = run.reserve(cur, call, None, 0.1, EXPIRY_TTL_S, work_key=str(work))
        check(first["work_key"] == str(work) and first["scope_id"] is None, f"work key not stored: {first}")
        code = expect_error(conn, "DL102", lambda c: run.reserve(c, call, None, 0.1, EXPIRY_TTL_S,
                                                                 work_key=str(uuid.uuid4())))
        cur.execute("select pg_sleep(%s)", (EXPIRY_SLEEP_S,))
        raw = run.call_row(cur, call)
        check(raw["state"] == "reserved" and same(raw["charged_usd"], 0),
              f"a read changed the raw row (no self transition allowed): {raw}")
        cur.execute("select charge_basis, charged_usd, work_key from v3.ai_cost_call_charges where id = %s", (call,))
        basis, charged, stored = cur.fetchone()
        check(basis == "overdue_reserved" and same(charged, 0.1) and str(stored) == str(work),
              f"the read rule did not charge the overdue reservation in full: {basis} {charged}")
        return {"replay_other_work_key": code, "view_basis": basis, "view_charged": float(charged),
                "raw_state": raw["state"]}
    finally:
        conn.rollback()
        conn.close()


def case_scope_serializes(run: Run, cid: str) -> dict:
    setup = run.connect("service_role")
    with setup.cursor() as cur:
        scope = run.ensure(cur, run.manifest.scope_key(cid, "commit"), 1)["id"]
    holder = run.connect("service_role")
    holder.autocommit = False
    first, second = run.manifest.call_id(cid, "commit"), run.manifest.call_id(cid, "commit")
    run.reserve(holder.cursor(), first, scope, 0.6)
    box = run.contend(holder, lambda cur: run.reserve(cur, second, scope, 0.6))
    check(box.get("code") == "DL101", f"the second reservation past the cap was not refused: {box}")
    # Free race: eight reservations of 0.3 on a 1.0 cap, started together.
    with setup.cursor() as cur:
        raced = run.ensure(cur, run.manifest.scope_key(cid, "commit"), 1)["id"]
    ids = [run.manifest.call_id(cid, "commit") for _ in range(8)]
    out = run.race([lambda cur, i=i: run.reserve(cur, i, raced, 0.3) for i in ids])
    ok = sum(1 for o in out if o.get("result", {}).get("state") == "reserved")
    refused = sum(1 for o in out if o.get("code") == "DL101")
    with setup.cursor() as cur:
        spend = run.spend(cur, raced)
    setup.close()
    holder.close()
    check(ok == 3 and refused == 5 and spend <= 1 + 1e-9, f"cap not held under race: ok={ok} refused={refused} "
          f"spend={spend} {out}")
    return {"waited_s": box["waited_s"], "race_ok": ok, "race_refused": refused, "race_spend": spend}


def case_same_id_scoped(run: Run, cid: str) -> dict:
    setup = run.connect("service_role")
    with setup.cursor() as cur:
        scope = run.ensure(cur, run.manifest.scope_key(cid, "commit"), 1)["id"]
    seen = {}
    for label, second_amount, want in (("same payload", 0.2, None), ("other payload", 0.3, "DL102")):
        call = run.manifest.call_id(cid, "commit")
        holder = run.connect("service_role")
        holder.autocommit = False
        run.reserve(holder.cursor(), call, scope, 0.2)
        box = run.contend(holder, lambda cur: run.reserve(cur, call, scope, second_amount))
        holder.close()
        with setup.cursor() as cur:
            check(run.count_calls(cur, call) == 1, f"{label}: more than one row")
        if want:
            check(box.get("code") == want, f"{label}: expected {want}, got {box}")
        else:
            check(box.get("result", {}).get("id") == call and box["result"]["state"] == "reserved",
                  f"{label}: the twin did not get the same answer: {box}")
        seen[label] = box.get("code") or box["result"]["state"]
    with setup.cursor() as cur:
        spend = run.spend(cur, scope)
    setup.close()
    check(same(spend, 0.4), f"scope spend {spend} != 0.4 (two calls of 0.2)")
    return {"outcomes": seen, "spend": spend}


def case_same_id_unscoped(run: Run, cid: str) -> dict:
    setup = run.connect("service_role")
    seen = {}
    for label, second_amount, finish, want in (("same payload", 0.2, "commit", "same"),
                                               ("other payload", 0.3, "commit", "DL102"),
                                               ("holder rolls back", 0.2, "rollback", "own")):
        call = run.manifest.call_id(cid, "commit")
        holder = run.connect("service_role")
        holder.autocommit = False
        run.reserve(holder.cursor(), call, None, 0.2)
        box = run.contend(holder, lambda cur: run.reserve(cur, call, None, second_amount), finish)
        holder.close()
        with setup.cursor() as cur:
            check(run.count_calls(cur, call) == 1, f"{label}: not exactly one row")
        if want == "DL102":
            check(box.get("code") == "DL102", f"{label}: expected DL102, got {box}")
        else:
            check(box.get("result", {}).get("id") == call and box["result"]["state"] == "reserved",
                  f"{label}: unexpected answer {box}")
        seen[label] = box.get("code") or want
    setup.close()
    return {"outcomes": seen}


def case_ensure_twins(run: Run, cid: str) -> dict:
    key = run.manifest.scope_key(cid, "commit")
    holder = run.connect("service_role")
    holder.autocommit = False
    first = run.ensure(holder.cursor(), key, 1)
    box = run.contend(holder, lambda cur: run.ensure(cur, key, 2))
    holder.close()
    setup = run.connect("service_role")
    with setup.cursor() as cur:
        cur.execute("select count(*), min(cap_usd) from v3.ai_budget_scopes where scope_key = %s", (key,))
        rows, cap = cur.fetchone()
    setup.close()
    second = box.get("result") or {}
    check(rows == 1 and second.get("id") == first["id"] and same(cap, 1) and same(second.get("cap_usd"), 1),
          f"ensure twins: rows={rows} cap={cap} second={box}")
    return {"rows": rows, "cap": float(cap), "waited_s": box["waited_s"]}


def case_settle_vs_reserve(run: Run, cid: str) -> dict:
    setup = run.connect("service_role")
    with setup.cursor() as cur:
        scope = run.ensure(cur, run.manifest.scope_key(cid, "commit"), 5)["id"]
        open_a, open_b = run.manifest.call_id(cid, "commit"), run.manifest.call_id(cid, "commit")
        run.reserve(cur, open_a, scope, 0.1)
        run.reserve(cur, open_b, scope, 0.1)
    # Reserve holds the scope; settle must wait for it, not deadlock.
    holder = run.connect("service_role")
    holder.autocommit = False
    run.reserve(holder.cursor(), run.manifest.call_id(cid, "commit"), scope, 0.1)
    box1 = run.contend(holder, lambda cur: run.settle(cur, open_a, 0.05))
    holder.close()
    check(box1.get("result", {}).get("state") == "settled", f"settle behind reserve: {box1}")
    # Settle holds scope and call; reserve must wait for it.
    holder = run.connect("service_role")
    holder.autocommit = False
    run.settle(holder.cursor(), open_b, 0.05)
    nxt = run.manifest.call_id(cid, "commit")
    box2 = run.contend(holder, lambda cur: run.reserve(cur, nxt, scope, 0.1))
    holder.close()
    check(box2.get("result", {}).get("state") == "reserved", f"reserve behind settle: {box2}")
    # Free race of settles, releases and reserves on the same scope.
    with setup.cursor() as cur:
        targets = [run.manifest.call_id(cid, "commit") for _ in range(6)]
        for call in targets:
            run.reserve(cur, call, scope, 0.1)
    fresh = [run.manifest.call_id(cid, "commit") for _ in range(6)]
    bodies = ([lambda cur, c=c: run.settle(cur, c, 0.05) for c in targets[:3]]
              + [lambda cur, c=c: rpc(cur, "release_ai_budget", c) for c in targets[3:]]
              + [lambda cur, c=c: run.reserve(cur, c, scope, 0.1) for c in fresh])
    out = run.race(bodies)
    failed = [o for o in out if "error" in o]
    with setup.cursor() as cur:
        spend = run.spend(cur, scope)
    setup.close()
    check(not failed and spend <= 5, f"race: failed={failed} spend={spend}")
    return {"waited_s": [box1["waited_s"], box2["waited_s"]], "race_calls": len(out), "spend": spend}


def case_sweep_vs_settle(run: Run, cid: str) -> dict:
    setup = run.connect("service_role")
    with setup.cursor() as cur:
        scope = run.ensure(cur, run.manifest.scope_key(cid, "commit"), 1)["id"]
        overdue = run.manifest.call_id(cid, "commit")
        run.reserve(cur, overdue, scope, 0.1, EXPIRY_TTL_S)
    time.sleep(EXPIRY_SLEEP_S)
    # (a) the sweep holds the call; the settle waits and finds it expired.
    holder = run.connect("service_role")
    holder.autocommit = False
    swept = rpc(holder.cursor(), "expire_ai_budget", 1000)
    box_a = run.contend(holder, lambda cur: run.settle(cur, overdue, 0.05))
    holder.close()
    row_a = box_a.get("result") or {}
    check(swept >= 1 and row_a.get("state") == "expired" and same(row_a.get("charged_usd"), 0.1)
          and row_a.get("actual_usd") is None and same(row_a.get("late_actual_usd"), 0.05),
          f"sweep first: one transition to expired expected, got {box_a}")
    # (b) the settle holds the call while it passes its expiry; the sweep waits, re-checks, and leaves it settled.
    with setup.cursor() as cur:
        racing = run.manifest.call_id(cid, "commit")
        run.reserve(cur, racing, scope, 0.1, 3)
    holder = run.connect("service_role")
    holder.autocommit = False
    started = time.monotonic()
    settled = run.settle(holder.cursor(), racing, 0.05)
    check(settled["state"] == "settled", f"the settle did not land before expiry: {settled}")
    time.sleep(max(0.0, 3.3 - (time.monotonic() - started)))
    box_b = run.contend(holder, lambda cur: rpc(cur, "expire_ai_budget", 1000))
    holder.close()
    with setup.cursor() as cur:
        row_b = run.call_row(cur, racing)
    setup.close()
    check("error" not in box_b and row_b["state"] == "settled" and same(row_b["charged_usd"], 0.05),
          f"settle first: the sweep overrode the settle: {box_b} {row_b}")
    return {"sweep_first": row_a.get("state"), "settle_first": row_b["state"], "sweep_count_b": box_b.get("result")}


def case_expiry_between(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        call = run.manifest.call_id(cid, "rollback")
        run.reserve(cur, call, scope, 0.1, EXPIRY_TTL_S)
        cur.execute("select pg_sleep(%s)", (EXPIRY_SLEEP_S,))
        late = run.settle(cur, call, 0.05)
        check(late["state"] == "expired" and late["actual_usd"] is None and same(late["late_actual_usd"], 0.05)
              and same(late["charged_usd"], 0.1) and not late["bound_violation"], f"late settle: {late}")
        check(run.scope_row(cur, scope)["locked_at"] is None, "a late settle within the bound locked the scope")
        repeat = run.settle(cur, call, 0.07)
        check(repeat["settle_conflict"] and same(repeat["late_actual_usd"], 0.05), "a second late value overwrote")
        return {"state": late["state"], "late_actual_usd": late["late_actual_usd"]}
    finally:
        conn.rollback()
        conn.close()


def case_non_finite(run: Run, cid: str) -> dict:
    conn = in_rollback(run)
    try:
        cur = conn.cursor()
        refused = []
        for value in ("NaN", "Infinity", "-Infinity"):
            key = run.manifest.scope_key(cid, "rollback")
            refused.append(("ensure", value, expect_error(conn, "22023", lambda c: run.ensure(c, key, value))))
        scope = run.ensure(cur, run.manifest.scope_key(cid, "rollback"), 1)["id"]
        for value in ("NaN", "Infinity", "-Infinity"):
            call = run.manifest.call_id(cid, "rollback")
            refused.append(("reserve", value, expect_error(conn, "22023", lambda c: run.reserve(c, call, scope, value))))
            check(run.count_calls(cur, call) == 0, "a refused amount left a row")
        unknown = []
        for value in ("NaN", "Infinity"):
            call = run.manifest.call_id(cid, "rollback")
            run.reserve(cur, call, scope, 0.1)
            row = run.settle(cur, call, value)
            # settle never fails a delivered result: a non-finite cost is an UNKNOWN cost, charged in full.
            check(row["state"] == "settled" and row["actual_usd"] is None and same(row["charged_usd"], 0.1)
                  and not row["bound_violation"], f"settle {value}: {row}")
            unknown.append(value)
        return {"refused": len(refused), "settle_as_unknown": unknown}
    finally:
        conn.rollback()
        conn.close()


def case_grants(run: Run, cid: str) -> dict:
    dummy = {"ensure_ai_budget_scope": (KIND, str(uuid.uuid4()), 1),
             "reserve_ai_budget": (str(uuid.uuid4()), None, KIND, run.manifest.marker, "m", "p", 0.1, 60, None),
             "settle_ai_budget": (str(uuid.uuid4()), 0.1, 200, 1, 1, 2),
             "release_ai_budget": (str(uuid.uuid4()),),
             "expire_ai_budget": (1,)}
    seen: dict = {}
    for role in ("anon", "authenticated"):
        conn = run.connect(role)
        for name, args in dummy.items():
            msg = expect_error(conn, "42501", lambda c, n=name, a=args: rpc(c, n, *a))
            seen[f"{role}:{name}"] = msg
        for table in TABLES + VIEWS:
            seen[f"{role}:select {table}"] = expect_error(conn, "42501",
                                                          lambda c, t=table: c.execute(f"select count(*) from {t}"))
        conn.close()
    conn = run.connect("service_role")
    with conn.cursor() as cur:
        for name, types in FUNCTIONS.items():
            sig = f"v3.{name}({', '.join(types)})"
            for role, want in (("anon", False), ("authenticated", False), ("service_role", True)):
                cur.execute("select has_function_privilege(%s, %s, 'execute')", (role, sig))
                check(cur.fetchone()[0] is want, f"{role} execute on {sig} is not {want}")
        for table in TABLES:
            for role, want in (("anon", False), ("authenticated", False), ("service_role", True)):
                cur.execute("select has_table_privilege(%s, %s, 'select,insert,update,delete')", (role, table))
                check(cur.fetchone()[0] is want, f"{role} privileges on {table} are not {want}")
            cur.execute("select relrowsecurity from pg_class where oid = %s::regclass", (table,))
            check(cur.fetchone()[0] is True, f"RLS is off on {table}")
    conn.close()
    conn = run.connect("service_role")
    with conn.cursor() as cur:
        cur.execute("select has_table_privilege('service_role', 'v3.ai_cost_call_charges', 'select')")
        check(cur.fetchone()[0] is True, "service_role cannot read the M2.3b charge view")
    conn.close()
    return {"denied": len(seen), "catalog": "anon/authenticated none, service_role all, RLS on"}


CASES: tuple[Case, ...] = (
    Case("grants", "no-write",
         "grants: anon and authenticated cannot execute any function or read either table; RLS on", case_grants),
    Case("overdue_paths", "rollback",
         "as service_role: settle, release and expire_ai_budget of an overdue reservation succeed "
         "(no helper grant needed)", case_overdue_paths),
    Case("replay_after_expiry", "rollback",
         "as service_role: replaying an id past its expiry returns state expired, charged once, never reserved",
         case_replay_after_expiry),
    Case("late_overrun_locks", "rollback",
         "as service_role: a late settle above the reservation sets bound_violation, locks the scope, next reserve DL103",
         case_late_overrun_locks),
    Case("definite_error", "rollback",
         "as service_role: a definite error (22023) aborts the call without leaving a partial row", case_definite_error),
    Case("expiry_between", "rollback",
         "a reservation reaching expires_at between reserve and settle: settle records late_actual_usd only",
         case_expiry_between),
    Case("non_finite", "rollback", "NaN and Infinity numeric arguments are refused by every function", case_non_finite),
    Case("work_key_and_read_rule", "rollback",
         "record: the work key is stored and checked on replay; an overdue reservation is read as its full "
         "reservation through the view, never self-transitioned", case_work_key_and_read_rule),
    Case("scope_serializes", "commit",
         "two sessions reserve on one scope at the same time: the row lock serializes them and the cap holds",
         case_scope_serializes),
    Case("same_id_scoped", "commit",
         "two sessions reserve the same id at the same time: one row, the second gets the same answer or DL102",
         case_same_id_scoped),
    Case("same_id_unscoped", "commit",
         "two unscoped reserves of one id race: insert on conflict then compare, never two rows", case_same_id_unscoped),
    Case("ensure_twins", "commit", "ensure_ai_budget_scope from two sessions at once: one row, the first cap",
         case_ensure_twins),
    Case("settle_vs_reserve", "commit",
         "settle racing reserve on the same scope: no deadlock (scope then call lock order everywhere)",
         case_settle_vs_reserve),
    Case("sweep_vs_settle", "commit",
         "expire_ai_budget racing a settle of the same call: one transition only, constraint holds", case_sweep_vs_settle),
)


# --- run ----------------------------------------------------------------------------------------------------------

def bootstrap_local(target: Target, migration: Path = MIGRATION) -> None:
    admin = psycopg2.connect(target.admin_dsn)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute("select count(*) from pg_roles where rolname in ('anon', 'authenticated', 'service_role', "
                    "'authenticator')")
        if cur.fetchone()[0]:
            raise RefusedTarget("the local cluster is not fresh (roles exist); start a new runtime")
        cur.execute(LOCAL_BOOTSTRAP_ROLES)
        cur.execute(f"create database {LOCAL_DB} encoding 'UTF8' template template0")
    admin.close()
    db = psycopg2.connect(target.admin_dsn.replace("dbname=postgres", f"dbname={LOCAL_DB}"))
    with db, db.cursor() as cur:
        cur.execute(LOCAL_BOOTSTRAP_DB)
        cur.execute(migration.read_text(encoding="utf-8"))  # one transaction, as the migration owner
        cur.execute(MIGRATION_B.read_text(encoding="utf-8"))  # M2.3b: work key and read rule, after M2.3a
    db.close()


def preflight(target: Target) -> dict:
    probe = psycopg2.connect(target.app_dsn)
    probe.autocommit = True
    with probe.cursor() as cur:
        cur.execute("select current_setting('server_version'), session_user")
        version, login = cur.fetchone()
    probe.close()
    for role in APP_ROLES:
        Run.connect(SimpleRun(target), role).close()  # each role connects and is not superuser
    conn = Run.connect(SimpleRun(target), "service_role")
    with conn.cursor() as cur:
        for name, types in FUNCTIONS.items():
            cur.execute("select to_regprocedure(%s) is not null", (f"v3.{name}({', '.join(types)})",))
            if not cur.fetchone()[0]:
                raise RefusedTarget(f"v3.{name} is missing: the M2.3a migration is not applied on this target")
        cur.execute("select (select count(*) from v3.ai_cost_calls), (select count(*) from v3.ai_budget_scopes)")
        calls, scopes = cur.fetchone()
    conn.close()
    if calls or scopes:
        raise RefusedTarget(f"the ledger already holds {calls} calls and {scopes} scopes; the sweep cases are "
                            "global, so the harness runs only on empty ledger tables")
    return {"server_version": version, "login": login, "baseline_calls": calls, "baseline_scopes": scopes}


class SimpleRun:
    """Just enough of Run for `Run.connect` during preflight (no observer, no manifest)."""

    def __init__(self, target: Target):
        self.target = target
        self.sql_pids: dict[Any, int] = {}
        self.driver_pids: dict[Any, int] = {}
        self.active_test_pids: set[int] = set()
        self.pid_evidence: list[dict[str, Any]] = []


def cleanup(target: Target, manifest: Manifest) -> dict:
    conn = Run.connect(SimpleRun(target), "service_role")
    conn.autocommit = False
    deleted = []
    with conn, conn.cursor() as cur:
        for sql, params in cleanup_statements(manifest):
            cur.execute(sql, params)
            deleted.append(cur.rowcount)
    conn.autocommit = True
    residue = {}
    with conn.cursor() as cur:
        for label, sql, params in residue_statements(manifest):
            cur.execute(sql, params)
            residue[label] = cur.fetchone()[0]
        cur.execute("select (select count(*) from v3.ai_cost_calls), (select count(*) from v3.ai_budget_scopes)")
        residue["ledger_calls_total"], residue["ledger_scopes_total"] = cur.fetchone()
    conn.close()
    return {"deleted_calls": deleted[0], "deleted_scopes": deleted[1], "residue": residue,
            "clean": all(v == 0 for v in residue.values())}


def rolled_back(target: Target, manifest: Manifest, case: str) -> dict:
    conn = Run.connect(SimpleRun(target), "service_role")
    with conn.cursor() as cur:
        found = {}
        for label, sql, params in residue_statements(manifest, case):
            cur.execute(sql, params)
            found[label] = cur.fetchone()[0]
    conn.close()
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target", choices=("local", "dev"), required=True)
    ap.add_argument("--runtime", help="local: /tmp/deeplingo-m23a-pg.XXXXXX from ledger_pg_runtime_m2_3a.sh")
    ap.add_argument("--confirm-dev", action="store_true", help="dev: the owner approved this run")
    ap.add_argument("--driver-path", help="directory holding psycopg2 (default: the local runtime's)")
    ap.add_argument("--cases", help="comma-separated case ids (default: all 13)")
    ap.add_argument("--out-dir", default=".", type=Path)
    ap.add_argument("--cleanup", type=Path, help="only clean up the run of this manifest, then verify")
    ap.add_argument("--migration", type=Path, default=MIGRATION,
                    help="local only: another migration file, to prove the harness fails on a known-bad version")
    args = ap.parse_args(argv)
    try:
        target = resolve_target(args.target, runtime=args.runtime, confirm_dev=args.confirm_dev)
    except RefusedTarget as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.migration != MIGRATION and target.name != "local":
        print("REFUSED: --migration is for the local target only", file=sys.stderr)
        return 2
    driver = args.driver_path or (f"{args.runtime}/runtime/usr/lib/python3/dist-packages" if args.runtime else None)
    load_driver(driver)

    if args.cleanup:
        manifest = Manifest.load(args.cleanup)
        result = cleanup(target, manifest)
        print(json.dumps(result, indent=2))
        return 0 if result["clean"] else 1

    selected = [c for c in CASES if not args.cases or c.id in args.cases.split(",")]
    try:
        if target.name == "local":
            bootstrap_local(target, args.migration)
        pre = preflight(target)
    except (RefusedTarget, CaseFailed) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    run_id = new_run_id()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest = Manifest.create(args.out_dir, run_id, target.name)
    run = Run(target, manifest)
    results = []
    try:
        for case in selected:
            started = time.monotonic()
            entry = {"id": case.id, "mode": case.mode, "covers": case.covers}
            try:
                entry.update(status="PASS", observations=case.body(run, case.id))
                if case.mode in ("no-write", "rollback"):
                    left = rolled_back(target, manifest, case.id)  # a fresh connection sees none of its rows
                    entry["after_rollback"] = left
                    check(not any(left.values()), f"rows survived the rollback: {left}")
            except Exception as exc:  # noqa: BLE001 - every case is reported, the run continues
                entry.update(status="FAIL", error=f"{type(exc).__name__}: {exc}")
            entry["seconds"] = round(time.monotonic() - started, 2)
            results.append(entry)
            print(f"{entry['status']:4} {case.mode:8} {case.id:22} {entry['seconds']:6.2f}s "
                  f"{entry.get('error', '')}", flush=True)
    finally:
        run.observer.close()
        cleaned = cleanup(target, manifest)
    report = {"run_id": run_id, "target": target.name, "preflight": pre, "cases": results, "cleanup": cleaned,
              "manifest": str(manifest.path), "pid_evidence": run.pid_evidence,
              "pooler_pid_divergence": any(e.get("differs") for e in run.pid_evidence)}
    out = args.out_dir / f"it-m23a-{run_id}-results.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    passed = sum(1 for r in results if r["status"] == "PASS")
    print(f"{passed}/{len(results)} passed; cleanup clean={cleaned['clean']} residue={cleaned['residue']}; "
          f"report {out}")
    return 0 if passed == len(results) and cleaned["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())

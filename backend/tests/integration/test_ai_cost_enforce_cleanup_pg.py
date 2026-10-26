"""M2.3c enforce cleanup on a real local PostgreSQL with the full migration chain, through the real adapter
(`scripts/platform/ai_cost_enforce_db.py`) and the three-step CLI. Rows are created by the ledger's own functions as the
service role, so the real constraints run (scope kind, the restrict foreign key, the state checks).

The local runtime has no Supabase project name in its connection string, so the CLI tests replace the project-name check
with the project the test runs against; the check itself is tested offline. Skipped unless DEEPLINGO_IT_PG_RUNTIME is
set, like the other PostgreSQL suites.
"""
from uuid import uuid4

import pytest

from tests.integration.test_budget_pipeline_pg import (  # noqa: F401 - fixtures and the environment gate
    RUNTIME,
    app_db,
    owner,
    pg_chain,
    registry,
)

pytestmark = pytest.mark.skipif(not RUNTIME, reason="set DEEPLINGO_IT_PG_RUNTIME to a disposable local PostgreSQL")

if RUNTIME:
    import psycopg2

    from scripts.platform import ai_cost_enforce_gate as gate
    from scripts.platform import smoke_ai_cost_enforce_cleanup as cli
    from scripts.platform import verify_content_failure_pg_m2_3c as chain
    from scripts.platform.ai_cost_enforce_db import BudgetRows
    from tests.integration.test_budget_pipeline_pg import IT_DB

AMOUNT = 0.0028  # the worst case of one request at the test price
PROJECT = "localruntimetest"  # stands in for the Supabase project name in the CLI tests


def _spend(conn, kind, key, *, settle=True):
    """One call under the scope of (kind, key), created by the ledger's functions. Returns the call id."""
    call_id = str(uuid4())
    with conn.cursor() as cur:
        cur.execute("select v3.ensure_ai_budget_scope(%s, %s::uuid, 0.10)", (kind, str(key)))
        cur.execute("select id::text from v3.ai_budget_scopes where kind = %s and scope_key = %s::uuid", (kind, str(key)))
        scope_id = cur.fetchone()[0]
        cur.execute("select v3.reserve_ai_budget(%s::uuid, %s::uuid, %s, 'gemini', 'gemini-test', 'test-price-v1', %s,"
                    " 3600, %s::uuid)", (call_id, scope_id, kind, AMOUNT, str(key)))
        if settle:
            _settle(conn, call_id)
    return call_id


def _settle(conn, call_id, actual=0.0006):
    with conn.cursor() as cur:
        cur.execute("select v3.settle_ai_budget(%s::uuid, %s, 200, 300, 60, 360)", (call_id, actual))


def _service(conn):
    with conn.cursor() as cur:
        cur.execute("set role service_role")
    return conn


def _calls_in(conn, kind, key):
    """Calls under the scope of (kind, key), counted through the scope."""
    with conn.cursor() as cur:
        cur.execute("select count(*) from v3.ai_cost_calls c join v3.ai_budget_scopes s on s.id = c.scope_id "
                    "where s.kind = %s and s.scope_key = %s::uuid", (kind, str(key)))
        return cur.fetchone()[0]


def _scope_exists(conn, kind, key):
    with conn.cursor() as cur:
        cur.execute("select count(*) from v3.ai_budget_scopes where kind = %s and scope_key = %s::uuid", (kind, str(key)))
        return cur.fetchone()[0] == 1


def _cleanup(rows, snapshot, keys, store, **overrides):
    kwargs = dict(snapshot=snapshot, current=rows.read_state(), trial_keys=keys, store=store,
                  read_calls=rows.read_calls, read_state=rows.read_state, delete_call=rows.delete_call,
                  delete_scope=rows.delete_scope)
    kwargs.update(overrides)
    return gate.cleanup_trial_budget(**kwargs)


def _trial(app_db, registry, tmp_path):
    """Before the run: an older video scope with a settled call. The trial then spends twice on its region."""
    rows = BudgetRows(app_db)
    old_video, region = uuid4(), uuid4()
    registry.keys.update({old_video, region})
    _spend(app_db, "video_preparation", old_video)
    snapshot = rows.read_state()
    _spend(app_db, "region_preparation", region)
    _spend(app_db, "region_preparation", region)
    return rows, snapshot, {str(region): "region_preparation"}, region, old_video, cli.FileStore(tmp_path / "plan.json")


def test_the_adapter_cleanup_removes_only_the_trials_scope_and_its_calls(app_db, owner, registry, tmp_path):
    rows, snapshot, keys, region, old_video, store = _trial(app_db, registry, tmp_path)
    summary = _cleanup(rows, snapshot, keys, store)
    assert summary["calls_removed"] == 2 and summary["snapshot_intact"] and summary["evidence_reconciles"]
    assert not _scope_exists(owner, "region_preparation", region) and _calls_in(owner, "region_preparation", region) == 0
    assert _scope_exists(owner, "video_preparation", old_video) and _calls_in(owner, "video_preparation", old_video) == 1
    evidence = store.load_evidence()
    assert len(evidence["calls"]) == 2
    first = next(iter(evidence["calls"].values()))
    assert first["state"] == "settled" and first["charged_usd"] == first["actual_usd"] == 0.0006
    assert first["model"] == "gemini-test" and first["price_version"] == "test-price-v1" and first["total_tokens"] == 360
    assert evidence["scopes"][str(next(iter(store.load()["scopes"])))]["cap_usd"] == 0.10


def test_a_plan_made_while_reserved_waits_for_the_settle_and_the_evidence_then_reconciles(
        app_db, owner, registry, tmp_path):
    rows = BudgetRows(app_db)
    old_video, region = uuid4(), uuid4()
    registry.keys.update({old_video, region})
    _spend(app_db, "video_preparation", old_video)
    snapshot = rows.read_state()
    _spend(app_db, "region_preparation", region)
    reserved = _spend(app_db, "region_preparation", region, settle=False)  # still reserved when the plan is made
    keys = {str(region): "region_preparation"}
    store = cli.FileStore(tmp_path / "plan.json")
    store.save(gate.plan_trial_budget(snapshot, rows.read_state(), trial_keys=keys, read_calls=rows.read_calls))

    with pytest.raises(gate.CleanupRefused, match="still reserved"):
        _cleanup(rows, snapshot, keys, store)
    assert _calls_in(owner, "region_preparation", region) == 2 and store.load_evidence()["calls"] == {}

    _settle(owner, reserved, actual=0.0006)  # the settle lands
    summary = _cleanup(rows, snapshot, keys, store)
    assert summary["calls_removed"] == 2 and summary["evidence_reconciles"]
    assert _calls_in(owner, "region_preparation", region) == 0
    recorded = store.load_evidence()["calls"][reserved]
    assert recorded["state"] == "settled" and recorded["charged_usd"] == recorded["actual_usd"] == 0.0006
    assert gate.evidence_reconciles(store.load(), store.load_evidence()) == []  # the figures survive the cleanup


def test_a_call_committed_by_another_connection_during_the_delete_is_kept_and_the_scope_stays(
        app_db, owner, registry, tmp_path):
    rows, snapshot, keys, region, _, store = _trial(app_db, registry, tmp_path)
    racer = _service(owner)  # a second connection: the call it commits is not in the saved plan
    inner_delete = rows.delete_call
    raced = []

    def racing_delete(scope_id, call_id):
        deleted = inner_delete(scope_id, call_id)
        if not raced:
            raced.append(_spend(racer, "region_preparation", region))
        return deleted

    with pytest.raises(gate.CleanupRefused, match="during the delete"):
        _cleanup(rows, snapshot, keys, store, delete_call=racing_delete)
    assert raced and _calls_in(owner, "region_preparation", region) == 1  # only the call committed during the delete is left
    assert _scope_exists(owner, "region_preparation", region)


def test_a_scope_created_after_a_completed_cleanup_with_the_same_key_is_not_adopted(app_db, owner, registry, tmp_path):
    rows, snapshot, keys, region, old_video, store = _trial(app_db, registry, tmp_path)
    _cleanup(rows, snapshot, keys, store)  # completed
    _spend(_service(owner), "region_preparation", region)  # a new scope with the trial's key, created later
    with pytest.raises(gate.CleanupRefused, match="appeared after the identity was saved"):
        _cleanup(rows, snapshot, keys, store)
    assert _scope_exists(owner, "region_preparation", region) and _calls_in(owner, "region_preparation", region) == 1
    assert _scope_exists(owner, "video_preparation", old_video) and _calls_in(owner, "video_preparation", old_video) == 1


def test_a_video_scope_on_the_trials_region_key_is_refused_before_any_delete(app_db, owner, registry, tmp_path):
    rows, snapshot, keys, region, old_video, store = _trial(app_db, registry, tmp_path)
    _spend(_service(owner), "video_preparation", region)  # the kind does not match the region key
    with pytest.raises(gate.CleanupRefused, match="its key is not that kind's"):
        _cleanup(rows, snapshot, keys, store)
    assert _scope_exists(owner, "region_preparation", region) and _calls_in(owner, "region_preparation", region) == 2
    assert _scope_exists(owner, "video_preparation", old_video)


# --- the CLI: one transaction; a refusal rolls back every delete made before it ---------------------------------------

@pytest.fixture
def cli_env(monkeypatch):
    """Point the CLI at the local runtime. The project name is not in a local connection string, so the check is set to
    the test project; the check itself is covered offline."""
    monkeypatch.setenv(cli.URL_ENV, f"https://{PROJECT}.supabase.co")
    monkeypatch.setenv(cli.DSN_ENV, f"host={RUNTIME}/socket port={chain.PORT} dbname={IT_DB} user=postgres "
                                    "options='-c role=service_role'")
    monkeypatch.setattr(cli, "same_project", lambda url, dsn, ref: None)
    return f"{RUNTIME}/socket"


def test_a_refusal_in_the_cli_transaction_rolls_back_the_deletes_made_before_it(
        app_db, owner, registry, tmp_path, monkeypatch, cli_env, capsys):
    old_video, region = uuid4(), uuid4()
    registry.keys.update({old_video, region})
    _spend(app_db, "video_preparation", old_video)
    snapshot, plan = tmp_path / "snapshot.json", tmp_path / "plan.json"
    assert cli.main(["snapshot", "--expected-host", cli_env, "--project-ref", PROJECT, "--out", str(snapshot)]) == 0
    _spend(app_db, "region_preparation", region)
    _spend(app_db, "region_preparation", region)
    assert cli.main(["plan", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--region-id", str(region), "--plan", str(plan)]) == 0

    # A failure part-way through the deletes: the first call is deleted inside the transaction; then, while the cleanup
    # still holds its row locks, a write into the trial's scope waits (the racer's lock timeout shows it); the second
    # delete fails.
    racer = _service(owner)
    with racer.cursor() as cur:
        cur.execute("set lock_timeout = '300ms'")
    original = BudgetRows.delete_call
    calls_deleted, blocked = [], []

    def delete_then_fail(self, scope_id, call_id):
        if calls_deleted:
            raise OSError("connection reset during the second delete")
        deleted = original(self, scope_id, call_id)
        calls_deleted.append(call_id)
        try:
            _spend(racer, "region_preparation", region)
        except psycopg2.Error as exc:
            blocked.append(exc.pgcode)
        return deleted

    monkeypatch.setattr(BudgetRows, "delete_call", delete_then_fail)
    with pytest.raises(OSError):
        cli.main(["cleanup", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                  "--plan", str(plan)])
    assert blocked == ["55P03"]  # the racing write waited on the cleanup's lock and was refused by timeout
    assert len(calls_deleted) == 1  # one delete had been made inside the transaction
    # The rollback restored it: both planned calls, their scope, and the older rows are as they were.
    assert _calls_in(owner, "region_preparation", region) == 2 and _scope_exists(owner, "region_preparation", region)
    assert _scope_exists(owner, "video_preparation", old_video) and _calls_in(owner, "video_preparation", old_video) == 1
    assert plan.exists() and cli.FileStore(plan).evidence_path.exists()  # the identity and evidence stay for a rerun


def test_the_cli_refuses_another_project_before_it_reads_or_writes(app_db, owner, registry, tmp_path, monkeypatch):
    monkeypatch.setenv(cli.URL_ENV, "https://zzzzzzzzzzzzzzzzzzzz.supabase.co")  # the PostgREST channel names another project
    monkeypatch.setenv(cli.DSN_ENV, f"host={RUNTIME}/socket port={chain.PORT} dbname={IT_DB} user=postgres")
    with pytest.raises(SystemExit, match="PostgREST URL is for project"):
        cli.main(["snapshot", "--expected-host", f"{RUNTIME}/socket", "--project-ref", PROJECT,
                  "--out", str(tmp_path / "s.json")])
    assert not (tmp_path / "s.json").exists()

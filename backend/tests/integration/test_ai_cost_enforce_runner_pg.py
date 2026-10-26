"""M2.3c enforce runner on a real local PostgreSQL with the full migration chain. The runner's client is a PostgREST-style
object whose rpc calls run the ledger's own functions in the database (the same functions PostgREST exposes), so the four
cases go through the application's ledger code and the real RPCs. Cleanup is the three-step CLI. Skipped unless
DEEPLINGO_IT_PG_RUNTIME is set.
"""
import json
import time
from uuid import UUID, uuid4

import httpx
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

    from scripts.platform import ai_cost_enforce_runner as runner
    from scripts.platform import ai_cost_enforce_gate as gate
    from scripts.platform import smoke_ai_cost_enforce_cleanup as cli
    from scripts.platform import verify_content_failure_pg_m2_3c as chain
    from scripts.platform import ai_cost_enforce_accounting as acc
    from scripts.platform import smoke_ai_cost_enforce_run as run_cli
    from scripts.platform.ai_cost_enforce_db import CALL_COLUMNS, BudgetRows
    from scripts.platform.ai_cost_enforce_journal import Caps, Journal
    from tests.integration.test_budget_pipeline_pg import IT_DB
    from tests.platform import test_ai_cost_recording as rec

PROJECT = "localruntimetest"


class _Coded(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Data:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class PgRpc:
    """A PostgREST-style client over one autocommit connection: `rpc(name, params)` calls `v3.<name>` with named
    arguments. A database error leaves with its SQLSTATE as `code`, as PostgREST reports it."""

    def __init__(self, conn):
        self.conn = conn

    def schema(self, name):
        assert name == "v3"
        return self

    def rpc(self, name, params):
        args = ", ".join(f"{key} => %s" for key in params)
        with self.conn.cursor() as cur:
            try:
                cur.execute(f"select v3.{name}({args})", list(params.values()))
            except psycopg2.Error as exc:
                raise _Coded(exc.pgcode) from exc
            return _Data(cur.fetchone()[0])


@pytest.fixture
def cli_env(monkeypatch):
    monkeypatch.setenv(cli.URL_ENV, f"https://{PROJECT}.supabase.co")
    monkeypatch.setenv(cli.DSN_ENV, f"host={RUNTIME}/socket port={chain.PORT} dbname={IT_DB} user=postgres "
                                    "options='-c role=service_role'")
    monkeypatch.setattr(cli, "same_project", lambda url, dsn, ref: None)  # the local runtime has no project name
    return f"{RUNTIME}/socket"


def _service(conn):
    with conn.cursor() as cur:
        cur.execute("set role service_role")
    return conn


def _scope_count(conn, key):
    with conn.cursor() as cur:
        cur.execute("select count(*) from v3.ai_budget_scopes where scope_key = %s::uuid", (str(key),))
        return cur.fetchone()[0]


def _calls(conn, key):
    with conn.cursor() as cur:
        cur.execute("select s.kind, c.state from v3.ai_cost_calls c join v3.ai_budget_scopes s on s.id = c.scope_id "
                    "where s.scope_key = %s::uuid", (str(key),))
        return cur.fetchall()


def test_the_four_cases_through_the_real_rpcs_then_the_cli_cleans_up_and_the_verdict_holds(
        app_db, owner, registry, cli_env, tmp_path, capsys):
    snapshot = tmp_path / "snapshot.json"
    assert cli.main(["snapshot", "--expected-host", cli_env, "--project-ref", PROJECT, "--out", str(snapshot)]) == 0
    capsys.readouterr()

    journal = Journal(tmp_path / "journal.jsonl", "m23c-pg-run")
    keys = {c.name: str(uuid4()) for c in runner.CASES}
    result = runner.run_cases(client=PgRpc(_service(app_db)), inner=httpx.MockTransport(_host()), journal=journal,
                              caps=Caps(max_requests=8, max_usd=0.05), ai_base_url=rec.BASE_URL, ai_host=rec.HOST,
                              model=rec.MODEL, prices={rec.MODEL: rec.BOUND}, provider="gemini",
                              keys=keys)
    assert result["problems"] == []  # the four cases behave as required through the real RPCs
    region_ids, video_ids = result["keys"]["region_ids"], result["keys"]["video_ids"]
    registry.keys.update(UUID(k) for k in region_ids + video_ids)
    # Accounting, from the journal and the real rows, reported apart from the verdict.
    with app_db.cursor() as cur:
        cur.execute(f"select {CALL_COLUMNS}, work_key::text from v3.ai_cost_calls where work_key = any(%s::uuid[])",
                    (region_ids + video_ids,))
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
    manifest = {"cases": [c.name for c in runner.CASES], "case_keys": keys, "price_version": rec.BOUND.price.price_version}
    accounting = acc.account(manifest, journal.read(), rows)
    # ledger_failure injects its reserve failure at the client: whether that reserve reached the database is unknown.
    assert sorted((i["code"], i["case"]) for i in accounting["issues"]) == [
        ("release_outcome_unknown", "ledger_failure"), ("reserve_failed_unknown", "ledger_failure")]
    assert accounting["status"] == "needs_reconciliation" and accounting["exit_code"] == 3
    assert sum(1 for e in journal.read() if e["event"] == "provider_attempt") == 4

    plan = tmp_path / "plan.json"
    args = ["plan", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot), "--plan", str(plan)]
    for key in region_ids:
        args += ["--region-id", key]
    for key in video_ids:
        args += ["--video-id", key]
    assert cli.main(args) == 0
    capsys.readouterr()

    assert cli.main(["cleanup", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--plan", str(plan)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["evidence_reconciles"] is True and summary["enforce_verdict_problems"] == []
    for key in region_ids + video_ids:
        assert _scope_count(app_db, key) == 0 and _calls(app_db, key) == []  # the trial's rows are gone
    evidence = json.loads(plan.with_name("plan.evidence.json").read_text(encoding="utf-8"))
    settled = [c for c in evidence["calls"].values() if c["state"] == "settled"]
    assert len(settled) == 4 and all(c["actual_usd"] == c["charged_usd"] for c in settled)  # 3 region + 1 video


def _host():
    host = rec.FakeHost(rec.completion())
    return host


def test_terminal_states_are_cleaned_by_their_own_rule_and_reported_by_the_verdict_not_refused(
        app_db, owner, registry, cli_env, tmp_path, capsys):
    rpc = PgRpc(_service(app_db))
    region = uuid4()
    registry.keys.add(region)
    snapshot = tmp_path / "snapshot.json"
    assert cli.main(["snapshot", "--expected-host", cli_env, "--project-ref", PROJECT, "--out", str(snapshot)]) == 0
    capsys.readouterr()
    scope = _ensure(rpc, "region_preparation", region)

    def reserve(ttl=3600):
        call = uuid4()
        rpc.rpc("reserve_ai_budget", {"p_id": str(call), "p_scope_id": scope, "p_kind": "region_preparation",
                                      "p_provider": "gemini", "p_model": "gemini-test", "p_price_version": "test-price-v1",
                                      "p_amount_usd": 0.0028, "p_ttl_seconds": ttl, "p_work_key": str(region)}).execute()
        return str(call)

    null_cost = reserve()
    rpc.rpc("settle_ai_budget", {"p_id": null_cost, "p_actual_usd": None, "p_http_status": 200,
                                 "p_prompt_tokens": 1, "p_output_tokens": 1, "p_total_tokens": 2}).execute()
    released = reserve()
    rpc.rpc("release_ai_budget", {"p_id": released}).execute()
    expired = reserve(ttl=1)
    time.sleep(2)
    rpc.rpc("expire_ai_budget", {"p_limit": 100}).execute()

    plan = tmp_path / "plan.json"
    assert cli.main(["plan", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--region-id", str(region), "--plan", str(plan)]) == 0
    capsys.readouterr()
    assert cli.main(["cleanup", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--plan", str(plan)]) == 0  # no refusal: each terminal state is provable
    summary = json.loads(capsys.readouterr().out)
    assert summary["calls_removed"] == 3 and summary["evidence_reconciles"] is True
    problems = " ".join(summary["enforce_verdict_problems"])
    assert f"call {null_cost} settled with an unknown cost" in problems
    assert f"call {released} is released" in problems and f"call {expired} is expired" in problems
    evidence = json.loads(plan.with_name("plan.evidence.json").read_text(encoding="utf-8"))["calls"]
    assert evidence[null_cost]["actual_usd"] is None and evidence[null_cost]["charged_usd"] == 0.0028  # null kept, charged in full
    assert evidence[released]["charged_usd"] == 0.0 and evidence[expired]["charged_usd"] == 0.0028
    assert _scope_count(app_db, region) == 0


def _ensure(rpc, kind, key):
    rpc.rpc("ensure_ai_budget_scope", {"p_kind": kind, "p_scope_key": str(key), "p_cap_usd": 0.10}).execute()
    with rpc.conn.cursor() as cur:
        cur.execute("select id::text from v3.ai_budget_scopes where kind = %s and scope_key = %s::uuid", (kind, str(key)))
        return cur.fetchone()[0]


def test_a_settle_that_lands_during_the_cleanup_is_blocked_by_the_lock_and_the_evidence_stays_true(
        app_db, owner, registry, cli_env, tmp_path, capsys, monkeypatch):
    region = uuid4()
    registry.keys.add(region)
    snapshot = tmp_path / "snapshot.json"
    plan = tmp_path / "plan.json"
    assert cli.main(["snapshot", "--expected-host", cli_env, "--project-ref", PROJECT, "--out", str(snapshot)]) == 0
    rpc = PgRpc(_service(app_db))  # after the snapshot: the trial's scope and calls are new
    scope = _ensure(rpc, "region_preparation", region)
    calls = []
    for _ in range(2):
        call = str(uuid4())
        rpc.rpc("reserve_ai_budget", {"p_id": call, "p_scope_id": scope, "p_kind": "region_preparation",
                                      "p_provider": "gemini", "p_model": "gemini-test", "p_price_version": "test-price-v1",
                                      "p_amount_usd": 0.0028, "p_ttl_seconds": 3600, "p_work_key": str(region)}).execute()
        rpc.rpc("settle_ai_budget", {"p_id": call, "p_actual_usd": 0.0006, "p_http_status": 200, "p_prompt_tokens": 300,
                                     "p_output_tokens": 60, "p_total_tokens": 360}).execute()
        calls.append(call)
    assert cli.main(["plan", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--region-id", str(region), "--plan", str(plan)]) == 0
    capsys.readouterr()

    racer = _service(owner)
    with racer.cursor() as cur:
        cur.execute("set lock_timeout = '300ms'")  # the racer waits briefly, as an ordinary write would
    original = BudgetRows.delete_call
    attempts = []

    def racing_delete(self, scope_id, call_id):
        deleted = original(self, scope_id, call_id)  # inside the CLI's transaction, after the evidence was saved
        if not attempts:
            try:
                PgRpc(racer).rpc("settle_ai_budget", {"p_id": calls[1], "p_actual_usd": 0.0009, "p_http_status": 200,
                                                      "p_prompt_tokens": 300, "p_output_tokens": 60,
                                                      "p_total_tokens": 360}).execute()
                attempts.append("landed")
            except _Coded as exc:
                attempts.append(exc.code)
        return deleted

    monkeypatch.setattr(BudgetRows, "delete_call", racing_delete)
    assert cli.main(["cleanup", "--expected-host", cli_env, "--project-ref", PROJECT, "--snapshot", str(snapshot),
                     "--plan", str(plan)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert attempts == ["55P03"]  # the lock held: the late settle was refused by lock timeout, not applied
    assert summary["evidence_reconciles"] is True
    recorded = json.loads(plan.with_name("plan.evidence.json").read_text(encoding="utf-8"))["calls"][calls[1]]
    assert recorded["actual_usd"] == 0.0006 and recorded["settle_conflict"] is False  # the evidence is what was deleted
    assert _scope_count(app_db, region) == 0


def test_two_reserves_racing_on_one_scope_never_exceed_its_cap(app_db, owner, registry):
    """Two connections reserve at the same moment against a 0.10 cap, each 0.06: the database lock lets exactly one through."""
    import threading

    region = uuid4()
    registry.keys.add(region)
    setup = PgRpc(_service(app_db))
    scope = _ensure(setup, "region_preparation", region)
    barrier = threading.Barrier(2)
    outcomes = []

    def reserve_once(conn):
        rpc = PgRpc(_service(conn))
        barrier.wait()
        try:
            rpc.rpc("reserve_ai_budget", {"p_id": str(uuid4()), "p_scope_id": scope, "p_kind": "region_preparation",
                                          "p_provider": "gemini", "p_model": "gemini-test", "p_price_version": "test-price-v1",
                                          "p_amount_usd": 0.06, "p_ttl_seconds": 3600, "p_work_key": str(region)}).execute()
            outcomes.append("reserved")
        except _Coded as exc:
            outcomes.append(exc.code)

    connections = [_owner_conn(owner), _owner_conn(owner)]
    threads = [threading.Thread(target=reserve_once, args=(c,)) for c in connections]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    for c in connections:
        c.close()
    assert sorted(outcomes) == ["DL101", "reserved"]  # one reserved, the other refused as exhausted
    assert _calls_in_scope(app_db, scope) == 1


def _owner_conn(owner):
    import psycopg2

    conn = psycopg2.connect(owner.dsn)
    conn.autocommit = True
    return conn


def _calls_in_scope(conn, scope):
    with conn.cursor() as cur:
        cur.execute("select count(*) from v3.ai_cost_calls where scope_id = %s::uuid", (scope,))
        return cur.fetchone()[0]


def test_an_interrupted_run_without_a_case_end_is_cleaned_up_from_its_saved_manifest(
        app_db, owner, registry, cli_env, tmp_path, capsys):
    """The run stopped after creating one scope's rows and before any `case_end`. Its keys were saved first; cleanup works
    from the manifest alone, deletes exactly the saved keys' rows, and leaves the older rows."""
    import argparse
    import json

    run_id = "m23c-pg-interrupted"
    out = tmp_path / "runs"
    run_dir = out / run_id
    run_dir.mkdir(parents=True)
    keys = {c.name: uuid4() for c in runner.CASES}
    registry.keys.update(keys.values())
    old_video = uuid4()
    registry.keys.add(old_video)
    rpc = PgRpc(_service(app_db))
    _spend_settled(rpc, "video_preparation", old_video)  # an older row that must survive
    journal = Journal(run_dir / "journal.jsonl", run_id)

    snapshot = run_dir / "snapshot.json"
    assert cli.main(["snapshot", "--expected-host", cli_env, "--project-ref", PROJECT, "--out", str(snapshot)]) == 0
    capsys.readouterr()
    journal.write("case_start", case="sufficient", key=str(keys["sufficient"]), kind="region_preparation")
    scope = _ensure(rpc, "region_preparation", keys["sufficient"])
    # The run's own client journals this reserve, as a real run does; the run died holding the reservation.
    journaled = runner._CountingClient(rpc, [], None, journal=journal,
                                       context=lambda: {"case": "sufficient", "key": str(keys["sufficient"])})
    journaled.schema("v3").rpc("reserve_ai_budget", {
        "p_id": (call := str(uuid4())), "p_scope_id": scope, "p_kind": "region_preparation", "p_provider": "gemini",
        "p_model": "gemini-test", "p_price_version": "test-price-v1", "p_amount_usd": 0.0028, "p_ttl_seconds": 1,
        "p_work_key": str(keys["sufficient"])}).execute()
    journal.write("intent", case="sufficient", key=str(keys["sufficient"]), index=0, kind="region_preparation")
    manifest = {"run_id": run_id, "state": "interrupted", "journal": str(run_dir / "journal.jsonl"),
                "price_version": "test-price-v1", "cases": ["sufficient"], "case_keys": {"sufficient": str(keys["sufficient"])},
                "snapshot": str(snapshot), "plan": str(run_dir / "plan.json"),
                "keys": {"region_ids": [str(keys["sufficient"])], "video_ids": []}}
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    rows = run_cli.fetch_call_rows(app_db, [str(keys["sufficient"])], [str(scope)])
    run_cli.write_accounting(run_dir, run_id, manifest, journal.read(), rows)  # reconciled before any cleanup
    assert json.loads((run_dir / "accounting.json").read_text(encoding="utf-8"))["accounting"]["status"] == "interrupted"

    args = argparse.Namespace(run_id=run_id, out=str(out), expected_host=cli_env, project_ref=PROJECT)
    with pytest.raises(gate.CleanupRefused, match="still reserved"):  # the reservation may still settle: nothing is deleted
        run_cli.cmd_cleanup(args)
    assert _scope_count(app_db, keys["sufficient"]) == 1 and len(_calls(app_db, keys["sufficient"])) == 1
    time.sleep(2)  # the reservation's time runs out and the ledger expires it, charging the reservation in full
    with app_db.cursor() as cur:
        cur.execute("select v3.expire_ai_budget(100)")
    run_cli.cmd_cleanup(args)
    assert _scope_count(app_db, keys["sufficient"]) == 0 and _calls(app_db, keys["sufficient"]) == []
    assert _scope_count(app_db, old_video) == 1 and len(_calls(app_db, old_video)) == 1  # the older row is intact
    assert json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["state"] == "interrupted"  # not rewritten


def _spend_settled(rpc, kind, key):
    scope = _ensure(rpc, kind, key)
    call = str(uuid4())
    rpc.rpc("reserve_ai_budget", {"p_id": call, "p_scope_id": scope, "p_kind": kind, "p_provider": "gemini",
                                  "p_model": "gemini-test", "p_price_version": "test-price-v1", "p_amount_usd": 0.0028,
                                  "p_ttl_seconds": 3600, "p_work_key": str(key)}).execute()
    rpc.rpc("settle_ai_budget", {"p_id": call, "p_actual_usd": 0.0006, "p_http_status": 200, "p_prompt_tokens": 300,
                                 "p_output_tokens": 60, "p_total_tokens": 360}).execute()


def _rows_of(conn, keys):
    from scripts.platform.ai_cost_enforce_db import CALL_COLUMNS

    with conn.cursor() as cur:
        cur.execute(f"select {CALL_COLUMNS}, work_key::text from v3.ai_cost_calls where work_key = any(%s::uuid[])", (keys,))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def test_ledger_rows_changed_after_a_real_run_are_definite_against_its_journal(app_db, owner, registry, tmp_path):
    """Two of the reviewed reproductions on real rows: a settled call that the ledger shows as released, and a call whose
    prompt and output counts are wrong while its total is right. Each is definite and fails the reconciliation."""
    journal = Journal(tmp_path / "journal.jsonl", "m23c-pg-mutated")
    keys = {c.name: str(uuid4()) for c in runner.CASES}
    registry.keys.update(UUID(k) for k in keys.values())
    runner.run_cases(client=PgRpc(_service(app_db)), inner=httpx.MockTransport(_host()), journal=journal,
                     caps=Caps(max_requests=8, max_usd=0.05), ai_base_url=rec.BASE_URL, ai_host=rec.HOST,
                     model=rec.MODEL, prices={rec.MODEL: rec.BOUND}, provider="gemini", keys=keys)
    manifest = {"cases": [c.name for c in runner.CASES], "case_keys": keys, "price_version": rec.BOUND.price.price_version}
    all_keys = list(keys.values())
    clean = acc.account(manifest, journal.read(), _rows_of(app_db, all_keys))
    assert sorted((i["code"], i["case"]) for i in clean["issues"]) == [
        ("release_outcome_unknown", "ledger_failure"), ("reserve_failed_unknown", "ledger_failure")]

    settled = [r for r in _rows_of(app_db, all_keys) if r["state"] == "settled" and r["work_key"] == keys["sufficient"]]
    released_victim, count_victim = settled[0]["id"], settled[1]["id"]
    with owner.cursor() as cur:  # the ledger now shows a release with no zero-charge proof, and different token counts
        cur.execute("update v3.ai_cost_calls set state = 'released', charged_usd = 0, actual_usd = null, closed_at = now() "
                    "where id = %s::uuid", (released_victim,))
        cur.execute("update v3.ai_cost_calls set prompt_tokens = 10, output_tokens = total_tokens - 10 "
                    "where id = %s::uuid", (count_victim,))
    report = acc.account(manifest, journal.read(), _rows_of(app_db, all_keys))
    assert report["status"] == "failed" and report["exit_code"] == 5
    definite = [(i["code"], i["call_id"]) for i in report["issues"] if i["class"] == "definite"]
    assert ("state_mismatch", str(released_victim)) in definite
    assert ("tokens_mismatch", str(count_victim)) in definite

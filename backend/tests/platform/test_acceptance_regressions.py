"""M1 acceptance run: the four findings of the review of c4d247e, each reproduced first and then kept as a regression.

1. A task inside its own scope must not escape the run's cap.
2. Cleanup must plan from the snapshot taken BEFORE the run; a snapshot taken after it protects the run's scope.
3. Reconciliation must compare the journal's amounts and flags with the ledger rows, not only the state.
4. The acceptance runtime must consume its own queue and must not run the beat schedule.
"""
import json
from uuid import uuid4

import httpx
import pytest

from app.platform.llm import acceptance
from app.platform.llm.cost_context import current_scope_budget, ledger_scope
from app.platform.llm.cost_ledger import AIBudgetMisconfigured
from app.platform.llm.cost_recording import BudgetedTransport
from app.platform.llm.pricing import ModelBound, ModelPrice
from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform import acceptance_reconcile as rec
from scripts.platform import acceptance_run as cli
from tests.platform import test_ai_cost_recording as host_rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger
from tests.platform.test_acceptance_run import BOUND, RUN_ID, _post, _configure  # reuse the fixtures' values


@pytest.fixture(autouse=True)
def _off_after_each():
    yield
    acceptance.reset()


def _transport(ledger, host, caps):
    return BudgetedTransport(httpx.MockTransport(host), ai_host=host_rec.HOST, prices={host_rec.MODEL: BOUND},
                             ledger=lambda: ledger, provider="gemini", timeout_seconds=30, enforce=True, caps=caps)


# --- 1. a task scope must not escape the run's cap ----------------------------------------------------------------

def test_a_task_inside_its_own_scope_cannot_send_past_the_run_cap(tmp_path):
    _configure(tmp_path, cap=0.001)  # far below one request of max_tokens 2500 or of the valid one
    ledger, host = ReferenceLedger(), host_rec.FakeHost(host_rec.completion())
    transport = _transport(ledger, host, caps={"region_preparation": 10.0, "acceptance_run": 0.001})
    with ledger_scope("region_preparation", uuid4()):
        with pytest.raises(AIBudgetMisconfigured):
            _post(transport, max_tokens=2500)
    assert host.requests == []  # the guard refused before anything was sent
    assert not any(s["kind"] == "region_preparation" for s in ledger.scopes.values())


def test_a_valid_request_inside_a_task_is_charged_to_the_run_and_not_the_task(tmp_path):
    _configure(tmp_path, cap=0.5)
    ledger, host = ReferenceLedger(), host_rec.FakeHost(host_rec.completion())
    with ledger_scope("region_preparation", uuid4()) as task:
        assert current_scope_budget().kind == "acceptance_run"
        assert _post(_transport(ledger, host, caps={"region_preparation": 10.0, "acceptance_run": 0.5})).status_code == 200
    assert task.scope_id is None  # the task's own scope was never created
    assert {s["kind"] for s in ledger.scopes.values()} == {"acceptance_run"}


# --- 2. cleanup plans from the pre-run snapshot ---------------------------------------------------------------------

def _state_with_run_scope(run_key):
    scope_id = str(uuid4())
    return {"scopes": {scope_id: {"kind": "acceptance_run", "scope_key": run_key, "cap_usd": 0.33}}}


def test_a_snapshot_taken_after_the_run_protects_the_run_scope_so_nothing_is_planned():
    """The reproduction: the planner skips scopes present in the snapshot, so an after-run snapshot plans nothing."""
    run_key = RUN_ID
    after_run = _state_with_run_scope(run_key)
    plan = gate.plan_trial_budget(after_run, after_run, trial_keys={run_key: "acceptance_run"}, read_calls=lambda ids: [])
    assert plan["scopes"] == {}


def test_a_pre_run_snapshot_plans_the_run_scope_for_cleanup():
    run_key = RUN_ID
    current = _state_with_run_scope(run_key)
    plan = gate.plan_trial_budget({"scopes": {}}, current, trial_keys={run_key: "acceptance_run"},
                                  read_calls=lambda ids: [])
    assert list(plan["scopes"].values())[0]["kind"] == "acceptance_run"


def test_cleanup_refuses_without_a_pre_run_snapshot(tmp_path):
    run = tmp_path / RUN_ID
    run.mkdir()
    (run / "accounting.json").write_text(json.dumps({"status": "completed", "counts": {"definite": 0}}))
    args = type("A", (), dict(run_id=RUN_ID, out=str(tmp_path), expected_host="h", project_ref="p", accept_unclear=False))
    with pytest.raises(SystemExit, match="pre-run snapshot"):
        cli.cmd_cleanup(args)


# --- 3. reconciliation compares amounts and flags ------------------------------------------------------------------

RUN = RUN_ID
CALL = str(uuid4())


def _events(journal_reserved=0.00855, journal_actual=0.00855):
    return [
        {"run_id": RUN, "event": "reserved", "call_id": CALL, "amount_usd": journal_reserved},
        {"run_id": RUN, "event": "sent", "call_id": CALL},
        {"run_id": RUN, "event": "answer", "call_id": CALL, "status": 200},
        {"run_id": RUN, "event": "settle", "call_id": CALL, "state": "settled", "actual_usd": journal_actual},
    ]


def _row(**overrides):
    row = {"id": CALL, "kind": "acceptance_run", "state": "settled", "reserved_usd": 0.00855, "charged_usd": 0.00855,
           "actual_usd": 0.00855, "bound_violation": False, "settle_conflict": False, "late_actual_usd": None}
    row.update(overrides)
    return row


def _codes(report):
    return {i["code"] for i in report["issues"] if i["class"] == rec.DEFINITE}


def test_the_reproduction_journal_0_00855_and_ledger_0_1_is_failed_not_completed():
    report = rec.reconcile(run_id=RUN, cap_usd=0.33, events=_events(), rows=[_row(actual_usd=0.1, charged_usd=0.1)])
    assert report["status"] == "failed"
    assert "actual_mismatch" in _codes(report)


def test_a_bound_violation_or_a_settle_conflict_is_definite():
    assert "overrun" in _codes(rec.reconcile(run_id=RUN, cap_usd=0.33, events=_events(), rows=[_row(bound_violation=True)]))
    assert "settle_conflict" in _codes(rec.reconcile(run_id=RUN, cap_usd=0.33, events=_events(), rows=[_row(settle_conflict=True)]))


def test_a_reservation_amount_that_differs_from_the_journal_is_definite():
    report = rec.reconcile(run_id=RUN, cap_usd=0.33, events=_events(journal_reserved=0.001), rows=[_row()])
    assert "reserved_amount_mismatch" in _codes(report)


def test_a_clean_settle_still_completes():
    report = rec.reconcile(run_id=RUN, cap_usd=0.33, events=_events(), rows=[_row()])
    assert report["status"] == "completed"


# --- 4. the acceptance runtime has its own queue and no beat schedule -----------------------------------------------

def test_the_acceptance_runtime_consumes_its_own_queue_and_runs_no_beat_schedule(tmp_path):
    from app.platform.celery import celery_app

    celery_app.conf.beat_schedule = {"reconcile-content-work-intents": {"task": "x", "schedule": 60.0}}
    celery_app.conf.task_default_queue = "celery"
    _configure(tmp_path)
    assert celery_app.conf.task_default_queue == f"acceptance-{RUN_ID}"
    assert dict(celery_app.conf.beat_schedule) == {}
    acceptance.reset()
    assert celery_app.conf.task_default_queue == "celery"
    assert dict(celery_app.conf.beat_schedule) != {}  # the shared beat schedule comes back when the run is off

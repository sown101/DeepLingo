"""M1 acceptance reconciliation, offline: the run's journal against its scope's ledger rows. Pure logic, synthetic data."""
from uuid import uuid4

from scripts.platform import acceptance_reconcile as rec

RUN = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"
CAP = 0.33


def _chain(call_id, *, state="settled", actual=0.00855, send="answer"):
    events = [{"run_id": RUN, "event": "reserved", "call_id": call_id, "amount_usd": 0.00855},
              {"run_id": RUN, "event": "sent", "call_id": call_id}]
    if send == "answer":
        events.append({"run_id": RUN, "event": "answer", "call_id": call_id, "status": 200})
    elif send == "send_error":
        events.append({"run_id": RUN, "event": "send_error", "call_id": call_id, "error": "ConnectError"})
    if state is not None:
        events.append({"run_id": RUN, "event": "settle", "call_id": call_id, "state": state, "actual_usd": actual})
    return events


def _row(call_id, *, state="settled", actual=0.00855, charged=None, reserved=0.00855):
    return {"id": call_id, "kind": "acceptance_run", "state": state, "reserved_usd": reserved,
            "charged_usd": charged if charged is not None else (actual if state == "settled" else 0.0),
            "actual_usd": actual if state == "settled" else None}


def test_a_clean_run_is_completed_with_known_totals():
    call = str(uuid4())
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=_chain(call), rows=[_row(call)])
    assert report["status"] == "completed" and report["exit_code"] == 0 and report["issues"] == []
    assert report["totals"]["actual_total_usd"] == 0.00855


def test_an_unknown_send_outcome_is_unclear_and_its_reservation_is_charged():
    call = str(uuid4())
    events = [e for e in _chain(call, send="none", state=None)]
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=events, rows=[_row(call, state="reserved")])
    codes = {i["code"] for i in report["issues"]}
    assert "send_outcome_unknown" in codes and "open_reservation" in codes
    assert report["status"] == "needs_reconciliation" and report["exit_code"] == 3
    assert report["totals"]["actual_total_usd"] is None  # unknown stays null


def test_a_settled_row_without_its_settle_in_the_journal_is_definite():
    call = str(uuid4())
    events = _chain(call, state=None)
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=events, rows=[_row(call)])
    assert "settled_without_settle" in {i["code"] for i in report["issues"]}
    assert report["status"] == "failed" and report["exit_code"] == 5


def test_a_ledger_row_the_journal_never_reserved_is_definite():
    stray = str(uuid4())
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=[], rows=[_row(stray)])
    assert "row_without_journal" in {i["code"] for i in report["issues"]}
    assert report["status"] == "failed"


def test_a_send_with_no_journaled_reservation_is_definite():
    call = str(uuid4())
    events = [{"run_id": RUN, "event": "sent", "call_id": call}]
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=events, rows=[])
    assert "sent_without_reservation" in {i["code"] for i in report["issues"]}


def test_a_journaled_reservation_missing_from_the_ledger_is_definite():
    call = str(uuid4())
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=_chain(call), rows=[])
    assert "journal_without_row" in {i["code"] for i in report["issues"]}


def test_holding_more_than_the_cap_is_definite():
    calls = [str(uuid4()) for _ in range(3)]
    events = [e for c in calls for e in _chain(c)]
    rows = [_row(c, actual=0.2, charged=0.2) for c in calls]  # 0.6 USD held against a 0.33 cap
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=events, rows=rows)
    assert "cap_exceeded" in {i["code"] for i in report["issues"]} and report["status"] == "failed"


def test_a_row_of_another_kind_in_the_scope_is_definite():
    call = str(uuid4())
    row = _row(call)
    row["kind"] = "region_preparation"
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=_chain(call), rows=[row])
    assert "row_kind" in {i["code"] for i in report["issues"]}


def test_a_journal_line_of_another_run_is_definite():
    call = str(uuid4())
    events = _chain(call)
    events[0] = dict(events[0], run_id="00000000-0000-4000-8000-000000000000")
    report = rec.reconcile(run_id=RUN, cap_usd=CAP, events=events, rows=[_row(call)])
    assert "foreign_event" in {i["code"] for i in report["issues"]}

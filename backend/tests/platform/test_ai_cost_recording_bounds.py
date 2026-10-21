"""M2.3b (review fixes): the ledger time budget counts only ledger waiting, and in-flight ledger RPCs are capped.

Fake AI host and reference ledger only; no model is called and no database is touched.
"""
import threading
import time
from uuid import uuid4

import pytest

from app.platform.llm import cost_recording
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger, reservation


def _ledger_threads():
    return [t for t in threading.enumerate() if t.name.startswith("ai-cost-")]


def _take_all_slots():
    return [cost_recording._LEDGER_SLOTS.acquire(blocking=False) for _ in range(cost_recording.LEDGER_MAX_IN_FLIGHT)]


def _give_back(acquired):
    for ok in acquired:
        if ok:
            cost_recording._LEDGER_SLOTS.release()


def test_a_slow_ai_answer_is_not_charged_to_the_ledger_budget_and_is_still_settled(monkeypatch):
    # The AI takes 0.3 s against a 0.2 s ledger budget. Only the ledger's own waiting is charged, so the settle lands.
    monkeypatch.setattr(cost_recording, "LEDGER_CALL_SECONDS", 1.0)
    monkeypatch.setattr(cost_recording, "LEDGER_ATTEMPT_SECONDS", 0.2)

    def slow_completion():
        time.sleep(0.3)
        return rec.completion()

    ledger = ReferenceLedger()
    host = rec.FakeHost(slow_completion)
    with rec.ledger_scope("region_preparation", rec.REGION):
        answer = rec.ask(rec.client(rec.recorder(host, ledger)))
    assert answer.choices
    (call,) = rec.rows(ledger)
    assert call["state"] == "settled"
    assert call["actual"] == pytest.approx(rec.COST) and call["charged"] == pytest.approx(rec.COST)
    assert [op for op, _ in ledger.calls_made] == ["reserve", "settle"]


def test_a_hung_database_across_many_attempts_keeps_threads_and_slots_bounded(monkeypatch, caplog):
    monkeypatch.setattr(cost_recording, "LEDGER_CALL_SECONDS", 0.05)
    monkeypatch.setattr(cost_recording, "LEDGER_ATTEMPT_SECONDS", 1.0)
    release = threading.Event()

    class Hung(ReferenceLedger):
        def reserve(self, r):
            release.wait(10)
            return super().reserve(r)

        def settle(self, call_id, s):
            release.wait(10)
            return super().settle(call_id, s)

    host = rec.FakeHost(rec.completion())
    c = rec.client(rec.recorder(host, Hung()))
    peak = 0
    try:
        with rec.ledger_scope("region_preparation", rec.REGION):
            for _ in range(20):
                assert rec.ask(c).choices  # every request still completes, with or without the ledger
                peak = max(peak, len(_ledger_threads()))
    finally:
        release.set()
    assert len(host.requests) == 20
    assert peak <= cost_recording.LEDGER_MAX_IN_FLIGHT, f"{peak} ledger threads alive at once"
    assert "ai_cost_ledger_busy" in caplog.text  # the skipped calls say so

    for thread in _ledger_threads():
        thread.join(5)
    assert _ledger_threads() == []
    acquired = _take_all_slots()  # every slot came back once the RPCs returned
    try:
        assert all(acquired)
    finally:
        _give_back(acquired)


def test_a_busy_ledger_is_skipped_without_starting_a_thread():
    held = _take_all_slots()
    try:
        assert all(held)
        ledger = ReferenceLedger()
        bounded = cost_recording._BoundedLedger(ledger, per_call=1.0, total=4.0)
        before = threading.active_count()
        with pytest.raises(cost_recording.LedgerOutcomeUnknown):
            bounded.reserve(reservation(None, uuid4()))
        assert ledger.calls_made == [] and threading.active_count() == before
    finally:
        _give_back(held)


def test_a_ledger_call_whose_thread_cannot_start_gives_its_slot_back(monkeypatch):
    def fail_start(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", fail_start)
    bounded = cost_recording._BoundedLedger(ReferenceLedger(), per_call=1.0, total=4.0)
    with pytest.raises(RuntimeError):
        bounded.release(uuid4())
    monkeypatch.undo()
    acquired = _take_all_slots()
    try:
        assert all(acquired)
    finally:
        _give_back(acquired)

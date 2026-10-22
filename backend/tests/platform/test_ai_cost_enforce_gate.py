"""M2.3c enforce gate, offline: a sufficient budget at the 0.10 USD caps reserves, sends and settles inside its own scope;
a budget below the first request's worst case sends nothing; the trial's budget cleanup saves evidence before any delete,
proves identity, and keeps everything that existed before. No model, no database: the in-memory reference ledger and
the fake host from the enforcement tests. Ledger failures, mid-run stops and unknown outcomes are covered by
test_ai_cost_enforcement.py and are referenced from the runbook, not repeated here.
"""
import json
from uuid import uuid4

import openai
import pytest

from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import AIBudgetExhausted
from scripts.platform import ai_cost_enforce_gate as gate
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_enforcement import CAPS, budgeted_ask, enforcer, refused
from tests.platform.test_ai_cost_ledger import ReferenceLedger

KINDS = ["region_preparation", "video_preparation"]


def _reconciliation_rows(ledger):
    return [
        {"id": str(c["id"]), "state": c["state"], "charged_usd": c["charged"], "actual_usd": c.get("actual"),
         "bound_violation": c.get("violation", False), "settle_conflict": c.get("conflict", False)}
        for c in ledger.calls.values()
    ]


# --- a sufficient budget at the cap: reserve -> send -> settle, inside the task's own scope ---------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_a_sufficient_budget_at_the_cap_reserves_sends_and_settles_each_call_in_its_own_scope(kind):
    ledger = ReferenceLedger()
    events = []
    reserve_inner, settle_inner = ledger.reserve, ledger.settle
    ledger.reserve = lambda r: (events.append("reserve"), reserve_inner(r))[1]
    ledger.settle = lambda cid, s: (events.append("settle"), settle_inner(cid, s))[1]
    host = rec.FakeHost(rec.completion())

    def send(request):
        events.append("send")
        return host(request)

    c = rec.client(enforcer(send, ledger, caps=CAPS))
    key = uuid4()
    with ledger_scope(kind, key) as budget:
        for _ in range(3):
            assert budgeted_ask(c).choices
    assert budget.stop is None
    assert len(host.requests) == 3
    assert events == ["reserve", "send", "settle"] * 3  # nothing is sent before its reservation is confirmed

    (scope,) = ledger.scopes.values()  # one scope, created for this task's key, at the 0.10 cap
    assert scope["kind"] == kind and str(scope["scope_key"]) == str(key) and scope["cap"] == 0.10
    calls = list(ledger.calls.values())
    assert len(calls) == 3 and all(call["scope_id"] == scope["id"] for call in calls)
    assert all(str(call["work_key"]) == str(key) for call in calls)
    assert gate.scope_reconciles(_reconciliation_rows(ledger)) == []
    used = sum(call["charged"] for call in calls)
    assert used == pytest.approx(sum(call["actual"] for call in calls)) and used <= scope["cap"]


# --- a budget below the first request's worst case: nothing is sent --------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_a_budget_below_the_first_requests_worst_case_sends_nothing(kind):
    ledger = ReferenceLedger()
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ledger, caps={"region_preparation": 0.001, "video_preparation": 0.001}))
    with ledger_scope(kind, uuid4()) as budget:
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetExhausted)(info)
    assert host.requests == [] and budget.stop == "exhausted"
    assert ledger.calls == {}  # no reservation was stored, so there is nothing to settle or charge


# --- cleanup of the trial's budget: identity, evidence first, old rows kept -------------------------------------------

class BudgetDb:
    """The budget rows of one trial and of the rows that existed before it. Deletes refuse a scope that still has calls,
    as the foreign key does. `events` records the order of evidence saves and deletes."""

    def __init__(self, events):
        self.scopes, self.calls, self.events = {}, {}, events
        self.delete_scope_faults = 0

    def add_scope(self, sid, kind, key):
        self.scopes[sid] = {"kind": kind, "scope_key": key}

    def add_call(self, cid, sid, work_key):
        self.calls[cid] = {"scope_id": sid, "work_key": work_key}

    def state(self):
        return {"scopes": {k: dict(v) for k, v in self.scopes.items()}}

    def read_calls(self, sid):
        return [{"id": cid, "work_key": v["work_key"]} for cid, v in self.calls.items() if v["scope_id"] == sid]

    def delete_calls(self, sid):
        self.events.append(("delete_calls", sid))
        gone = [cid for cid, v in self.calls.items() if v["scope_id"] == sid]
        for cid in gone:
            del self.calls[cid]
        return len(gone)

    def delete_scope(self, sid):
        self.events.append(("delete_scope", sid))
        if self.delete_scope_faults:
            self.delete_scope_faults -= 1
            raise OSError("connection reset")
        if any(v["scope_id"] == sid for v in self.calls.values()):
            raise OSError("foreign key: calls still reference the scope")
        del self.scopes[sid]
        return 1


class Evidence:
    """Saved records by scope. `fail` makes every save raise, as a full disk would."""

    def __init__(self, events, fail=False):
        self.records, self.events, self.fail, self.puts = {}, events, fail, 0

    def get(self, sid):
        return self.records.get(sid)

    def put(self, sid, record):
        self.events.append(("evidence", sid))
        if self.fail:
            raise OSError("disk full")
        self.puts += 1
        self.records[sid] = json.loads(json.dumps(record, default=str))


def _trial(events, *, evidence_fail=False):
    """Before the run: one older scope for another video, with a call. The trial then adds its region scope (two calls)."""
    db = BudgetDb(events)
    old_scope, old_video = str(uuid4()), str(uuid4())
    db.add_scope(old_scope, "video_preparation", old_video)
    db.add_call("C-old", old_scope, old_video)
    snapshot = db.state()
    region, trial_scope = str(uuid4()), str(uuid4())
    db.add_scope(trial_scope, "region_preparation", region)
    db.add_call("C-1", trial_scope, region)
    db.add_call("C-2", trial_scope, region)
    keys = {region}
    return db, snapshot, keys, trial_scope, Evidence(events, fail=evidence_fail)


def _cleanup(db, snapshot, keys, evidence):
    return gate.cleanup_trial_budget(
        snapshot=snapshot, current=db.state(), trial_keys=keys, read_calls=db.read_calls,
        delete_calls=db.delete_calls, delete_scope=db.delete_scope, read_state=db.state, evidence=evidence,
    )


def test_the_trials_scope_and_calls_are_saved_before_anything_is_deleted():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events)
    summary = _cleanup(db, snapshot, keys, evidence)
    first_delete = next(i for i, e in enumerate(events) if e[0] == "delete_calls")
    assert events.index(("evidence", trial_scope)) < first_delete
    assert evidence.records[trial_scope]["calls"] and {c["id"] for c in evidence.records[trial_scope]["calls"]} == {"C-1", "C-2"}
    assert summary["scopes_removed"] == [trial_scope] and summary["calls_removed"] == 2 and summary["snapshot_intact"]
    assert trial_scope not in db.scopes and "C-1" not in db.calls and "C-2" not in db.calls
    assert "C-old" in db.calls and len(db.scopes) == 1  # the older scope and its call are untouched


def test_an_evidence_save_that_fails_deletes_nothing():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events, evidence_fail=True)
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, evidence)
    assert not any(e[0] in ("delete_calls", "delete_scope") for e in events)
    assert trial_scope in db.scopes and {"C-1", "C-2", "C-old"} <= set(db.calls)


def test_a_new_scope_that_is_not_the_trials_refuses_everything():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events)
    other = str(uuid4())
    db.add_scope(str(uuid4()), "region_preparation", other)  # another party's region scope, created after the snapshot
    with pytest.raises(gate.CleanupRefused, match="is not this trial's"):
        _cleanup(db, snapshot, keys, evidence)
    assert events == [] and trial_scope in db.scopes and {"C-1", "C-2", "C-old"} <= set(db.calls)


def test_a_call_under_the_trials_scope_for_another_key_refuses_everything():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events)
    db.add_call("C-foreign", trial_scope, str(uuid4()))  # the call names another region under the trial's scope
    with pytest.raises(gate.CleanupRefused, match="not this trial's"):
        _cleanup(db, snapshot, keys, evidence)
    assert not any(e[0] in ("delete_calls", "delete_scope") for e in events) and "C-foreign" in db.calls


def test_a_rerun_after_a_failed_scope_delete_finishes_from_the_saved_evidence():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events)
    db.delete_scope_faults = 1  # the calls are gone, then the scope delete fails
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, evidence)
    assert trial_scope in db.scopes and "C-1" not in db.calls and evidence.puts == 1

    summary = _cleanup(db, snapshot, keys, evidence)  # the rerun does not re-read the deleted calls to prove them
    assert summary["scopes_removed"] == [trial_scope] and summary["calls_removed"] == 0
    assert evidence.puts == 1  # the evidence was not overwritten after the deletes began
    assert {c["id"] for c in evidence.records[trial_scope]["calls"]} == {"C-1", "C-2"}
    assert "C-old" in db.calls and len(db.scopes) == 1


def test_a_call_that_appears_after_the_evidence_was_saved_refuses_the_rerun():
    events = []
    db, snapshot, keys, trial_scope, evidence = _trial(events)
    db.delete_scope_faults = 1
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, evidence)
    db.add_call("C-late", trial_scope, next(iter(keys)))  # written by a late worker after the first pass
    with pytest.raises(gate.CleanupRefused, match="appeared after the evidence was saved"):
        _cleanup(db, snapshot, keys, evidence)
    assert "C-late" in db.calls and trial_scope in db.scopes and "C-old" in db.calls


def test_scope_reconciliation_names_each_unsettled_or_mismatched_call():
    rows = [
        {"id": "a", "state": "settled", "charged_usd": 0.0028, "actual_usd": 0.0028},
        {"id": "b", "state": "reserved", "charged_usd": 0.0, "actual_usd": None},
        {"id": "c", "state": "settled", "charged_usd": 0.0028, "actual_usd": 0.0006},
        {"id": "d", "state": "settled", "charged_usd": 0.0028, "actual_usd": 0.0006, "bound_violation": True},
    ]
    problems = gate.scope_reconciles(rows)  # d both mis-charges its cost and overruns its bound: two problems
    assert len(problems) == 4
    assert "b is reserved" in problems[0] and "c charged" in problems[1]
    assert "d charged" in problems[2] and "d has a bound" in problems[3]

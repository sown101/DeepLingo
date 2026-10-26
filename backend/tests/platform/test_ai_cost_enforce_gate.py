"""M2.3c enforce gate, offline: a sufficient budget at the 0.10 USD caps reserves, sends and settles inside its own scope;
a budget below the first request's worst case sends nothing; and the trial's budget cleanup. The cleanup tests cover the
findings of the reviews of ed80a81 and 0506138: an unsaved call deleted, a rerun that adopts a new scope, a kind that
does not match its key, a plan made while a call is reserved, and evidence that is too thin to reconcile. No model, no
database: the in-memory reference ledger, the fake host from the enforcement tests, and an in-memory budget database.
"""
import json
import tempfile
from pathlib import Path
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


# --- cleanup of the trial's budget ---------------------------------------------------------------------------------

def _row(cid, scope_id, work_key, state="settled", cost=0.0006, **extra):
    """A call row as the adapter reads it: the full cost row, money as float."""
    settled = state == "settled"
    row = {"id": cid, "scope_id": scope_id, "work_key": work_key, "state": state, "kind": "region_preparation",
           "provider": "gemini", "model": "gemini-test", "price_version": "test-price-v1", "reserved_usd": 0.0028,
           "charged_usd": cost if settled else 0.0, "actual_usd": cost if settled else None, "late_actual_usd": None,
           "bound_violation": False, "settle_conflict": False, "http_status": 200 if settled else None,
           "prompt_tokens": 300, "output_tokens": 60, "total_tokens": 360,
           "requested_at": "2026-10-22T10:00:00+00:00", "expires_at": "2026-10-22T11:00:00+00:00",
           "closed_at": "2026-10-22T10:00:01+00:00" if settled else None}
    row.update(extra)
    return row


class BudgetDb:
    """Budget rows of the trial and of what existed before it. A scope with calls cannot be deleted (the foreign key
    restricts it). `on_delete_call` runs just before a call is deleted; tests use it to make a concurrent write."""

    def __init__(self, events):
        self.scopes, self.calls, self.events = {}, {}, events
        self.delete_scope_faults = 0
        self.on_delete_call = None

    def add_scope(self, sid, kind, key, cap=0.10):
        self.scopes[sid] = {"kind": kind, "scope_key": key, "cap_usd": cap, "locked_at": None, "lock_reason": None}

    def add_call(self, cid, sid, work_key, state="settled", cost=0.0006, **extra):
        self.calls[cid] = _row(cid, sid, work_key, state=state, cost=cost, **extra)

    def state(self):
        return {"scopes": {k: dict(v) for k, v in self.scopes.items()}}

    def read_calls(self, sid):
        return [dict(v) for v in self.calls.values() if v["scope_id"] == sid]

    def delete_call(self, sid, cid):
        self.events.append(("delete_call", cid))
        if self.on_delete_call:
            self.on_delete_call()
        if cid in self.calls and self.calls[cid]["scope_id"] == sid:
            del self.calls[cid]
            return 1
        return 0

    def delete_scope(self, sid):
        self.events.append(("delete_scope", sid))
        if self.delete_scope_faults:
            self.delete_scope_faults -= 1
            raise OSError("connection reset")
        if any(v["scope_id"] == sid for v in self.calls.values()):
            raise OSError("foreign key: calls still reference the scope")
        del self.scopes[sid]
        return 1


class PlanStore:
    """The identity and the evidence in memory. `fail_plan` and `fail_evidence` make the saves raise, as a full disk
    would. Evidence merges, as the file store does."""

    def __init__(self, events, *, fail_plan=False, fail_evidence=False):
        self.plan, self.evidence = None, {"scopes": {}, "calls": {}}
        self.events, self.fail_plan, self.fail_evidence = events, fail_plan, fail_evidence
        self.saves = 0
        self.after_evidence = None  # a test hook: runs right after the evidence is saved

    def load(self):
        return None if self.plan is None else json.loads(json.dumps(self.plan, default=str))

    def save(self, plan):
        self.events.append(("save",))
        if self.fail_plan:
            raise OSError("disk full")
        self.saves += 1
        self.plan = json.loads(json.dumps(plan, default=str))

    def record_evidence(self, scopes, calls):
        self.events.append(("evidence",))
        if self.fail_evidence:
            raise OSError("disk full")
        self.evidence["scopes"].update(json.loads(json.dumps(scopes, default=str)))
        self.evidence["calls"].update(json.loads(json.dumps(calls, default=str)))
        if self.after_evidence:
            self.after_evidence()

    def load_evidence(self):
        return json.loads(json.dumps(self.evidence, default=str))


def _trial(events, **store_faults):
    """Before the run: one older video scope with a call. The trial then adds its region scope with two settled calls."""
    db = BudgetDb(events)
    old_scope, old_video = str(uuid4()), str(uuid4())
    db.add_scope(old_scope, "video_preparation", old_video)
    db.add_call("C-old", old_scope, old_video)
    snapshot = db.state()
    region, trial_scope = str(uuid4()), str(uuid4())
    db.add_scope(trial_scope, "region_preparation", region)
    db.add_call("C-1", trial_scope, region)
    db.add_call("C-2", trial_scope, region)
    keys = {region: "region_preparation"}
    return db, snapshot, keys, trial_scope, PlanStore(events, **store_faults)


def _cleanup(db, snapshot, keys, store):
    return gate.cleanup_trial_budget(
        snapshot=snapshot, current=db.state(), trial_keys=keys, store=store, read_calls=db.read_calls,
        read_state=db.state, delete_call=db.delete_call, delete_scope=db.delete_scope,
    )


def _deleted(events):
    return [e for e in events if e[0] in ("delete_call", "delete_scope")]


def test_the_plan_is_saved_before_anything_is_deleted_and_the_evidence_is_complete():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    summary = _cleanup(db, snapshot, keys, store)
    assert events.index(("save",)) < events.index(("evidence",)) < events.index(_deleted(events)[0])
    assert store.saves == 1
    assert set(store.plan["scopes"][trial_scope]) == {"kind", "scope_key", "call_ids"}  # identity only
    evidence = store.load_evidence()
    assert {c["id"] for c in evidence["calls"].values()} == {"C-1", "C-2"}
    first = evidence["calls"]["C-1"]
    assert first["charged_usd"] == first["actual_usd"] == 0.0006 and first["model"] == "gemini-test"
    assert evidence["scopes"][trial_scope]["cap_usd"] == 0.10
    assert summary["scopes_removed"] == [trial_scope] and summary["calls_removed"] == 2 and summary["snapshot_intact"]
    assert summary["evidence_reconciles"] is True
    assert trial_scope not in db.scopes and "C-1" not in db.calls and "C-2" not in db.calls
    assert "C-old" in db.calls and len(db.scopes) == 1  # the older scope and its call are untouched


def test_a_plan_save_that_fails_deletes_nothing():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events, fail_plan=True)
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == [] and trial_scope in db.scopes and {"C-1", "C-2", "C-old"} <= set(db.calls)


def test_an_evidence_save_that_fails_deletes_nothing():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events, fail_evidence=True)
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == [] and trial_scope in db.scopes and {"C-1", "C-2", "C-old"} <= set(db.calls)


def test_a_new_scope_that_is_not_the_trials_refuses_everything():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.add_scope(str(uuid4()), "region_preparation", str(uuid4()))  # another party's region, after the snapshot
    with pytest.raises(gate.CleanupRefused, match="is not this trial's"):
        _cleanup(db, snapshot, keys, store)
    assert events == [] and trial_scope in db.scopes and {"C-1", "C-2", "C-old"} <= set(db.calls)


def test_a_call_under_the_trials_scope_that_names_another_key_refuses_everything():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.add_call("C-foreign", trial_scope, str(uuid4()))
    with pytest.raises(gate.CleanupRefused, match="name another key"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == [] and "C-foreign" in db.calls


def test_a_video_scope_carrying_the_trials_region_key_is_refused_as_not_the_trials():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    mismatched = str(uuid4())
    db.add_scope(mismatched, "video_preparation", next(iter(keys)))
    with pytest.raises(gate.CleanupRefused, match="its key is not that kind's"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == [] and mismatched in db.scopes


def test_a_call_written_during_the_delete_is_kept_and_the_scope_stays():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    region = next(iter(keys))
    db.on_delete_call = lambda: (db.add_call("C-late", trial_scope, region), setattr(db, "on_delete_call", None))
    with pytest.raises(gate.CleanupRefused, match="during the delete"):
        _cleanup(db, snapshot, keys, store)
    assert "C-late" in db.calls and trial_scope in db.scopes
    assert not any(e == ("delete_scope", trial_scope) for e in events)
    assert "C-old" in db.calls


def test_a_call_written_after_the_plan_stops_the_rerun_before_any_delete():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.delete_scope_faults = 1
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, store)
    db.add_call("C-late", trial_scope, next(iter(keys)))
    before = list(events)
    with pytest.raises(gate.CleanupRefused, match="not in the saved identity before the delete"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == _deleted(before)  # the rerun deleted nothing
    assert "C-late" in db.calls and trial_scope in db.scopes and "C-old" in db.calls


def test_a_rerun_after_a_completed_cleanup_does_not_adopt_a_new_scope_with_the_same_key():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    _cleanup(db, snapshot, keys, store)
    region = next(iter(keys))
    same_kind_and_key = str(uuid4())
    db.add_scope(same_kind_and_key, "region_preparation", region)
    db.add_call("C-other", same_kind_and_key, region)
    before = list(events)
    with pytest.raises(gate.CleanupRefused, match="appeared after the identity was saved"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == _deleted(before)
    assert same_kind_and_key in db.scopes and "C-other" in db.calls


def test_a_plan_made_while_a_call_is_reserved_waits_for_its_settle_then_keeps_the_evidence_true():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.calls["C-2"] = _row("C-2", trial_scope, next(iter(keys)), state="reserved")  # planned while still reserved
    plan_now = gate.plan_trial_budget(snapshot, db.state(), trial_keys=keys, read_calls=db.read_calls)
    store.save(plan_now)  # the identity is saved with the reserved call in it
    with pytest.raises(gate.CleanupRefused, match="still reserved"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == [] and store.load_evidence()["calls"] == {}  # nothing deleted, no evidence yet

    db.calls["C-2"].update(state="settled", charged_usd=0.0006, actual_usd=0.0006, http_status=200,
                           closed_at="2026-10-22T10:00:02+00:00")  # the settle lands
    summary = _cleanup(db, snapshot, keys, store)
    evidence = store.load_evidence()["calls"]
    assert summary["calls_removed"] == 2 and "C-2" not in db.calls
    assert evidence["C-2"]["state"] == "settled" and evidence["C-2"]["charged_usd"] == evidence["C-2"]["actual_usd"] == 0.0006
    assert gate.evidence_reconciles(store.plan, store.load_evidence()) == []  # the numbers survive the cleanup


def test_a_bound_overrun_is_recorded_and_cleaned_up_but_fails_the_enforce_verdict():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.calls["C-2"]["bound_violation"] = True  # the cost overran its reservation
    summary = _cleanup(db, snapshot, keys, store)  # the rows are cleaned: the overrun is evidence, not a reason to keep them
    assert summary["calls_removed"] == 2
    assert store.load_evidence()["calls"]["C-2"]["bound_violation"] is True
    assert any("C-2 has a bound violation" in p for p in summary["enforce_verdict_problems"])


def test_a_settle_conflict_present_at_capture_refuses_the_cleanup_before_any_delete():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.calls["C-2"]["settle_conflict"] = True  # the cost of C-2 cannot be proven
    with pytest.raises(gate.CleanupRefused, match="settle conflict"):
        _cleanup(db, snapshot, keys, store)
    assert _deleted(events) == []


def test_a_row_settled_after_its_evidence_was_saved_is_kept_and_the_cleanup_stops():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)

    def settle_again_after_capture():
        db.calls["C-2"].update(actual_usd=0.0009, charged_usd=0.0009, settle_conflict=True)

    store.after_evidence = settle_again_after_capture  # a settle lands between the evidence and the delete
    with pytest.raises(gate.CleanupRefused, match="changed after its evidence was saved"):
        _cleanup(db, snapshot, keys, store)
    assert "C-2" in db.calls and db.calls["C-2"]["settle_conflict"] is True  # the changed row is kept
    assert trial_scope in db.scopes


def test_terminal_states_are_cleaned_by_their_own_rule_and_each_fails_only_the_verdict():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    region = next(iter(keys))
    db.add_call("C-null", trial_scope, region, state="settled", cost=0.0028, actual_usd=None)  # cost unknown, charged in full
    db.calls["C-null"].update(charged_usd=0.0028)
    db.add_call("C-rel", trial_scope, region, state="released", cost=0.0, charged_usd=0.0, actual_usd=None)
    db.add_call("C-exp", trial_scope, region, state="expired", cost=0.0, charged_usd=0.0028, actual_usd=None)
    summary = _cleanup(db, snapshot, keys, store)  # no TypeError, no refusal: each state is provable
    assert summary["calls_removed"] == 5 and summary["evidence_reconciles"] is True
    assert not any(c.startswith("C-") and c != "C-old" for c in db.calls)
    problems = summary["enforce_verdict_problems"]
    assert any("C-null settled with an unknown cost" in p for p in problems)
    assert any("C-rel is released" in p for p in problems) and any("C-exp is expired" in p for p in problems)
    assert gate.call_consistent(_row_for_state("released", 0.0, 0.0)) == []
    assert gate.call_consistent(_row_for_state("expired", 0.0028, 0.0)) == []
    assert gate.call_consistent(_row_for_state("reserved", 0.0, None)) == ["call x is still reserved"]


def _row_for_state(state, charged, actual):
    return {"id": "x", "state": state, "reserved_usd": 0.0028, "charged_usd": charged, "actual_usd": actual,
            "settle_conflict": False}


def test_a_rerun_after_a_failed_scope_delete_finishes_from_the_saved_plan_and_keeps_the_evidence():
    events = []
    db, snapshot, keys, trial_scope, store = _trial(events)
    db.delete_scope_faults = 1
    with pytest.raises(OSError):
        _cleanup(db, snapshot, keys, store)
    assert trial_scope in db.scopes and "C-1" not in db.calls and store.saves == 1

    summary = _cleanup(db, snapshot, keys, store)
    assert summary["scopes_removed"] == [trial_scope] and summary["calls_removed"] == 0
    assert store.saves == 1  # the identity was not saved again after the deletes began
    assert {c["id"] for c in store.load_evidence()["calls"].values()} == {"C-1", "C-2"}
    assert "C-old" in db.calls and len(db.scopes) == 1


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


def test_evidence_inside_the_repository_is_refused_before_anything_is_written():
    from scripts.platform import smoke_ai_cost_enforce_cleanup as cli

    with pytest.raises(SystemExit, match="outside the repository"):
        cli.outside_repository(str(cli.REPO_ROOT / "scratch" / "plan.json"))
    outside = Path(tempfile.gettempdir()) / "plan.json"  # a path outside the repository is accepted
    assert cli.outside_repository(str(outside)) == outside.resolve()


def test_the_two_channels_must_name_the_same_supabase_project():
    from scripts.platform import ai_cost_enforce_db as db

    ref = "sqlcckgdfxyrepqawahn"
    url = f"https://{ref}.supabase.co"
    assert db.url_project_ref(url) == ref
    assert db.dsn_project_ref(f"host=db.{ref}.supabase.co port=5432 dbname=postgres user=postgres") == ref
    assert db.dsn_project_ref(f"host=aws-0-ap-southeast-1.pooler.supabase.com user=postgres.{ref}") == ref
    db.same_project(url, f"host=db.{ref}.supabase.co dbname=postgres user=postgres", ref)
    with pytest.raises(SystemExit, match="PostgreSQL connection is for project"):
        db.same_project(url, "host=db.zzzzzzzzzzzzzzzzzzzz.supabase.co dbname=postgres user=postgres", ref)
    with pytest.raises(SystemExit, match="PostgREST URL is for project"):
        db.same_project("https://zzzzzzzzzzzzzzzzzzzz.supabase.co", f"host=db.{ref}.supabase.co user=postgres", ref)


def test_the_projects_are_checked_before_the_connection_is_made(monkeypatch):
    from scripts.platform import smoke_ai_cost_enforce_cleanup as cli

    ref = "sqlcckgdfxyrepqawahn"
    monkeypatch.setenv(cli.URL_ENV, "https://zzzzzzzzzzzzzzzzzzzz.supabase.co")  # the PostgREST channel names another project
    monkeypatch.setenv(cli.DSN_ENV, f"host=db.{ref}.supabase.co port=5432 dbname=postgres user=postgres connect_timeout=1")
    # The check must refuse before psycopg2 is even imported: this module is not imported on a machine without it.
    with pytest.raises(SystemExit, match="PostgREST URL is for project"):
        cli.connect(f"db.{ref}.supabase.co", ref)

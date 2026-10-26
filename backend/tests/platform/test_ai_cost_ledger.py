"""M2.3a AI cost ledger, offline: pricing rules, repository mapping, client protocol, migration text.

What these tests prove, and what they do NOT:
- `ReferenceLedger` below is an in-memory model of the rules the SQL implements (one way states, idempotency by id,
  cap including open reservations, expiry charges in full, late settles, bound violations). It is used to test the
  CLIENT protocol (lost responses, retries, releases). Passing tests against it prove nothing about PostgreSQL
  locking or concurrency; its thread test shows only the model's own lock.
- The SQL is checked statically (order of checks, lock order, guards, grants). It has never been executed.

Cases that must run on a real database (rollback transaction on development, after approval), see
`DB_ONLY_CASES` at the end of this file.
"""
import json
import math
import re
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.platform.llm import cost_ledger as ledger_module
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetIdConflict,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    CostCall,
    LedgerOutcomeUnknown,
    ProtocolStats,
    Reservation,
    Settlement,
    SupabaseAICostLedger,
    reserve_confirmed,
    settle_reliably,
)
from app.platform.llm.pricing import ModelPrice, gemini_usage, openai_compatible_usage

MIGRATION = Path(__file__).resolve().parents[2] / "supabase/migrations/20261021130000_ai_cost_ledger_m2_3a.sql"
PRICE = ModelPrice("gemini-3.5-flash-lite", 0.30, 2.50, "gemini-2026-10-20")


# --- Pricing ---------------------------------------------------------------------------------------


def test_a_complete_usage_has_a_cost_and_thinking_is_billed_from_the_total():
    measured = openai_compatible_usage(PRICE, {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1500})
    assert measured.output_tokens == 500 and measured.cost_usd == pytest.approx((1000 * 0.30 + 500 * 2.50) / 1e6)
    native = gemini_usage(PRICE, {"promptTokenCount": 1000, "candidatesTokenCount": 200, "totalTokenCount": 1500})
    assert native.cost_usd == measured.cost_usd


@pytest.mark.parametrize("usage", [None, {}, {"prompt_tokens": 10, "completion_tokens": 5},
                                   {"prompt_tokens": 10, "completion_tokens": None, "total_tokens": 20},
                                   {"prompt_tokens": 10, "completion_tokens": 30, "total_tokens": 20},
                                   {"prompt_tokens": True, "completion_tokens": 1, "total_tokens": 2},
                                   {"prompt_tokens": -1, "completion_tokens": 1, "total_tokens": 2}])
def test_an_incomplete_usage_has_no_cost(usage):
    assert openai_compatible_usage(PRICE, usage).cost_usd is None


def test_a_null_thinking_count_is_not_zero_but_an_absent_one_is():
    assert gemini_usage(PRICE, {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2,
                                "thoughtsTokenCount": None}).cost_usd is None
    assert gemini_usage(PRICE, {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2}).cost_usd


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 0, -1])
def test_prices_must_be_finite_and_positive(bad):
    with pytest.raises(ValueError):
        ModelPrice("m", bad, 1.0, "v1")
    with pytest.raises(ValueError):
        ModelPrice("m", 1.0, bad, "v1")
    with pytest.raises(ValueError):
        ModelPrice("m", 1.0, 1.0, " ")


# --- Reference model of the SQL rules (client-protocol tests only) ----------------------------------


class ReferenceLedger:
    """In-memory model of migration `ai_cost_ledger_m2_3a`. Faults: `lose_reserve` / `lose_settle` /
    `lose_release` = how many responses to lose AFTER committing; `fail_reserve` / `fail_release` = before."""

    def __init__(self, now=0.0):
        self.now = now
        self.scopes, self.calls = {}, {}
        self.lose_reserve = self.fail_reserve = self.lose_settle = self.lose_release = self.fail_release = 0
        self.calls_made = []
        self._lock = threading.Lock()

    def ensure_scope(self, kind, scope_key, cap_usd):
        with self._lock:
            for scope in self.scopes.values():
                if scope["kind"] == kind and scope["scope_key"] == scope_key:
                    return scope["id"]  # the first cap wins
            sid = uuid4()
            self.scopes[sid] = {"id": sid, "kind": kind, "scope_key": scope_key, "cap": cap_usd, "locked": False}
            return sid

    def _expire_due(self, scope_id=None):
        for call in self.calls.values():
            if call["state"] == "reserved" and call["expires_at"] <= self.now and (
                    scope_id is None or call["scope_id"] == scope_id):
                call.update(state="expired", charged=call["reserved"])

    def _view(self, call):
        return CostCall(id=call["id"], scope_id=call["scope_id"], state=call["state"], reserved_usd=call["reserved"],
                        charged_usd=call["charged"], actual_usd=call.get("actual"),
                        late_actual_usd=call.get("late"), bound_violation=call.get("violation", False),
                        settle_conflict=call.get("conflict", False))

    def reserve(self, r):
        self.calls_made.append(("reserve", r.id))
        if self.fail_reserve:
            self.fail_reserve -= 1
            raise LedgerOutcomeUnknown("reserve")
        with self._lock:
            existing = self.calls.get(r.id)
            if existing is not None:
                if (existing["scope_id"], existing["kind"], existing["model"], existing["price_version"],
                        existing["reserved"], existing["work_key"]) != (
                        r.scope_id, r.kind, r.model, r.price_version, r.amount_usd, r.work_key):
                    raise AIBudgetIdConflict("reused")
                if existing["state"] == "reserved" and existing["expires_at"] <= self.now:
                    existing.update(state="expired", charged=existing["reserved"])  # replay checks expiry
                result = self._view(existing)
            else:
                if r.scope_id is not None:
                    scope = self.scopes[r.scope_id]
                    if scope["locked"]:
                        raise AIBudgetScopeLocked("locked")
                    self._expire_due(r.scope_id)
                    used = sum(c["charged"] + (c["reserved"] if c["state"] == "reserved" else 0)
                               for c in self.calls.values() if c["scope_id"] == r.scope_id)
                    if used + r.amount_usd > scope["cap"] + 1e-12:
                        raise AIBudgetExhausted("cap")
                self.calls[r.id] = {"id": r.id, "scope_id": r.scope_id, "kind": r.kind, "model": r.model,
                                    "price_version": r.price_version, "reserved": r.amount_usd,
                                    "expires_at": self.now + r.ttl_seconds, "state": "reserved", "charged": 0.0,
                                    "work_key": r.work_key}
                result = self._view(self.calls[r.id])
        if self.lose_reserve:
            self.lose_reserve -= 1
            raise LedgerOutcomeUnknown("reserve response lost")
        return result

    def settle(self, call_id, s):
        self.calls_made.append(("settle", call_id))
        with self._lock:
            call = self.calls[call_id]
            actual = s.actual_usd if s.actual_usd is not None and math.isfinite(s.actual_usd) and s.actual_usd >= 0 \
                else None
            if call["state"] == "reserved" and call["expires_at"] <= self.now:
                call.update(state="expired", charged=call["reserved"])
            if call["state"] == "reserved":
                call.update(state="settled", actual=actual, charged=actual if actual is not None else call["reserved"],
                            violation=actual is not None and actual > call["reserved"])
                if call["violation"] and call["scope_id"]:
                    self.scopes[call["scope_id"]]["locked"] = True
            elif call["state"] == "settled":
                if call.get("actual") != actual:
                    call["conflict"] = True
            elif call["state"] == "expired":
                if call.get("late") is None and actual is not None:
                    call["late"] = actual
                    if actual > call["reserved"]:  # the bound was wrong; the charge stays the reservation
                        call["violation"] = True
                        if call["scope_id"]:
                            self.scopes[call["scope_id"]]["locked"] = True
                elif call.get("late") != actual:
                    call["conflict"] = True
            else:
                call["conflict"] = True
            result = self._view(call)
        if self.lose_settle:
            self.lose_settle -= 1
            raise LedgerOutcomeUnknown("settle response lost")
        return result

    def release(self, call_id):
        self.calls_made.append(("release", call_id))
        if self.fail_release:
            self.fail_release -= 1
            raise LedgerOutcomeUnknown("release")
        with self._lock:
            call = self.calls.get(call_id)
            if call is None:
                result = None
            else:
                if call["state"] == "reserved" and call["expires_at"] <= self.now:
                    call.update(state="expired", charged=call["reserved"])
                elif call["state"] == "reserved":
                    call["state"] = "released"
                result = self._view(call)
        if self.lose_release:
            self.lose_release -= 1
            raise LedgerOutcomeUnknown("release response lost")
        return result

    def expire(self, limit=100):
        with self._lock:
            before = sum(1 for c in self.calls.values() if c["state"] == "expired")
            self._expire_due()
            return sum(1 for c in self.calls.values() if c["state"] == "expired") - before

    def spent(self, scope_id):
        return sum(c["charged"] for c in self.calls.values() if c["scope_id"] == scope_id)


def reservation(ledger, scope_id=None, amount=0.10, ttl=300, **changes):
    r = Reservation(id=uuid4(), scope_id=scope_id, kind="region_preparation", provider="openai_compatible",
                    model=PRICE.model, price_version=PRICE.price_version, amount_usd=amount, ttl_seconds=ttl)
    return replace(r, **changes) if changes else r


@pytest.fixture
def ref():
    return ReferenceLedger()


def scope(ref, cap=0.25):
    return ref.ensure_scope("region_preparation", uuid4(), cap)


# --- Client protocol over the reference model -------------------------------------------------------


def test_a_lost_reserve_response_is_recovered_with_the_same_id_and_reserved_once(ref):
    sid = scope(ref)
    ref.lose_reserve = 1
    r = reservation(ref, sid)
    call = reserve_confirmed(ref, r)
    assert call.state == "reserved" and [k for k, _ in ref.calls_made] == ["reserve", "reserve"]
    assert len(ref.calls) == 1  # the retry found its own row; nothing reserved twice


def test_an_idempotent_retry_is_answered_before_the_cap_check(ref):
    sid = scope(ref, cap=0.10)
    r = reservation(ref, sid, amount=0.10)
    ref.reserve(r)  # fills the cap
    assert ref.reserve(r).state == "reserved"  # same id again: not refused as exhausted


def test_no_request_is_allowed_when_the_reserve_outcome_stays_unknown(ref):
    sid = scope(ref)
    ref.lose_reserve = 3  # every attempt commits but every answer is lost
    stats = ProtocolStats()
    with pytest.raises(AIBudgetUnavailable):
        reserve_confirmed(ref, reservation(ref, sid), stats=stats)
    assert stats.reserve_attempts == 3 and stats.released_after_unknown
    (call,) = ref.calls.values()
    assert call["state"] == "released" and ref.spent(sid) == 0


def test_an_unknown_release_leaves_the_reservation_to_be_charged_at_expiry(ref):
    sid = scope(ref)
    ref.lose_reserve, ref.fail_release = 3, 1  # the release never commits
    with pytest.raises(AIBudgetUnavailable):
        reserve_confirmed(ref, reservation(ref, sid, amount=0.07, ttl=60))
    ref.now = 61
    assert ref.expire() == 1 and ref.spent(sid) == pytest.approx(0.07)  # conservative, never zero


def test_a_reserve_that_never_committed_needs_no_release_to_be_safe(ref):
    sid = scope(ref)
    ref.fail_reserve = 3
    with pytest.raises(AIBudgetUnavailable):
        reserve_confirmed(ref, reservation(ref, sid))
    assert ref.calls == {} and ref.spent(sid) == 0


def test_the_cap_counts_open_reservations_and_refusals_are_typed(ref):
    sid = scope(ref, cap=0.25)
    reserve_confirmed(ref, reservation(ref, sid, amount=0.10))
    reserve_confirmed(ref, reservation(ref, sid, amount=0.10))
    with pytest.raises(AIBudgetExhausted):
        reserve_confirmed(ref, reservation(ref, sid, amount=0.10))  # 0.20 open + 0.10 > 0.25


def test_an_id_reused_for_another_request_is_refused(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.05)
    ref.reserve(r)
    for changed in (replace(r, amount_usd=0.06), replace(r, model="other"), replace(r, scope_id=scope(ref)),
                    replace(r, price_version="v2")):
        with pytest.raises(AIBudgetIdConflict):
            ref.reserve(changed)


def test_an_id_already_used_is_never_reused_to_send_a_request(ref):
    sid = scope(ref)
    r = reservation(ref, sid)
    ref.reserve(r)
    ref.settle(r.id, Settlement(0.01))
    with pytest.raises(AIBudgetIdConflict):
        reserve_confirmed(ref, r)


def test_a_lost_settle_response_is_retried_and_charges_once(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10)
    reserve_confirmed(ref, r)
    ref.lose_settle = 1
    call = settle_reliably(ref, r.id, Settlement(0.02))
    assert call.state == "settled" and call.charged_usd == pytest.approx(0.02) and not call.settle_conflict
    assert ref.spent(sid) == pytest.approx(0.02)


def test_a_settle_that_stays_unknown_is_left_to_expiry_without_raising(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10, ttl=30)
    reserve_confirmed(ref, r)
    ref.lose_settle = 3
    stats = ProtocolStats()
    assert settle_reliably(ref, r.id, Settlement(0.02), stats=stats) is None and stats.settle_left_to_expiry
    # The lost settles DID commit in this model; had they not, expiry would charge the full 0.10.
    assert ref.spent(sid) == pytest.approx(0.02)


def test_repeated_settles_keep_the_first_value_and_flag_a_different_one(ref):
    sid = scope(ref)
    r = reservation(ref, sid)
    ref.reserve(r)
    first = ref.settle(r.id, Settlement(0.03))
    assert ref.settle(r.id, Settlement(0.03)) == first
    again = ref.settle(r.id, Settlement(0.04))
    assert again.charged_usd == pytest.approx(0.03) and again.settle_conflict


@pytest.mark.parametrize("unknown", [None, float("nan"), float("inf"), -1.0])
def test_an_unknown_cost_charges_the_full_reservation(ref, unknown):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10)
    ref.reserve(r)
    assert ref.settle(r.id, Settlement(unknown)).charged_usd == pytest.approx(0.10)


def test_a_settle_after_expiry_is_kept_for_reporting_only(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10, ttl=30)
    ref.reserve(r)
    ref.now = 31
    late = ref.settle(r.id, Settlement(0.02))
    assert late.state == "expired" and late.charged_usd == pytest.approx(0.10) and late.late_actual_usd == 0.02
    assert ref.spent(sid) == pytest.approx(0.10)  # never lowered, never charged twice


def test_a_released_call_charges_nothing_and_a_later_settle_is_flagged(ref):
    sid = scope(ref)
    r = reservation(ref, sid)
    ref.reserve(r)
    assert ref.release(r.id).state == "released" and ref.spent(sid) == 0
    assert ref.settle(r.id, Settlement(0.01)).settle_conflict and ref.spent(sid) == 0
    assert ref.release(uuid4()) is None  # releasing a reservation that never landed


def test_a_cost_above_its_reservation_locks_the_scope(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.01)
    ref.reserve(r)
    assert ref.settle(r.id, Settlement(0.05)).bound_violation
    with pytest.raises(AIBudgetScopeLocked):
        ref.reserve(reservation(ref, sid, amount=0.01))


def test_concurrent_scope_creation_returns_one_scope_and_the_first_cap_model_only(ref):
    key, ids = uuid4(), []
    threads = [threading.Thread(target=lambda c=cap: ids.append(ref.ensure_scope("region_preparation", key, c)))
               for cap in (0.1, 0.2, 0.3, 0.4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(ids)) == 1 and len(ref.scopes) == 1  # the model's lock; PostgreSQL is a DB-only case


# --- Repository mapping (fake client; no database) --------------------------------------------------


class FakeClient:
    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, []

    def schema(self, name):
        assert name == "v3"
        return self

    def rpc(self, name, params):
        self.calls.append((name, params))
        def execute():
            if self.error:
                raise self.error
            return SimpleNamespace(data=self.data)
        return SimpleNamespace(execute=execute)


def row(**changes):
    base = {"id": str(uuid4()), "scope_id": None, "state": "reserved", "reserved_usd": "0.10000000",
            "charged_usd": "0", "actual_usd": None, "late_actual_usd": None, "bound_violation": False,
            "settle_conflict": False}
    return {**base, **changes}


def test_the_repository_sends_exactly_the_rpc_parameters():
    client = FakeClient(row())
    repo = SupabaseAICostLedger(client)
    r = reservation(None, uuid4())
    call = repo.reserve(r)
    assert call.state == "reserved" and call.reserved_usd == pytest.approx(0.10)
    name, params = client.calls[0]
    assert name == "reserve_ai_budget" and set(params) == {"p_id", "p_scope_id", "p_kind", "p_provider", "p_model",
                                                         "p_price_version", "p_amount_usd", "p_ttl_seconds",
                                                         "p_work_key"}
    client.data = row(state="settled", charged_usd="0.02", actual_usd="0.02")
    repo.settle(r.id, Settlement(float("nan"), http_status=200))
    assert client.calls[-1][1]["p_actual_usd"] is None  # an impossible cost is sent as unknown


@pytest.mark.parametrize("code,error", [("DL101", AIBudgetExhausted), ("DL102", AIBudgetIdConflict),
                                        ("DL103", AIBudgetScopeLocked)])
def test_typed_database_refusals_become_typed_errors(code, error):
    database_error = type("DatabaseError", (Exception,), {"code": code})()
    with pytest.raises(error):
        SupabaseAICostLedger(FakeClient(error=database_error)).reserve(reservation(None))


def test_an_uncertain_commit_is_an_unknown_outcome_and_a_definite_error_is_not():
    with pytest.raises(LedgerOutcomeUnknown):
        SupabaseAICostLedger(FakeClient(error=TimeoutError("read timed out"))).reserve(reservation(None))
    definite = type("E", (Exception,), {"code": "22023"})()
    with pytest.raises(Exception) as caught:
        SupabaseAICostLedger(FakeClient(error=definite)).reserve(reservation(None))
    assert not isinstance(caught.value, LedgerOutcomeUnknown)


def test_releasing_an_unknown_id_returns_none_and_scopes_check_their_kind():
    assert SupabaseAICostLedger(FakeClient(None)).release(uuid4()) is None
    with pytest.raises(ValueError):
        SupabaseAICostLedger(FakeClient(row())).ensure_scope("session", uuid4(), 0.1)  # sessions: a later slice


@pytest.mark.parametrize("amount", [0, -0.1, float("nan"), float("inf"), 1000])
def test_a_reservation_amount_must_be_finite_and_bounded(amount):
    with pytest.raises(ValueError):
        reservation(None, amount=amount)


# --- Migration text (static; the SQL has never been executed) ---------------------------------------


@pytest.fixture(scope="module")
def sql():
    return MIGRATION.read_text(encoding="utf-8")


def body(sql, name):
    start = sql.index(f"create or replace function v3.{name}(")
    return sql[start:sql.index("end $$;", start)]


def test_the_migration_is_marked_as_an_unapplied_draft(sql):
    assert sql.startswith("-- M2.3a DRAFT — NOT APPLIED ANYWHERE.")


def test_every_function_runs_as_the_caller_with_an_empty_search_path(sql):
    names = re.findall(r"create or replace function v3\.([a-z_]+)\(", sql)
    assert set(names) == {"ensure_ai_budget_scope", "reserve_ai_budget", "settle_ai_budget", "release_ai_budget",
                          "expire_ai_budget"}  # no private helpers (SECURITY INVOKER)
    for name in names:
        assert "security invoker set search_path = ''" in body(sql, name), name
    assert "security definer" not in sql


def test_only_the_service_role_may_touch_the_ledger(sql):
    assert "revoke all privileges on v3.ai_budget_scopes, v3.ai_cost_calls from public, anon, authenticated;" in sql
    grants = re.findall(r"grant [^;]+ to ([a-z_]+);", sql)
    assert grants and set(grants) == {"service_role"}


def test_reserve_answers_idempotency_before_the_cap_and_expires_before_summing(sql):
    reserve = body(sql, "reserve_ai_budget")
    lock = reserve.index("from v3.ai_budget_scopes where id = p_scope_id for update")
    replay = reserve.index("select * into c from v3.ai_cost_calls where id = p_id for update;")
    expire = reserve.index("update v3.ai_cost_calls set state = 'expired'")
    total = reserve.index("into used from v3.ai_cost_calls")
    cap = reserve.index("errcode = 'DL101'")
    assert lock < replay < expire < total < cap
    assert reserve.count("errcode = 'DL102'") == 2  # replay before the cap and a twin committed first
    assert "not (p_amount_usd > 0 and p_amount_usd < 1000)" in reserve  # also refuses NaN and infinity


@pytest.mark.parametrize("name", ["settle_ai_budget", "release_ai_budget"])
def test_the_scope_is_locked_before_the_call_row(sql, name):
    text = body(sql, name)
    assert text.index("from v3.ai_budget_scopes where id = sid for update") < text.index(
        "from v3.ai_cost_calls where id = p_id for update")


def test_settle_charges_unknown_costs_in_full_and_keeps_late_ones_for_reporting(sql):
    settle = body(sql, "settle_ai_budget")
    assert "charged_usd = coalesce(actual, reserved_usd)" in settle
    assert "then p_actual_usd end" in settle and "p_actual_usd < 1000" in settle
    assert "late_actual_usd = actual" in settle and "settle_conflict = true" in settle
    assert "lock_reason = 'bound_violation'" in settle


def test_the_state_machine_is_enforced_by_a_constraint(sql):
    assert "(state = 'expired' and closed_at is not null and charged_usd = reserved_usd)" in sql
    assert "(state = 'reserved' and closed_at is null and charged_usd = 0)" in sql


# Cases that need PostgreSQL (rollback transaction on development, after the migration is approved); the
# reference model above cannot prove them. EVERY case runs as the application role (`set local role service_role`),
# never as `postgres`: a superuser bypasses grants and RLS and would hide a missing grant (Codex review of 61bdc9e).
DB_ONLY_CASES = (
    "as service_role: settle, release and expire_ai_budget of an overdue reservation succeed (no helper grant needed)",
    "as service_role: replaying an id past its expiry returns state expired, charged once, never reserved",
    "as service_role: a late settle above the reservation sets bound_violation, locks the scope, next reserve DL103",
    "as service_role: a definite error (22023) aborts the call without leaving a partial row",
    "record: the work key is stored and checked on replay; an overdue reservation is read as its full "
    "reservation through the view, never self-transitioned",
    "two sessions reserve on one scope at the same time: the row lock serializes them and the cap holds",
    "two sessions reserve the same id at the same time: one row, the second gets the same answer or DL102",
    "two unscoped reserves of one id race: insert on conflict then compare, never two rows",
    "ensure_ai_budget_scope from two sessions at once: one row, the first cap",
    "settle racing reserve on the same scope: no deadlock (scope then call lock order everywhere)",
    "expire_ai_budget racing a settle of the same call: one transition only, constraint holds",
    "a reservation reaching expires_at between reserve and settle: settle records late_actual_usd only",
    "NaN and Infinity numeric arguments are refused by every function",
    "grants: anon and authenticated cannot execute any function or read either table; RLS on",
)


def test_the_database_only_cases_are_listed():
    assert len(DB_ONLY_CASES) == 14 and all(isinstance(case, str) and case for case in DB_ONLY_CASES)


# --- Codex review of 61bdc9e: regressions -----------------------------------------------------------


def test_every_function_the_ledger_defines_is_executable_by_the_service_role(sql):
    # SECURITY INVOKER: a function called from another runs with the caller's rights, so an internal helper
    # without a grant fails exactly in the expiry branches.
    defined = set(re.findall(r"create or replace function v3\.([a-z_]+)\(", sql))
    granted = set(re.findall(r"grant execute on function v3\.([a-z_]+)\(", sql))
    assert defined == granted


def test_a_replayed_reservation_past_its_expiry_is_not_confirmed(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10, ttl=1)
    ref.reserve(r)
    ref.now = 2
    with pytest.raises(AIBudgetUnavailable):
        reserve_confirmed(ref, r)
    assert ref.calls[r.id]["state"] == "expired" and ref.spent(sid) == pytest.approx(0.10)


def test_the_sql_replay_branch_checks_expiry_before_answering(sql):
    reserve = body(sql, "reserve_ai_budget")
    replay = reserve[reserve.index("select * into c from v3.ai_cost_calls where id = p_id"):]
    answer = replay.index("return to_jsonb(c);")
    assert "expires_at <= clock_timestamp()" in replay[:answer]


def test_a_late_settle_above_the_reservation_flags_and_locks_the_scope(ref):
    sid = scope(ref)
    r = reservation(ref, sid, amount=0.10, ttl=1)
    ref.reserve(r)
    ref.now = 2
    late = ref.settle(r.id, Settlement(0.20))
    assert late.bound_violation and late.late_actual_usd == 0.20
    assert late.charged_usd == pytest.approx(0.10) and ref.spent(sid) == pytest.approx(0.10)  # not charged twice
    with pytest.raises(AIBudgetScopeLocked):
        ref.reserve(reservation(ref, sid, amount=0.01))


def test_the_sql_late_settle_branch_flags_and_locks(sql):
    settle = body(sql, "settle_ai_budget")
    expired = settle[settle.index("elsif c.state = 'expired' then"):settle.index("else  -- released")]
    assert "bound_violation = bound_violation or actual > reserved_usd" in expired
    assert "lock_reason = 'bound_violation'" in expired


@pytest.mark.parametrize("code", ["42501", "22023", "PGRST202"])
def test_a_definite_database_error_during_settle_is_left_to_expiry(code):
    repo = SupabaseAICostLedger(FakeClient(error=type("DatabaseError", (Exception,), {"code": code})()))
    stats = ProtocolStats()
    assert settle_reliably(repo, uuid4(), Settlement(0.01), stats=stats) is None and stats.settle_left_to_expiry


def test_any_settle_failure_is_left_to_expiry():
    class Broken:
        def settle(self, call_id, settlement):
            raise RuntimeError("unexpected")
    assert settle_reliably(Broken(), uuid4(), Settlement(0.01)) is None


@pytest.mark.parametrize("code", ["42501", "22023"])
def test_a_definite_database_error_during_reserve_is_a_typed_unavailable(code):
    repo = SupabaseAICostLedger(FakeClient(error=type("DatabaseError", (Exception,), {"code": code})()))
    with pytest.raises(AIBudgetUnavailable):
        reserve_confirmed(repo, reservation(None))

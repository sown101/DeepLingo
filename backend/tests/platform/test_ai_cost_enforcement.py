"""M2.3c: enforcement at the transport (refuse before sending), the typed refusals as the provider and the content
worker see them, and the draft migration's failure codes. Fake AI host and reference ledger only; nothing is sent to a
model and no database is touched.
"""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import openai
import pytest
from pydantic import ValidationError

from app.modules.content.worker import tasks as worker
from app.modules.content.worker.failure_classification import classify_content_failure
from app.platform.config import Settings, settings
from app.platform.llm import cost_recording, openai_compatible
from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetScopeLocked,
    AIBudgetMisconfigured,
    AIBudgetUnavailable,
)
from app.platform.llm.cost_recording import BudgetedTransport, reservation_usd
from app.platform.llm.port import LLMProviderError, LLMProviderFailureCategory as P
from app.platform.llm.pricing import ModelBound, ModelPrice
from scripts.platform import verify_ledger_pg_m2_3a as harness
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger

CAPS = {"region_preparation": 0.10, "video_preparation": 0.10}
REGION = rec.REGION
RESERVED = rec.RESERVED  # 1000 input + 1000 output tokens at the test price: 0.0028 USD


def enforcer(host, ledger, *, caps=CAPS, prices=None, ledger_factory=None):
    return BudgetedTransport(httpx.MockTransport(host), ai_host=rec.HOST,
                             prices={rec.MODEL: rec.BOUND} if prices is None else prices,
                             ledger=ledger_factory or (lambda: ledger), provider="gemini", timeout_seconds=30,
                             enforce=True, caps=caps)


def budgeted_ask(c, max_tokens=None):
    extra = {} if max_tokens is None else {"max_tokens": max_tokens}
    return c.chat.completions.create(model=rec.MODEL, messages=[{"role": "user", "content": "hi"}], **extra)


def refused(error_type):
    def check(exc_info):
        assert isinstance(exc_info.value.__cause__, error_type), repr(exc_info.value.__cause__)
    return check


# --- refusal happens before anything is sent ---------------------------------------------------------------------

def test_an_exhausted_budget_refuses_the_next_request_before_it_is_sent():
    ledger = ReferenceLedger()
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ledger, caps={"region_preparation": 0.003, "video_preparation": 0.10}))
    with ledger_scope("region_preparation", REGION) as budget:
        assert budgeted_ask(c).choices  # 0.0028 reserved, settled at 0.00062 actual
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetExhausted)(info)
    assert len(host.requests) == 1  # the refused request never reached the host
    assert budget.stop == "exhausted"


def test_after_a_refusal_the_task_makes_no_more_ledger_calls_and_no_requests():
    ledger = ReferenceLedger()
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ledger, caps={"region_preparation": 0.003, "video_preparation": 0.10}))
    with ledger_scope("region_preparation", REGION):
        budgeted_ask(c)
        with pytest.raises(openai.APIConnectionError):
            budgeted_ask(c)
        calls_after_refusal = len(ledger.calls_made)
        for _ in range(3):
            with pytest.raises(openai.APIConnectionError):
                budgeted_ask(c)
    assert len(ledger.calls_made) == calls_after_refusal and len(host.requests) == 1


def test_a_new_task_on_the_same_scope_is_refused_by_the_database_sum_not_by_local_state():
    ledger = ReferenceLedger()
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ledger, caps={"region_preparation": 0.003, "video_preparation": 0.10}))
    with ledger_scope("region_preparation", REGION):
        budgeted_ask(c)
        with pytest.raises(openai.APIConnectionError):
            budgeted_ask(c)
    with ledger_scope("region_preparation", REGION) as fresh:  # a retried task: local state is new
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetExhausted)(info)
    assert fresh.stop == "exhausted" and len(host.requests) == 1


def test_a_bound_violation_locks_the_scope_and_the_next_request_is_refused_as_locked():
    ledger = ReferenceLedger()
    big = {"prompt_tokens": 400, "completion_tokens": 9000, "total_tokens": 9400}  # ~0.0226 USD vs 0.0028 reserved
    host = rec.FakeHost(rec.completion(big))
    c = rec.client(enforcer(host, ledger))
    with ledger_scope("region_preparation", REGION) as budget:
        budgeted_ask(c)
        assert budget.stop is None  # the call itself succeeded; the overrun locks the scope in the ledger
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetScopeLocked)(info)
    assert budget.stop == "locked" and len(host.requests) == 1


def test_an_unconfirmed_reservation_sends_nothing_and_is_not_sticky():
    ledger = ReferenceLedger()
    ledger.fail_reserve = 3
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ledger))
    with ledger_scope("region_preparation", REGION) as budget:
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetUnavailable)(info)
    assert host.requests == [] and budget.stop == "unavailable"  # sticky: one unconfirmed reservation stops the task


# --- fail closed: nothing unbudgeted is sent in enforce mode ------------------------------------------------------

def test_an_unpriced_model_is_refused_not_sent_unrecorded():
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ReferenceLedger(), prices={}))
    with ledger_scope("region_preparation", REGION):
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetMisconfigured)(info)
    assert host.requests == []


def test_a_streaming_request_is_refused_not_sent_unrecorded():
    host = rec.FakeHost(rec.completion())
    transport = enforcer(host, ReferenceLedger())
    with ledger_scope("region_preparation", REGION):
        with pytest.raises(AIBudgetMisconfigured):
            transport.handle_request(httpx.Request("POST", f"https://{rec.HOST}/v1/chat/completions",
                                                   json={"model": rec.MODEL, "stream": True}))
    assert host.requests == []


def test_no_ledger_means_no_request():
    def broken():
        raise RuntimeError("Supabase service client is not configured")

    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, None, ledger_factory=broken))
    with ledger_scope("region_preparation", REGION):
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetMisconfigured)(info)
    assert host.requests == []


def test_a_kind_without_a_cap_is_refused_not_sent():
    host = rec.FakeHost(rec.completion())
    c = rec.client(enforcer(host, ReferenceLedger(), caps={}))
    with ledger_scope("region_preparation", REGION):
        with pytest.raises(openai.APIConnectionError) as info:
            budgeted_ask(c)
    refused(AIBudgetMisconfigured)(info)
    assert host.requests == []


def test_outside_a_preparation_task_enforcement_leaves_the_request_alone():
    host = rec.FakeHost(rec.completion())
    budgeted_ask(rec.client(enforcer(host, ReferenceLedger())))
    assert len(host.requests) == 1


# --- the reservation follows the output the request asks for ----------------------------------------------------

def test_the_reservation_uses_the_requested_output_not_the_priced_maximum():
    bound = ModelBound(ModelPrice(rec.MODEL, 0.30, 2.50, "test"), 32000, 65536)
    assert reservation_usd(bound, {"max_tokens": 2000}) == pytest.approx((32000 * 0.30 + 2000 * 2.50) / 1_000_000)
    assert reservation_usd(bound, {}) == pytest.approx(bound.reservation_usd)  # no max_tokens: the conservative bound
    assert reservation_usd(bound, {"max_tokens": 10**9}) == pytest.approx(bound.reservation_usd)
    assert reservation_usd(bound, {"max_tokens": True}) == pytest.approx(bound.reservation_usd)


def test_the_ledger_row_carries_the_requested_reservation():
    ledger = ReferenceLedger()
    host = rec.FakeHost(rec.completion())
    with ledger_scope("region_preparation", REGION):
        budgeted_ask(rec.client(enforcer(host, ledger)), max_tokens=100)
    (call,) = rec.rows(ledger)
    assert call["reserved"] == pytest.approx((1000 * 0.3 + 100 * 2.5) / 1_000_000)
    assert call["scope_id"] is not None and call["work_key"] == REGION


# --- typed refusals as the provider reports them ------------------------------------------------------------------

@pytest.mark.parametrize("cause, category", [
    (AIBudgetExhausted("x"), P.BUDGET_EXHAUSTED),
    (AIBudgetScopeLocked("x"), P.BUDGET_EXHAUSTED),
    (AIBudgetUnavailable("x"), P.BUDGET_UNAVAILABLE),
])
def test_the_provider_maps_a_budget_refusal_to_its_own_category(cause, category):
    try:
        try:
            raise cause
        except Exception as inner:
            raise openai.APIConnectionError(request=httpx.Request("POST", "https://x.test")) from inner
    except openai.APIConnectionError as wrapped:
        assert openai_compatible._budget_category(wrapped) is category


def test_a_plain_connection_error_is_not_a_budget_refusal():
    error = openai.APIConnectionError(request=httpx.Request("POST", "https://x.test"))
    assert openai_compatible._budget_category(error) is None


# --- classification into the content failure codes --------------------------------------------------------------

def test_exhausted_and_locked_are_permanent_budget_exhausted_even_inside_a_connection_error():
    for cause in (AIBudgetExhausted("x"), AIBudgetScopeLocked("x")):
        try:
            try:
                raise cause
            except Exception as inner:
                raise openai.APIConnectionError(request=httpx.Request("POST", "https://x.test")) from inner
        except openai.APIConnectionError as wrapped:
            failure = classify_content_failure(wrapped)
        assert (failure.code, failure.category.value, failure.explicit_retry) == ("budget_exhausted", "permanent", False)


def test_unavailable_is_transient_budget_unavailable_and_provider_categories_map_too():
    try:
        try:
            raise AIBudgetUnavailable("x")
        except Exception as inner:
            raise openai.APIConnectionError(request=httpx.Request("POST", "https://x.test")) from inner
    except openai.APIConnectionError as wrapped:
        failure = classify_content_failure(wrapped)
    assert (failure.code, failure.category.value, failure.explicit_retry) == ("budget_unavailable", "transient", True)
    exhausted = LLMProviderError("refused", category=P.BUDGET_EXHAUSTED)
    assert classify_content_failure(exhausted).code == "budget_exhausted"


# --- the worker records the budget's failure, not validation_failed ---------------------------------------------

def _claim(stage, region_id=None):
    from datetime import UTC, datetime
    return SimpleNamespace(intent_id=uuid4(), video_id=uuid4(), stage=stage, generation=1, epoch=1,
                           region_preparation_id=region_id, lease_expires_at=datetime.now(UTC))


def test_a_region_stopped_by_its_budget_records_budget_exhausted(monkeypatch):
    from app.platform.llm.cost_context import current_scope_budget

    claim = _claim("region_preparation", uuid4())
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage="region_preparation")
    intents.claim.return_value = claim

    def stopped(_):
        current_scope_budget().stop = "exhausted"
        return SimpleNamespace(status="failed", usable_count=0, failure_code=None)

    service = Mock()
    service.prepare_claimed.side_effect = stopped
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: service)
    worker.prepare_video_region.run(str(claim.intent_id))
    kwargs = intents.record_failure.call_args.kwargs
    assert kwargs["failure_code"] == "budget_exhausted" and kwargs["failure_class"] == "permanent"
    assert kwargs["explicit_retry"] is False


def test_a_region_failing_without_the_budget_still_records_validation_failed(monkeypatch):
    claim = _claim("region_preparation", uuid4())
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage="region_preparation")
    intents.claim.return_value = claim
    service = Mock()
    service.prepare_claimed.return_value = SimpleNamespace(status="failed", usable_count=0, failure_code=None)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: service)
    worker.prepare_video_region.run(str(claim.intent_id))
    assert intents.record_failure.call_args.kwargs["failure_code"] == "validation_failed"


def test_a_video_stopped_by_its_budget_records_budget_exhausted(monkeypatch):
    from app.platform.llm.cost_context import current_scope_budget

    claim = _claim("learning_preparation")
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage="learning_preparation")
    intents.claim.return_value = claim

    def stopped(*args, **kwargs):
        current_scope_budget().stop = "exhausted"
        return SimpleNamespace(status="failed", usable_count=0, failure_code=None)

    service = Mock(support_language_code="vi")
    service.prepare_claimed.side_effect = stopped
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_learning_content_preparation_service", lambda _, **kwargs: service)
    worker.prepare_video_learning_content.run(str(claim.intent_id))
    assert intents.record_failure.call_args.kwargs["failure_code"] == "budget_exhausted"


# --- configuration -------------------------------------------------------------------------------------------------

def test_enforce_needs_the_price_table_and_the_caps_default_to_0_10():
    assert Settings.model_fields["AI_BUDGET_REGION_CAP_USD"].default == 0.10
    assert Settings.model_fields["AI_BUDGET_VIDEO_CAP_USD"].default == 0.10
    with pytest.raises(ValidationError):
        Settings(AI_COST_LEDGER_MODE="enforce", AI_COST_PRICES="")
    with pytest.raises(ValidationError):
        Settings(AI_BUDGET_REGION_CAP_USD=0)
    with pytest.raises(ValidationError):
        Settings(AI_BUDGET_VIDEO_CAP_USD=1000)


def test_the_factory_passes_the_caps_only_in_enforce_mode(monkeypatch):
    seen = {}
    monkeypatch.setattr(openai_compatible, "build_recording_client", lambda **kwargs: seen.update(kwargs) or None)
    monkeypatch.setattr(settings, "AI_COST_LEDGER_MODE", "enforce")
    monkeypatch.setattr(settings, "AI_COST_PRICES", rec.PRICES)
    monkeypatch.setattr(type(settings), "ai_uses_application_default_credentials", property(lambda _: False))
    openai_compatible.create_openai_compatible_client(api_key="k", base_url=rec.BASE_URL, timeout_seconds=30)
    assert seen["mode"] == "enforce"
    assert seen["caps"] == {"region_preparation": settings.AI_BUDGET_REGION_CAP_USD,
                            "video_preparation": settings.AI_BUDGET_VIDEO_CAP_USD}


# --- the draft migration widens the failure codes, and only those ---------------------------------------------

def test_the_draft_migration_adds_exactly_the_two_budget_codes_to_both_lists():
    sql = (harness.BACKEND / "supabase" / "migrations" / "20261021150000_ai_budget_failure_codes_m2_3c.sql").read_text(encoding="utf-8")
    assert "DRAFT" in sql and "NOT APPLIED" in sql
    assert "'budget_exhausted', 'budget_unavailable')" in sql
    assert sql.count("'budget_exhausted'") == 2 and sql.count("'budget_unavailable'") == 2
    base = (harness.BACKEND / "supabase" / "migrations" / "20261019120000_region_preparation_m1s2.sql")
    base_text = base.read_text(encoding="utf-8")
    for code in ("lease_lost", "retry_exhausted"):
        assert code in sql  # the constraint keeps the codes it already had
    assert "create or replace function v3.record_content_work_failure(" in sql
    assert "'configuration_error', 'unknown_failure')" in base_text  # the list this migration widens

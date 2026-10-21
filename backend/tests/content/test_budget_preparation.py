"""M2.3c review: a budget stop keeps usable results, invalid scopes block, budget failures are classified as budget
failures, and the real preparation services and workers behave this way for regions and videos.

The enrichment boundary is real: each enrichment makes the production provider call (OpenAICompatibleLLMProvider,
the SDK, the budgeted transport) and maps its error the way the production enrichment does. Fake AI host and reference
ledger only; nothing is sent to a model and no database is touched.
"""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import openai
import pytest
from pydantic import BaseModel

from app.modules.content.application.budget_stop import budget_stopped, stopped_by_budget
from app.modules.content.application.enrichment import DictionarySenseMismatch, LearningObjectEnrichmentError
from app.modules.content.application.preparation import LearningContentPreparationService
from app.modules.content.application.region_preparation import PARTIAL_PREPARATION
from app.modules.content.worker import tasks as worker
from app.modules.content.worker.failure_classification import classify_content_failure
from app.platform.llm.cost_context import current_scope_budget, ledger_scope
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetMisconfigured,
    AIBudgetUnavailable,
)
from app.platform.llm.cost_recording import BudgetedTransport
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.platform.llm.port import LLMProviderError, LLMProviderFailureCategory as P
from tests.content.test_learning_content_preparation import (
    SEGMENT_1,
    VIDEO_ID,
    Objects,
    Resolution as VideoResolution,
    Segments,
    Transcripts,
    Videos,
    object_for,
)
from tests.content.test_region_preparation import CONCEPT_A, CONCEPT_B, claim_for, occurrence, region, service
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger

# A cap that admits one request (reserved 0.0028 USD) and refuses the next (0.00062 settled + 0.0028 > 0.003).
ONE_REQUEST = {"region_preparation": 0.003, "video_preparation": 0.003}
PLENTY = {"region_preparation": 0.10, "video_preparation": 0.10}


class Probe(BaseModel):
    note: str | None = None


def budgeted_provider(host, ledger, caps=PLENTY, *, enforce=True):
    provider = OpenAICompatibleLLMProvider(api_key="k", base_url=rec.BASE_URL, model_name=rec.MODEL)
    transport = BudgetedTransport(httpx.MockTransport(host), ai_host=rec.HOST, prices={rec.MODEL: rec.BOUND},
                                  ledger=lambda: ledger, provider="gemini", timeout_seconds=30,
                                  enforce=enforce, caps=caps)
    provider.client = rec.client(transport)
    return provider


class BudgetedEnrichment:
    """One real provider call per object, with the production error mapping (enrichment.py). A stored meaning is
    reused before any provider call, as the production service does."""

    def __init__(self, provider, cached=()):
        self.provider = provider
        self.cached = set(cached)
        self.calls = []

    def enrich(self, object_id, *, target_language_code):
        self.calls.append(object_id)
        if object_id in self.cached:
            return SimpleNamespace(contextual_meaning="đã lưu")
        try:
            self.provider.generate_structured("enrich this LearningObject", Probe)
        except LLMProviderError as exc:
            raise LearningObjectEnrichmentError(str(exc)) from exc
        return SimpleNamespace(contextual_meaning="cuối cùng thì")


class RefusedExtraction:
    """Extraction whose AI request the budget refused: the typed refusal is on the error's cause chain."""

    def extract_and_resolve_by_segment_id(self, segment_id, **context):
        current_scope_budget().mark_stop("exhausted")
        raise LLMProviderError("extraction refused by the budget", category=P.BUDGET_EXHAUSTED)


def video_service(provider, *, results=None, propagate=True, existing=(), cached=(), extraction=None):
    videos = Videos()
    videos.claim_learning_preparation(VIDEO_ID, version="v")
    built = LearningContentPreparationService(
        videos=videos, transcripts=Transcripts(), segments=Segments(), learning_objects=Objects(existing),
        resolution=extraction or VideoResolution(results or {}), enrichment=BudgetedEnrichment(provider, cached),
        support_language_code="vi", max_segments=20, propagate_failures=propagate,
    )
    return built, videos


def _intents_for(stage, claim):
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage=stage)
    intents.claim.return_value = claim
    return intents


def _video_claim():
    return SimpleNamespace(intent_id=uuid4(), video_id=VIDEO_ID, stage="learning_preparation", generation=1, epoch=1,
                           region_preparation_id=None, lease_expires_at=datetime.now(UTC))


# --- P1: a budget stop keeps what is usable, through the real services ------------------------------------------

def test_a_video_stopped_by_its_budget_keeps_the_usable_objects_as_a_partial_ready():
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    first, second = object_for(SEGMENT_1, 18, 22, concept_id=uuid4()), object_for(SEGMENT_1, 0, 4, concept_id=uuid4())
    built, videos = video_service(budgeted_provider(host, ledger, ONE_REQUEST),
                                  results={SEGMENT_1.id: ([first, second], [])})
    with ledger_scope("video_preparation", VIDEO_ID) as budget:
        outcome = built.prepare_claimed(VIDEO_ID, persist_terminal=False)
    assert outcome.status == "ready" and outcome.usable_count == 1
    assert len(host.requests) == 1 and budget.stop == "exhausted"
    assert len(built.enrichment.calls) == 2  # the second object is attempted, refused, and nothing after it is


def test_a_region_stopped_by_its_budget_keeps_the_usable_objects_as_a_partial_region():
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    target = region(5, 6)
    first, second = occurrence(5), occurrence(6, concept=CONCEPT_B)
    built, _, _ = service(target, existing=(first, second), propagate=True)
    built.enrichment = BudgetedEnrichment(budgeted_provider(host, ledger, ONE_REQUEST))
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 1
    assert outcome.failure_code == PARTIAL_PREPARATION  # the stopped occurrence is not covered: partial, not complete
    assert len(host.requests) == 1 and budget.stop == "exhausted"


def test_a_budget_stop_with_nothing_usable_fails_the_video_and_the_worker_names_the_budget(monkeypatch):
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    first = object_for(SEGMENT_1, 18, 22, concept_id=uuid4())
    built, _ = video_service(budgeted_provider(host, ledger, {"video_preparation": 0.0005, "region_preparation": 0.1}),
                             results={SEGMENT_1.id: ([first], [])})
    claim = _video_claim()
    intents = _intents_for("learning_preparation", claim)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_learning_content_preparation_service", lambda _, **kwargs: built)
    worker.prepare_video_learning_content.run(str(claim.intent_id))
    assert host.requests == []  # refused before it was sent
    intents.finish_preparation.assert_not_called()
    kwargs = intents.record_failure.call_args.kwargs
    assert kwargs["failure_code"] == "budget_exhausted" and kwargs["failure_class"] == "permanent"


def test_the_worker_finishes_a_budget_stopped_video_as_ready_not_failed(monkeypatch):
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    first, second = object_for(SEGMENT_1, 18, 22, concept_id=uuid4()), object_for(SEGMENT_1, 0, 4, concept_id=uuid4())
    built, _ = video_service(budgeted_provider(host, ledger, ONE_REQUEST),
                             results={SEGMENT_1.id: ([first, second], [])})
    claim = _video_claim()
    intents = _intents_for("learning_preparation", claim)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_learning_content_preparation_service", lambda _, **kwargs: built)
    result = worker.prepare_video_learning_content.run(str(claim.intent_id))
    intents.record_failure.assert_not_called()
    intents.finish_preparation.assert_called_once()
    assert intents.finish_preparation.call_args.kwargs["status"] == "ready"
    assert intents.finish_preparation.call_args.kwargs["usable_count"] == 1
    assert result["status"] == "ready" and result["usable_count"] == 1


def test_the_worker_finishes_a_budget_stopped_region_as_a_partial_region(monkeypatch):
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    target = region(5, 6)
    built, _, _ = service(target, existing=(occurrence(5), occurrence(6, concept=CONCEPT_B)), propagate=True)
    built.enrichment = BudgetedEnrichment(budgeted_provider(host, ledger, ONE_REQUEST))
    claim = claim_for(target)
    intents = _intents_for("region_preparation", claim)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: built)
    worker.prepare_video_region.run(str(claim.intent_id))
    intents.record_failure.assert_not_called()
    kwargs = intents.finish_region_preparation.call_args.kwargs
    assert kwargs["status"] == "ready" and kwargs["usable_count"] == 1 and kwargs["failure_code"] == PARTIAL_PREPARATION


# --- P2: a malformed scope blocks AI requests, in both the transport and the real service ----------------------

def test_a_malformed_scope_sends_nothing_under_enforcement():
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    transport = BudgetedTransport(httpx.MockTransport(host), ai_host=rec.HOST, prices={rec.MODEL: rec.BOUND},
                                  ledger=lambda: ledger, provider="gemini", timeout_seconds=30, enforce=True,
                                  caps=PLENTY)
    with ledger_scope("region_preparation", "not-a-uuid") as budget:
        assert budget.valid is False and not budget_stopped()  # a malformed scope stops nothing by itself
        with pytest.raises(openai.APIConnectionError) as info:  # the SDK wraps the typed refusal
            rec.client(transport).chat.completions.create(model=rec.MODEL, messages=[{"role": "user", "content": "x"}])
    assert isinstance(info.value.__cause__, AIBudgetMisconfigured)
    assert budget.stop == "configuration" and host.requests == [] and ledger.calls_made == []


def test_a_malformed_scope_has_every_request_refused_and_the_worker_names_a_configuration_fault(monkeypatch):
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    target = region(5, 5)
    built, _, _ = service(target, existing=(occurrence(5),), propagate=True)
    built.enrichment = BudgetedEnrichment(budgeted_provider(host, ledger))
    claim = claim_for(target)
    intents = _intents_for("region_preparation", claim)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: built)
    original = worker.ledger_scope

    def malformed(kind, _key):
        return original(kind, "not-a-uuid")

    monkeypatch.setattr(worker, "ledger_scope", malformed)
    worker.prepare_video_region.run(str(claim.intent_id))
    assert host.requests == []  # refused at the transport, before any send
    assert len(built.enrichment.calls) == 1  # the first attempt stopped the task; nothing after it ran
    kwargs = intents.record_failure.call_args.kwargs
    assert kwargs["failure_code"] == "configuration_error" and kwargs["failure_class"] == "permanent"


# --- P3: budget failures are budget failures, whatever they wrap; unavailable is remembered -------------------

@pytest.mark.parametrize("cause, expected", [
    (AIBudgetUnavailable("ledger"), ("budget_unavailable", "transient", True)),
    (AIBudgetExhausted("budget"), ("budget_exhausted", "permanent", False)),
    (AIBudgetMisconfigured("unpriced"), ("configuration_error", "permanent", False)),
])
def test_a_budget_error_wrapping_a_value_error_keeps_its_budget_class(cause, expected):
    cause.__cause__ = ValueError("the invalid value the ledger refused")
    failure = classify_content_failure(cause)
    assert (failure.code, failure.category.value, failure.explicit_retry) == expected


def test_a_budget_error_under_a_learning_object_error_still_stops_the_preparation():
    budget = AIBudgetUnavailable("ledger")
    error = LearningObjectEnrichmentError("provider failed")
    error.__cause__ = LLMProviderError("provider failed", category=P.BUDGET_UNAVAILABLE)
    error.__cause__.__cause__ = budget
    assert stopped_by_budget(error)
    assert classify_content_failure(error).code == "budget_unavailable"


def test_an_unconfirmed_reservation_is_remembered_and_stops_the_task_with_a_retryable_failure(monkeypatch):
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    ledger.fail_reserve = 3  # every reserve answer is unknown, so nothing is sent
    target = region(5, 5)
    built, _, _ = service(target, existing=(occurrence(5),), propagate=True)
    built.enrichment = BudgetedEnrichment(budgeted_provider(host, ledger))
    claim = claim_for(target)
    intents = _intents_for("region_preparation", claim)
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: built)
    worker.prepare_video_region.run(str(claim.intent_id))
    assert host.requests == []
    kwargs = intents.record_failure.call_args.kwargs
    assert kwargs["failure_code"] == "budget_unavailable" and kwargs["failure_class"] == "transient"
    assert kwargs["explicit_retry"] is True


def test_the_provider_error_of_a_refusal_carries_the_budget_category_not_transport():
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    provider = budgeted_provider(host, ledger, {"region_preparation": 0.003, "video_preparation": 0.003})
    with ledger_scope("region_preparation", uuid4()):
        provider.generate_structured("one", Probe)  # admitted
        with pytest.raises(LLMProviderError) as info:
            provider.generate_structured("two", Probe)
    assert info.value.category is P.BUDGET_EXHAUSTED
    assert len(host.requests) == 1


def test_a_dictionary_sense_mismatch_is_still_not_a_budget_stop():
    assert not stopped_by_budget(DictionarySenseMismatch("no sense"))


# --- round 2: extraction refusals and stored meanings; a malformed scope blocks only under enforce ----------------

def test_a_budget_refusal_during_extraction_still_reuses_the_stored_meanings():
    stored = [object_for(SEGMENT_1, 18, 22, concept_id=uuid4()), object_for(SEGMENT_1, 0, 4, concept_id=uuid4())]
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    built, _ = video_service(budgeted_provider(host, ledger, ONE_REQUEST), existing=stored,
                             cached={row.id for row in stored}, extraction=RefusedExtraction())
    with ledger_scope("video_preparation", VIDEO_ID) as budget:
        outcome = built.prepare_claimed(VIDEO_ID, persist_terminal=False)
    assert outcome.status == "ready" and outcome.usable_count == 2
    assert host.requests == [] and budget.stop == "exhausted"


def test_a_region_extraction_refusal_still_reuses_its_stored_meanings():
    target = region(5, 6)
    stored_a, stored_b = occurrence(5), occurrence(6, concept=CONCEPT_B)
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    built, _, _ = service(target, existing=(stored_a, stored_b), propagate=True)
    built.resolution = RefusedExtraction()
    built.enrichment = BudgetedEnrichment(budgeted_provider(host, ledger, ONE_REQUEST), cached={stored_a.id, stored_b.id})
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 2
    assert outcome.failure_code == PARTIAL_PREPARATION and host.requests == [] and budget.stop == "exhausted"


def test_a_stored_meaning_after_a_refused_object_is_still_read():
    fresh_a = object_for(SEGMENT_1, 18, 22, concept_id=uuid4())   # admitted: the one request the cap allows
    refused = object_for(SEGMENT_1, 0, 4, concept_id=uuid4())     # refused by the budget
    stored = object_for(SEGMENT_1, 5, 9, concept_id=uuid4())      # already prepared: must still count
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    built, _ = video_service(budgeted_provider(host, ledger, ONE_REQUEST), existing=[fresh_a, refused, stored],
                             cached={stored.id})
    with ledger_scope("video_preparation", VIDEO_ID) as budget:
        outcome = built.prepare_claimed(VIDEO_ID, persist_terminal=False)
    assert outcome.status == "ready" and outcome.usable_count == 2
    assert len(host.requests) == 1 and budget.stop == "exhausted"


@pytest.mark.parametrize("mode", ["off", "record", "enforce"])
def test_a_malformed_scope_blocks_only_under_enforce(mode):
    host, ledger = rec.FakeHost(rec.completion()), ReferenceLedger()
    if mode == "off":
        client = rec.client(httpx.MockTransport(host))  # no ledger at all
    else:
        transport = BudgetedTransport(httpx.MockTransport(host), ai_host=rec.HOST, prices={rec.MODEL: rec.BOUND},
                                      ledger=lambda: ledger, provider="gemini", timeout_seconds=30,
                                      enforce=mode == "enforce", caps=PLENTY)
        client = rec.client(transport)
    provider = OpenAICompatibleLLMProvider(api_key="k", base_url=rec.BASE_URL, model_name=rec.MODEL)
    provider.client = client
    built, _ = video_service(provider, results={SEGMENT_1.id: ([object_for(SEGMENT_1, 18, 22, concept_id=uuid4())], [])})
    with ledger_scope("video_preparation", "not-a-uuid"):
        outcome = built.prepare_claimed(VIDEO_ID, persist_terminal=False)
    if mode == "enforce":
        assert outcome.status == "failed" and host.requests == []
    else:
        assert outcome.status == "ready" and len(host.requests) == 1  # unchanged behaviour outside enforce

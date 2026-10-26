"""M1 lean pass: Quick review and MCQ grading need no AI configuration.

The model providers are built on their first call, so the object graphs of Quick review, stored-activity
execution and assessment never fail for a missing key; a free-text answer still fails closed.
"""
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from app.platform.llm.lazy import LazyLLMProvider
from app.platform.llm.port import LLMProviderError, LLMProviderFailureCategory
from tests.assessment.test_application_transaction import create_attempt, make_hardened_service
from tests.assessment.test_evidence_application import current_user, USER_A


class UnconfiguredProvider:
    """Stands in for OpenAICompatibleLLMProvider when no AI key or endpoint is set."""

    provider_name = "openai_compatible"

    def __init__(self, *args, **kwargs):
        raise LLMProviderError("AI provider configuration is incomplete",
                               category=LLMProviderFailureCategory.CONFIGURATION)


class Answer(BaseModel):
    text: str


def test_learning_factories_build_without_ai_configuration(monkeypatch):
    import app.bootstrap.wiring.learning as wiring
    monkeypatch.setattr(wiring, "supabase_service", Mock())
    monkeypatch.setattr(wiring, "OpenAICompatibleLLMProvider", UnconfiguredProvider)
    wiring.get_quick_review_service()
    wiring.get_activity_execution_service()
    wiring.get_activity_generation_service()  # Practice: the provider waits for an activity that needs it


def test_assessment_factory_builds_without_ai_configuration_and_fails_closed_on_use(monkeypatch):
    import app.bootstrap.wiring.assessment as wiring
    monkeypatch.setattr(wiring, "service_client", lambda: Mock())
    monkeypatch.setattr(wiring, "OpenAICompatibleLLMProvider", UnconfiguredProvider)
    service = wiring.get_mastery_evidence_service()
    with pytest.raises(LLMProviderError) as error:
        service.semantic_provider.generate_structured("grade this", Answer)
    assert error.value.category == LLMProviderFailureCategory.CONFIGURATION


def test_an_mcq_with_a_stored_answer_is_graded_without_a_model():
    service, parts = make_hardened_service()
    service.semantic_provider = LazyLLMProvider(UnconfiguredProvider)
    attempt = create_attempt(service, response={"selected_option": "B"})
    result = service.assess_attempt(current_user(USER_A), attempt.id)
    assert result.status == "created" and result.assessment is not None
    assert len(parts["review_events"].events) == 1


def test_the_lazy_provider_builds_once_on_first_call_and_wraps_build_errors():
    built = []

    class Provider:
        provider_name, model_name = "fake", "fake-model"

        def generate_structured(self, prompt, response_model, **kwargs):
            return response_model(text=prompt)

    def factory():
        built.append(1)
        return Provider()

    lazy = LazyLLMProvider(factory, provider_name="fake")
    assert built == [] and (lazy.provider_name, lazy.model_name) == ("fake", "unresolved")
    assert lazy.generate_structured("a", Answer).text == "a" and lazy.generate_structured("b", Answer).text == "b"
    assert built == [1] and lazy.model_name == "fake-model"

    def broken():
        raise RuntimeError("client could not start")

    with pytest.raises(LLMProviderError) as error:
        LazyLLMProvider(broken).generate_structured("a", Answer)
    assert error.value.category == LLMProviderFailureCategory.CONFIGURATION

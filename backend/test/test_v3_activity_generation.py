from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import (
    get_activity_execution_service,
    get_activity_generation_service,
    get_activity_persistence_service,
    get_activity_validation_service,
)
from app.core.security import AuthenticationError
from app.domain.models.activity_execution import ActivityExecutionResult
from app.domain.models.activity_generation import GeneratedActivity, LLMClozeActivity, LLMMCQActivity
from app.domain.models.activity_persistence import PersistActivityRequest
from app.domain.models.activity_validation import ActivityValidationRequest
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType, LearningObject
from app.domain.models.learner import ActivityType, LearningSession, SessionActivity
from app.domain.models.v3 import SegmentRomanization, SegmentTranslation, TranscriptSegment, Video, VideoTranscript
from app.domain.services.activity_generation import (
    AIActivityGenerator,
    ActivityCapabilityRegistry,
    ActivityGenerationError,
    ActivityGenerationService,
    CompositeActivityGenerator,
    DeterministicActivityGenerator,
)
from app.domain.services.activity_execution import ActivityExecutionError, ExecutionDeliveryService
from app.domain.services.activity_persistence import ActivityPersistenceError, ActivityPersistenceService
from app.domain.services.activity_validation import ActivityValidationService
from app.main import app
from app.services.ai.providers import LLMProviderError


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_A = UUID("33333333-3333-3333-3333-333333333333")
SESSION_B = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
LO_ID = UUID("66666666-6666-6666-6666-666666666666")
CONCEPT_ID = UUID("77777777-7777-7777-7777-777777777777")
SEGMENT_ID = UUID("88888888-8888-8888-8888-888888888888")
TRANSCRIPT_ID = UUID("99999999-9999-9999-9999-999999999999")
ROMANIZATION_SYSTEM_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
VIDEO_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def make_session(*, user_id=USER_A, session_id=SESSION_A, language_code="en"):
    return LearningSession(id=session_id, user_id=user_id, language_code=language_code, type="practice")


def make_activity(*, activity_type=ActivityType.MCQ, session_id=SESSION_A, concept_id=CONCEPT_ID, learning_object_id=LO_ID):
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=session_id,
        concept_id=concept_id,
        learning_object_id=learning_object_id,
        activity_type=activity_type,
        position=1,
        prompt_payload={},
        expected_response_payload=None,
    )


def make_learning_object(*, concept_id=CONCEPT_ID, **overrides):
    data = {
        "id": LO_ID,
        "concept_id": concept_id,
        "video_id": VIDEO_ID,
        "transcript_segment_id": SEGMENT_ID,
        "evidence_text": "I kept putting it off.",
        "previous_context": "I had homework.",
        "next_context": "Then I rushed.",
        "start_ms": 1000,
        "end_ms": 3000,
    }
    data.update(overrides)
    return LearningObject(**data)


def make_concept(*, language_code="en", concept_id=CONCEPT_ID):
    return Concept(
        id=concept_id,
        language_code=language_code,
        type=ConceptType.PHRASAL_VERB,
        canonical_text="put something off",
        normalized_text="put something off",
        sense_key="to delay doing something",
    )


def make_segment():
    return TranscriptSegment(
        id=SEGMENT_ID,
        transcript_id=TRANSCRIPT_ID,
        sequence_number=3,
        start_ms=1000,
        end_ms=3000,
        text="I kept putting it off.",
    )


def make_video(**overrides):
    data = {
        "id": VIDEO_ID,
        "source": "youtube",
        "external_video_id": "yt-123",
        "original_language_code": "en",
        "title": "Trusted source",
        "metadata": {"watch_url": "https://www.youtube.com/watch?v=yt-123"},
    }
    data.update(overrides)
    return Video(**data)


class FakeSessions:
    def __init__(self, row=None):
        self.row = row or make_session()
        self.upserts = 0

    def get_for_user(self, *, session_id, user_id):
        if self.row and self.row.id == session_id and self.row.user_id == user_id:
            return self.row
        return None

    def create_for_user(self, data):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not write sessions")


class FakeActivities:
    def __init__(self, row=None):
        self.row = row or make_activity()
        self.upserts = 0
        self.materialize_calls = 0
        self.fail_update = False

    def get_by_id(self, activity_id):
        return self.row if self.row and activity_id == self.row.id else None

    def create_many(self, rows):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not write activities")

    def update_materialized_payload(self, *, activity_id, prompt_payload, expected_response_payload, status):
        self.materialize_calls += 1
        if self.fail_update:
            return None
        if self.row is None or self.row.id != activity_id:
            return None
        self.row = self.row.model_copy(
            deep=True,
            update={
                "prompt_payload": prompt_payload,
                "expected_response_payload": expected_response_payload,
                "status": status,
            },
        )
        return self.row

    def materialize_if_absent(self, *, user_id, activity_id, prompt_payload, expected_response_payload):
        if self.row is not None and (self.row.prompt_payload or self.row.expected_response_payload is not None):
            return self.row, False
        return self.update_materialized_payload(
            activity_id=activity_id, prompt_payload=prompt_payload,
            expected_response_payload=expected_response_payload, status="active",
        ), True


class FakeLearningObjects:
    def __init__(self, row=None):
        self.row = row or make_learning_object()
        self.upserts = 0

    def get_by_id(self, learning_object_id):
        return self.row if self.row and learning_object_id == self.row.id else None

    def update_enrichment(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not mutate LearningObject")


class FakeConcepts:
    def __init__(self, row=None):
        self.row = row or make_concept()
        self.upserts = 0

    def get_by_id(self, concept_id):
        return self.row if self.row and concept_id == self.row.id else None

    def upsert_by_normalized(self, data):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not mutate Concept")


class FakeSegments:
    def __init__(self, row=None):
        self.row = row or make_segment()
        self.upserts = 0

    def get_by_id(self, segment_id):
        return self.row if self.row and segment_id == self.row.id else None

    def upsert_many(self, rows):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not mutate transcript segments")


class FakeTranscripts:
    def __init__(self, row=None):
        self.row = row or VideoTranscript(id=TRANSCRIPT_ID, video_id=VIDEO_ID, language_code="en", is_original=True)

    def get_by_id(self, transcript_id):
        return self.row if self.row and transcript_id == self.row.id else None


class FakeVideos:
    def __init__(self, row=None):
        self.row = row if row is not None else make_video()

    def get_by_id(self, video_id):
        return self.row if self.row and self.row.id == video_id else None


class FakeTranslations:
    def __init__(self, row=None):
        self.row = row or SegmentTranslation(transcript_segment_id=SEGMENT_ID, language_code="en", text="I kept putting it off.", source="caption_track")
        self.upserts = 0

    def get_by_segment_language(self, transcript_segment_id, language_code):
        if self.row and self.row.transcript_segment_id == transcript_segment_id and self.row.language_code == language_code:
            return self.row
        return None

    def upsert_many(self, rows):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not write translations")


class FakeRomanizations:
    def __init__(self, rows=None):
        self.rows = rows if rows is not None else [
            SegmentRomanization(
                transcript_segment_id=SEGMENT_ID,
                romanization_system_id=ROMANIZATION_SYSTEM_ID,
                text="I kept putting it off.",
            )
        ]
        self.upserts = 0

    def list_for_segment(self, transcript_segment_id):
        return [row for row in self.rows if row.transcript_segment_id == transcript_segment_id]

    def upsert_many(self, rows):
        self.upserts += 1
        raise AssertionError("Activity generation foundation must not write romanizations")


def make_service(*, session=None, activity=None, learning_object=None, concept=None, video=None, generator=None):
    parts = {
        "sessions": FakeSessions(session),
        "activities": FakeActivities(activity),
        "learning_objects": FakeLearningObjects(learning_object),
        "concepts": FakeConcepts(concept),
        "transcript_segments": FakeSegments(),
        "transcripts": FakeTranscripts(),
        "videos": FakeVideos(video),
        "translations": FakeTranslations(),
        "romanizations": FakeRomanizations(),
    }
    kwargs = dict(parts)
    if generator is not None:
        kwargs["generator"] = generator
    return ActivityGenerationService(**kwargs), parts


def valid_mcq_output(**overrides):
    data = {
        "question": "What does putting it off mean here?",
        "options": ["delaying it", "finishing it", "losing it", "repeating it"],
        "correct_option": 0,
        "explanation": "The source describes delaying something.",
        "source_span": "putting it off",
    }
    data.update(overrides)
    return data


def valid_cloze_output(**overrides):
    data = {
        "original_source_text": "I kept putting it off.",
        "cloze_text": "I kept ______ it off.",
        "target_span": "putting",
        "expected_answer": "putting",
        "explanation": "The missing word is directly from the transcript.",
        "source_span": "I kept putting it off.",
    }
    data.update(overrides)
    return data


class FakeLLMProvider:
    provider_name = "fake_llm"
    model_name = "fake-model"

    def __init__(self, responses=None, failures=None):
        self.responses = list(responses or [])
        self.failures = list(failures or [])
        self.calls = 0
        self.prompts = []
        self.response_models = []
        self.system_prompts = []

    def generate_structured(
        self,
        prompt,
        response_model,
        *,
        system_prompt=None,
        temperature=0.2,
        max_tokens=1200,
    ):
        self.calls += 1
        self.prompts.append(prompt)
        self.response_models.append(response_model)
        self.system_prompts.append(system_prompt)
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
        return response_model.model_validate(self.responses.pop(0))


def test_valid_generation_request_is_trusted_and_grounded():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.MCQ))

    request = service.build_request(current_user(USER_A), ACTIVITY_ID)

    assert request.user_id == USER_A
    assert request.session_activity_id == ACTIVITY_ID
    assert request.learning_object_id == LO_ID
    assert request.concept_id == CONCEPT_ID
    assert request.language_code == "en"
    assert request.context.learning_object.evidence_text == "I kept putting it off."
    assert request.context.transcript_segment.text == "I kept putting it off."
    assert request.context.translation is not None
    assert request.context.romanizations


def test_activity_capability_resolution_supported_deferred_and_unsupported():
    registry = ActivityCapabilityRegistry()

    assert registry.resolve(ActivityType.WATCH).status.value == "supported"
    assert registry.resolve(ActivityType.NOTICE).status.value == "supported"
    assert registry.resolve(ActivityType.DICTATION).status.value == "supported"
    assert registry.resolve(ActivityType.MCQ).status.value == "supported"
    assert registry.resolve(ActivityType.CLOZE).status.value == "supported"
    assert registry.resolve(ActivityType.SPEAKING).status.value == "unsupported"
    with pytest.raises(ValueError):
        registry.resolve("invented")


def test_evidence_policy_compatibility_is_preserved():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION))

    request = service.build_request(current_user(USER_A), ACTIVITY_ID)

    assert request.capability.evidence_policy.activity_type == ActivityType.DICTATION
    assert request.capability.evidence_policy.expected_response_type == "text"
    assert request.capability.evidence_policy.produces_evidence is True


def test_watch_and_notice_do_not_invent_mastery_evidence():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.WATCH))

    request = service.build_request(current_user(USER_A), ACTIVITY_ID)

    assert request.capability.status.value == "supported"
    assert request.capability.evidence_policy.produces_evidence is False


def test_language_correctness_rejects_session_concept_mismatch():
    service, _ = make_service(session=make_session(language_code="ja"), concept=make_concept(language_code="en"))

    with pytest.raises(ActivityGenerationError):
        service.build_request(current_user(USER_A), ACTIVITY_ID)


def test_learning_object_and_concept_references_must_match():
    activity = make_activity(concept_id=UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"))
    service, _ = make_service(activity=activity)

    with pytest.raises(ActivityGenerationError):
        service.build_request(current_user(USER_A), ACTIVITY_ID)


def test_user_isolation_checks_session_ownership():
    service, _ = make_service(session=make_session(user_id=USER_B))

    with pytest.raises(ActivityGenerationError):
        service.build_request(current_user(USER_A), ACTIVITY_ID)


def test_missing_learning_object_fails_explicitly():
    service, _ = make_service(learning_object=None)
    service.learning_objects.row = None

    with pytest.raises(ActivityGenerationError):
        service.build_request(current_user(USER_A), ACTIVITY_ID)


def test_inspect_is_deterministic_and_does_not_generate_content():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.CLOZE))

    first = service.inspect(current_user(USER_A), ACTIVITY_ID)
    second = service.inspect(current_user(USER_A), ACTIVITY_ID)

    assert first == second
    assert first.generated_activity is None
    assert first.status == "not_generated"
    assert first.metadata["exercise_generation"] == "available_via_generate"
    assert first.metadata["persistence"] == "not_applied"


def test_watch_generation_is_grounded_and_has_no_expected_response():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.WATCH))

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    generated = result.generated_activity
    assert result.status == "generated"
    assert generated.activity_type == ActivityType.WATCH
    assert generated.prompt_payload["source"]["learning_object_id"] == str(LO_ID)
    assert generated.prompt_payload["source"]["transcript_segment_id"] == str(SEGMENT_ID)
    assert generated.prompt_payload["source"]["start_ms"] == 1000
    assert generated.prompt_payload["source"]["end_ms"] == 3000
    assert generated.expected_response_payload is None
    assert generated.provenance["evidence_policy"]["produces_evidence"] is False


def test_notice_generation_uses_existing_context_without_synthetic_explanation():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.NOTICE))

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    payload = result.generated_activity.prompt_payload
    assert payload["activity_kind"] == "notice"
    assert payload["source"]["evidence_text"] == "I kept putting it off."
    assert payload["source"]["previous_context"] == "I had homework."
    assert payload["source"]["next_context"] == "Then I rushed."
    assert payload["concept"]["canonical_text"] == "put something off"
    assert "explanation" not in payload
    assert result.generated_activity.expected_response_payload is None


def test_dictation_generation_uses_authoritative_transcript_as_expected_response():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION))

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    generated = result.generated_activity
    assert generated.activity_type == ActivityType.DICTATION
    assert generated.prompt_payload["source"]["transcript_segment_id"] == str(SEGMENT_ID)
    assert generated.prompt_payload["source"]["start_ms"] == 1000
    assert generated.prompt_payload["source"]["end_ms"] == 3000
    assert generated.expected_response_payload == {
        "text": "I kept putting it off.",
        "source": "trusted_transcript_segment",
        "transcript_segment_id": str(SEGMENT_ID),
    }
    assert generated.provenance["evidence_policy"]["expected_response_type"] == "text"
    assert generated.provenance["evidence_policy"]["produces_evidence"] is True


def test_generation_is_deterministic():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION))

    first = service.generate(current_user(USER_A), ACTIVITY_ID)
    second = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert first == second


def test_missing_transcript_text_fails_closed():
    empty_segment = make_segment().model_copy(update={"text": "   "})
    service, parts = make_service(activity=make_activity(activity_type=ActivityType.DICTATION))
    parts["transcript_segments"].row = empty_segment

    with pytest.raises(ActivityGenerationError):
        service.generate(current_user(USER_A), ACTIVITY_ID)


def test_missing_transcript_segment_fails_closed():
    service, parts = make_service(activity=make_activity(activity_type=ActivityType.WATCH))
    parts["transcript_segments"].row = None

    with pytest.raises(ActivityGenerationError):
        service.generate(current_user(USER_A), ACTIVITY_ID)


def test_invalid_source_timestamps_fail_closed_for_dictation():
    lo = make_learning_object().model_copy(update={"start_ms": 900, "end_ms": 3100})
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION), learning_object=lo)

    with pytest.raises(ActivityGenerationError):
        service.generate(current_user(USER_A), ACTIVITY_ID)


def test_dictation_audio_context_is_trusted_source_window_not_arbitrary_url():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION))

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    audio = result.generated_activity.prompt_payload["audio"]
    assert audio["kind"] == "source_media_window"
    assert audio["provider"] == "youtube"
    assert audio["external_video_id"] == "yt-123"
    assert audio["video_id"] == str(VIDEO_ID)
    assert audio["transcript_segment_id"] == str(SEGMENT_ID)
    assert audio["start_ms"] == 1000
    assert audio["end_ms"] == 3000
    assert audio["availability"] == "available"
    assert "url" not in audio


def test_dictation_generation_fails_closed_without_supported_audio_provider():
    unsupported_video = make_video(source="vimeo", external_video_id="vimeo-123")
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.DICTATION), video=unsupported_video)

    with pytest.raises(ActivityGenerationError):
        service.generate(current_user(USER_A), ACTIVITY_ID)


def test_ai_provider_structured_response_parses_requested_model():
    provider = FakeLLMProvider(responses=[valid_mcq_output()])

    response = provider.generate_structured("prompt", LLMMCQActivity, system_prompt="system")

    assert response.question == "What does putting it off mean here?"
    assert provider.response_models == [LLMMCQActivity]
    assert provider.system_prompts == ["system"]


def test_ai_mcq_generation_uses_structured_provider_output():
    provider = FakeLLMProvider(responses=[valid_mcq_output()])
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    generated = result.generated_activity
    assert result.status == "generated"
    assert provider.calls == 1
    assert provider.response_models == [LLMMCQActivity]
    assert "put something off" in provider.prompts[0]
    assert "I kept putting it off." in provider.prompts[0]
    assert generated.activity_type == ActivityType.MCQ
    assert len(generated.prompt_payload["options"]) == 4
    assert generated.expected_response_payload == {
        "correct_option": 0,
        "correct_option_text": "delaying it",
        "source": "llm_proposed_structural_output",
    }
    assert generated.provenance["provider"] == "fake_llm"
    assert generated.provenance["model"] == "fake-model"
    assert generated.provenance["prompt_version"] == "mcq-v1"
    assert generated.provenance["source_learning_object_id"] == str(LO_ID)
    assert generated.provenance["source_concept_id"] == str(CONCEPT_ID)
    assert generated.provenance["evidence_policy"]["expected_response_type"] == "selected_option"
    assert result.metadata["payload_persistence"] == "not_applied"


def test_ai_mcq_generation_rejects_invalid_structure_after_bounded_retry():
    provider = FakeLLMProvider(responses=[valid_mcq_output(options=["A", "B", "C"])])
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generation_failed"
    assert result.generated_activity is None
    assert result.metadata["attempts"] == 1
    assert result.metadata["errors"] == ["ValidationError"]


def test_ai_mcq_generation_rejects_missing_question_and_bad_correct_option():
    with pytest.raises(ValidationError):
        LLMMCQActivity.model_validate(valid_mcq_output(question=""))
    with pytest.raises(ValidationError):
        LLMMCQActivity.model_validate(valid_mcq_output(correct_option=4))


def test_ai_cloze_generation_is_grounded_and_builds_expected_answer():
    provider = FakeLLMProvider(responses=[valid_cloze_output()])
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    generated = result.generated_activity
    assert result.status == "generated"
    assert provider.response_models == [LLMClozeActivity]
    assert generated.activity_type == ActivityType.CLOZE
    assert generated.prompt_payload["original_source_text"] == "I kept putting it off."
    assert generated.prompt_payload["cloze_text"] == "I kept ______ it off."
    assert generated.prompt_payload["target_span"] == "putting"
    assert generated.expected_response_payload == {
        "answer": "putting",
        "target_span": "putting",
        "source": "llm_proposed_structural_output",
    }
    assert generated.provenance["prompt_version"] == "cloze-v1"
    assert generated.provenance["source_transcript_segment_id"] == str(SEGMENT_ID)
    assert generated.provenance["evidence_policy"]["expected_response_type"] == "answer"


def test_ai_cloze_generation_rejects_untraceable_target_and_malformed_output():
    bad_target_provider = FakeLLMProvider(responses=[valid_cloze_output(target_span="banana", expected_answer="banana")])
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=bad_target_provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generation_failed"
    assert result.generated_activity is None
    assert result.metadata["errors"] == ["ActivityGenerationError"]

    with pytest.raises(ValidationError):
        LLMClozeActivity.model_validate(valid_cloze_output(target_span=""))


def test_ai_cloze_generation_requires_blank_marker():
    provider = FakeLLMProvider(responses=[valid_cloze_output(cloze_text="I kept putting it off.")])
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generation_failed"
    assert result.generated_activity is None


def test_ai_generation_retries_provider_error_once_then_succeeds():
    provider = FakeLLMProvider(
        responses=[valid_mcq_output()],
        failures=[LLMProviderError("temporary failure")],
    )
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        generator=AIActivityGenerator(provider=provider, max_retries=1),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generated"
    assert provider.calls == 2
    assert result.metadata["attempts"] == 2


def test_ai_generation_repeated_provider_failure_fails_closed():
    provider = FakeLLMProvider(
        failures=[LLMProviderError("timeout"), LLMProviderError("timeout"), LLMProviderError("timeout")]
    )
    service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        generator=AIActivityGenerator(provider=provider, max_retries=2),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generation_failed"
    assert result.generated_activity is None
    assert provider.calls == 3
    assert result.metadata["attempts"] == 3


def test_composite_generator_routes_dictation_to_deterministic_and_mcq_to_ai():
    provider = FakeLLMProvider(responses=[valid_mcq_output()])
    generator = CompositeActivityGenerator(
        deterministic=DeterministicActivityGenerator(),
        ai=AIActivityGenerator(provider=provider, max_retries=0),
    )
    dictation_service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.DICTATION),
        generator=generator,
    )
    mcq_service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        generator=generator,
    )

    dictation = dictation_service.generate(current_user(USER_A), ACTIVITY_ID)
    mcq = mcq_service.generate(current_user(USER_A), ACTIVITY_ID)

    assert dictation.generated_activity.generation_strategy.value == "deterministic"
    assert mcq.generated_activity.generation_strategy.value == "ai"
    assert provider.calls == 1


def test_deterministic_generator_does_not_hack_mcq_or_cloze_payloads():
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.MCQ))

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "deferred"
    assert result.generated_activity is None
    assert result.request.capability.status.value == "supported"


def test_base_generator_still_fails_explicitly():
    request = make_service(activity=make_activity(activity_type=ActivityType.WATCH))[0].build_request(current_user(USER_A), ACTIVITY_ID)

    from app.domain.services.activity_generation import ActivityGenerator, ActivityGenerationNotImplementedError

    with pytest.raises(ActivityGenerationNotImplementedError):
        ActivityGenerator().generate(request)


def test_no_database_writes_occur_during_request_construction():
    service, parts = make_service()

    service.inspect(current_user(USER_A), ACTIVITY_ID)

    assert parts["sessions"].upserts == 0
    assert parts["activities"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["concepts"].upserts == 0
    assert parts["transcript_segments"].upserts == 0
    assert parts["translations"].upserts == 0
    assert parts["romanizations"].upserts == 0


def test_ai_generation_does_not_write_database_or_mutate_session_activity():
    provider = FakeLLMProvider(responses=[valid_mcq_output()])
    activity = make_activity(activity_type=ActivityType.MCQ)
    original_activity = activity.model_copy(deep=True)
    service, parts = make_service(
        activity=activity,
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    result = service.generate(current_user(USER_A), ACTIVITY_ID)

    assert result.status == "generated"
    assert parts["activities"].row == original_activity
    assert parts["sessions"].upserts == 0
    assert parts["activities"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["concepts"].upserts == 0
    assert parts["transcript_segments"].upserts == 0
    assert parts["translations"].upserts == 0
    assert parts["romanizations"].upserts == 0


def validate_activity(service, generated_activity):
    validator = ActivityValidationService(generation_service=service)
    return validator.validate(current_user(USER_A), ACTIVITY_ID, generated_activity)


def mcq_validation_service(response=None):
    learning_object = make_learning_object(
        raw_ai_diagnostics={
            "enrichment": {
                "contextual_meaning": "to delay doing something",
                "explanation": "The expression means to delay an action.",
            }
        }
    )
    provider = FakeLLMProvider(responses=[response or valid_mcq_output(options=["delay", "finish", "lose", "repeat"])])
    service, parts = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        learning_object=learning_object,
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )
    return service, parts


def generated_for_validation(activity_type=ActivityType.DICTATION):
    service, _ = make_service(activity=make_activity(activity_type=activity_type))
    return service, service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity


def test_validation_accepts_valid_watch_notice_and_dictation_payloads():
    for activity_type in [ActivityType.WATCH, ActivityType.NOTICE, ActivityType.DICTATION]:
        service, generated = generated_for_validation(activity_type)

        result = validate_activity(service, generated)

        assert result.status.value == "valid"
        assert result.validated_activity is not None
        assert result.metadata["persistence"] == "not_applied"


def test_watch_validation_rejects_invalid_source_timestamp_and_expected_answer():
    service, generated = generated_for_validation(ActivityType.WATCH)
    bad_expected = generated.model_copy(deep=True, update={"expected_response_payload": {"answer": "hacked"}})
    bad_source = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                "source": {
                    **generated.prompt_payload["source"],
                    "transcript_segment_id": str(uuid4()),
                    "start_ms": 9,
                },
            },
        },
    )

    structural = validate_activity(service, bad_expected)
    grounded = validate_activity(service, bad_source)

    assert structural.status.value == "rejected"
    assert "watch_expected_response_not_allowed" in structural.reasons
    assert grounded.status.value == "rejected"
    assert "watch_transcript_segment_mismatch" in grounded.reasons
    assert "watch_timestamp_mismatch" in grounded.reasons
    assert structural.validated_activity is None


def test_notice_validation_rejects_ungrounded_and_synthetic_content():
    service, generated = generated_for_validation(ActivityType.NOTICE)
    broken = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                "explanation": "Synthetic new teaching copy",
                "source": {
                    **generated.prompt_payload["source"],
                    "evidence_text": "untrusted rewrite",
                },
            }
        },
    )

    result = validate_activity(service, broken)

    assert result.status.value == "rejected"
    assert "notice_synthetic_explanation_not_allowed" in result.reasons


def test_dictation_validation_rejects_answer_and_timestamp_mismatch():
    service, generated = generated_for_validation(ActivityType.DICTATION)
    broken = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                "source": {
                    **generated.prompt_payload["source"],
                    "end_ms": 9999,
                },
            },
            "expected_response_payload": {"text": "I changed it."},
        },
    )

    result = validate_activity(service, broken)

    assert result.status.value == "rejected"
    assert "dictation_timestamp_mismatch" in result.reasons


def test_mcq_validation_accepts_valid_source_grounded_payload():
    service, _ = mcq_validation_service()
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity

    result = validate_activity(service, generated)

    assert result.status.value == "valid"
    assert result.checks.structure.value == "passed"
    assert result.checks.source_grounding.value == "passed"
    assert result.checks.semantic_correctness.value == "passed"
    assert result.checks.evidence_policy.value == "passed"
    assert result.validated_activity.generated_activity == generated


@pytest.mark.parametrize(
    ("output", "reason"),
    [
        (valid_mcq_output(options=["delay", "finish", "lose"]), "mcq_wrong_option_count"),
        (valid_mcq_output(options=["delay", "delay", "lose", "repeat"]), "mcq_duplicate_options"),
        (valid_mcq_output(question=""), "mcq_empty_question"),
    ],
)
def test_mcq_validation_rejects_structural_errors(output, reason):
    service, _ = mcq_validation_service(valid_mcq_output(options=["delay", "finish", "lose", "repeat"]))
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    broken = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                **{key: value for key, value in output.items() if key in {"question", "options", "explanation"}},
            }
        },
    )

    result = validate_activity(service, broken)

    assert result.status.value == "rejected"
    assert reason in result.reasons


def test_mcq_validation_rejects_invalid_correct_index_ungrounded_question_and_bad_answer():
    service, _ = mcq_validation_service()
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    bad_index = generated.model_copy(deep=True, update={"expected_response_payload": {"correct_option": 9}})
    bad_question = generated.model_copy(
        deep=True,
        update={"prompt_payload": {**generated.prompt_payload, "question": "What color is the moon?"}},
    )
    bad_answer = generated.model_copy(deep=True, update={"expected_response_payload": {"correct_option": 1}})

    assert "mcq_invalid_correct_option" in validate_activity(service, bad_index).reasons
    assert "mcq_question_not_grounded" in validate_activity(service, bad_question).reasons
    assert "mcq_correct_answer_not_supported" in validate_activity(service, bad_answer).reasons


def test_mcq_validation_rejects_malformed_distractor_and_clear_language_mismatch():
    service, _ = mcq_validation_service()
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    malformed = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                "options": ["delay", "all of the above", "lose", "repeat"],
            }
        },
    )
    wrong_language = generated.model_copy(
        deep=True,
        update={"prompt_payload": {**generated.prompt_payload, "question": "What does putting it off mean here? 漢字"}},
    )

    semantic = validate_activity(service, malformed)
    grounding = validate_activity(service, wrong_language)

    assert semantic.status.value == "rejected"
    assert "mcq_malformed_distractor" in semantic.reasons
    assert grounding.status.value == "rejected"
    assert "language_mismatch" in grounding.reasons


def test_cloze_validation_accepts_valid_traceable_payload():
    service, generated = generated_for_validation(ActivityType.CLOZE)
    ai_service, _ = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=FakeLLMProvider(responses=[valid_cloze_output()]), max_retries=0),
    )
    generated = ai_service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity

    result = validate_activity(ai_service, generated)

    assert result.status.value == "valid"
    assert result.validated_activity is not None
    assert result.validated_activity.validation_version == "5g4-activity-validation"


@pytest.mark.parametrize(
    ("payload_updates", "expected_updates", "reason"),
    [
        ({"target_span": "banana"}, {"answer": "banana"}, "cloze_target_not_grounded"),
        ({}, {"answer": "wrong"}, "cloze_expected_answer_mismatch"),
        ({"original_source_text": "I kept delaying it."}, {}, "cloze_source_mismatch"),
        ({"cloze_text": "I kept ______ it today."}, {}, "cloze_unrelated_text_mutation"),
        ({"target_span": ""}, {}, "cloze_empty_target_span"),
    ],
)
def test_cloze_validation_rejects_bad_payloads(payload_updates, expected_updates, reason):
    service = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=FakeLLMProvider(responses=[valid_cloze_output()]), max_retries=0),
    )[0]
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    broken = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {**generated.prompt_payload, **payload_updates},
            "expected_response_payload": {**generated.expected_response_payload, **expected_updates},
        },
    )

    result = validate_activity(service, broken)

    assert result.status.value == "rejected"
    assert reason in result.reasons


def test_cloze_validation_rejects_ambiguous_target_and_wrong_language():
    repeated_segment = make_segment().model_copy(update={"text": "I put it off and put it away."})
    learning_object = make_learning_object(evidence_text="I put it off and put it away.")
    service, parts = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        learning_object=learning_object,
        generator=AIActivityGenerator(
            provider=FakeLLMProvider(
                responses=[
                    valid_cloze_output(
                        original_source_text="I put it off and put it away.",
                        cloze_text="I ______ it off and put it away.",
                        target_span="put",
                        expected_answer="put",
                    )
                ]
            ),
            max_retries=0,
        ),
    )
    parts["transcript_segments"].row = repeated_segment
    ambiguous = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity

    result = validate_activity(service, ambiguous)

    assert result.status.value == "rejected"
    assert "cloze_target_ambiguous" in result.reasons

    normal_service = make_service(
        activity=make_activity(activity_type=ActivityType.CLOZE),
        generator=AIActivityGenerator(provider=FakeLLMProvider(responses=[valid_cloze_output()]), max_retries=0),
    )[0]
    generated = normal_service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    wrong_language = generated.model_copy(
        deep=True,
        update={"prompt_payload": {**generated.prompt_payload, "original_source_text": "漢字"}},
    )

    assert "language_mismatch" in validate_activity(normal_service, wrong_language).reasons


def test_validation_rejects_client_identity_and_source_overrides():
    service, generated = generated_for_validation(ActivityType.DICTATION)
    broken = generated.model_copy(
        deep=True,
        update={
            "session_activity_id": uuid4(),
            "activity_type": ActivityType.MCQ,
            "provenance": {
                **generated.provenance,
                "source_learning_object_id": str(uuid4()),
                "source_concept_id": str(uuid4()),
            },
        },
    )

    result = validate_activity(service, broken)

    assert result.status.value == "rejected"
    assert "session_activity_id_mismatch" in result.reasons
    assert "activity_type_mismatch" in result.reasons
    assert "provenance_source_learning_object_id_mismatch" in result.reasons
    assert "provenance_source_concept_id_mismatch" in result.reasons


def test_validation_rejects_cross_user_access_before_payload_trust():
    service, generated = generated_for_validation(ActivityType.DICTATION)
    validator = ActivityValidationService(generation_service=service)

    with pytest.raises(Exception):
        validator.validate(current_user(USER_B), ACTIVITY_ID, generated)


def test_validation_does_not_write_or_mutate_session_activity():
    service, parts = mcq_validation_service()
    generated = service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    original_activity = parts["activities"].row.model_copy(deep=True)

    result = validate_activity(service, generated)

    assert result.status.value == "valid"
    assert parts["activities"].row == original_activity
    assert parts["sessions"].upserts == 0
    assert parts["activities"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["concepts"].upserts == 0
    assert parts["transcript_segments"].upserts == 0
    assert parts["translations"].upserts == 0
    assert parts["romanizations"].upserts == 0


def validated_activity_for(service, generated_activity):
    validation = validate_activity(service, generated_activity)
    assert validation.validated_activity is not None
    return validation.validated_activity


def persist_validated(service, parts, validated_activity):
    persistence = ActivityPersistenceService(generation_service=service, activities=parts["activities"])
    return persistence.persist(
        current_user(USER_A),
        ACTIVITY_ID,
        PersistActivityRequest(validated_activity=validated_activity),
    )


def generated_supported_activity(activity_type):
    if activity_type == ActivityType.MCQ:
        service, parts = mcq_validation_service()
        return service, parts, service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    if activity_type == ActivityType.CLOZE:
        service, parts = make_service(
            activity=make_activity(activity_type=ActivityType.CLOZE),
            generator=AIActivityGenerator(provider=FakeLLMProvider(responses=[valid_cloze_output()]), max_retries=0),
        )
        return service, parts, service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity
    service, parts = make_service(activity=make_activity(activity_type=activity_type))
    return service, parts, service.generate(current_user(USER_A), ACTIVITY_ID).generated_activity


@pytest.mark.parametrize(
    "activity_type",
    [ActivityType.WATCH, ActivityType.NOTICE, ActivityType.DICTATION, ActivityType.MCQ, ActivityType.CLOZE],
)
def test_persistence_accepts_only_validated_activity_and_persists_supported_payloads(activity_type):
    service, parts, generated = generated_supported_activity(activity_type)
    validated = validated_activity_for(service, generated)

    result = persist_validated(service, parts, validated)

    assert result.status.value == "persisted"
    assert result.session_activity_id == ACTIVITY_ID
    assert result.activity_type == activity_type
    assert parts["activities"].materialize_calls == 1
    assert parts["activities"].row.status == "active"
    assert parts["activities"].row.prompt_payload == result.persisted_activity.prompt_payload
    assert parts["activities"].row.expected_response_payload == result.persisted_activity.expected_response_payload
    assert parts["activities"].row.activity_type == activity_type
    assert parts["activities"].row.learning_object_id == LO_ID
    assert parts["activities"].row.concept_id == CONCEPT_ID
    assert "_materialization" in result.persisted_activity.prompt_payload


def test_persistence_reuses_identical_materialized_payload():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    persistence = ActivityPersistenceService(generation_service=service, activities=parts["activities"])

    first = persistence.persist(current_user(USER_A), ACTIVITY_ID, PersistActivityRequest(validated_activity=validated))
    second = persistence.persist(current_user(USER_A), ACTIVITY_ID, PersistActivityRequest(validated_activity=validated))
    third = persistence.persist(current_user(USER_A), ACTIVITY_ID, PersistActivityRequest(validated_activity=validated))

    assert first.status.value == "persisted"
    assert second.status.value == "reused"
    assert third.status.value == "reused"
    assert parts["activities"].materialize_calls == 1


def test_persistence_reuses_canonical_winner_on_different_second_materialization():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    first = persist_validated(service, parts, validated)
    changed_generated = generated.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **generated.prompt_payload,
                "source": {
                    **generated.prompt_payload["source"],
                    "audio": "changed",
                },
            }
        },
    )
    changed_validated = validated.model_copy(deep=True, update={"generated_activity": changed_generated})

    second = persist_validated(service, parts, changed_validated)

    assert first.status.value == "persisted"
    assert second.status.value == "reused"
    assert second.persisted_activity == first.persisted_activity
    assert parts["activities"].materialize_calls == 1


def test_persistence_request_rejects_raw_generated_activity():
    _, _, generated = generated_supported_activity(ActivityType.DICTATION)

    with pytest.raises(ValidationError):
        PersistActivityRequest.model_validate({"generated_activity": generated.model_dump(mode="json")})


def test_persistence_rejects_wrong_owner_wrong_type_and_source_overrides():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    persistence = ActivityPersistenceService(generation_service=service, activities=parts["activities"])

    with pytest.raises(ActivityPersistenceError):
        persistence.persist(current_user(USER_B), ACTIVITY_ID, PersistActivityRequest(validated_activity=validated))

    wrong_type = validated.model_copy(
        deep=True,
        update={"generated_activity": generated.model_copy(update={"activity_type": ActivityType.MCQ})},
    )
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, wrong_type)

    wrong_source = validated.model_copy(
        deep=True,
        update={
            "generated_activity": generated.model_copy(
                deep=True,
                update={"provenance": {**generated.provenance, "source_learning_object_id": str(uuid4())}},
            )
        },
    )
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, wrong_source)


def test_persistence_rejects_expected_answer_and_validation_version_tampering():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    bad_answer = validated.model_copy(
        deep=True,
        update={
            "generated_activity": generated.model_copy(
                deep=True,
                update={"expected_response_payload": {"text": "client replacement"}},
            )
        },
    )
    bad_version = validated.model_copy(update={"validation_version": "fake"})

    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, bad_answer)
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, bad_version)


def test_persistence_rejects_missing_source_concept_transcript_and_language_mismatch():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    parts["learning_objects"].row = None
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, validated)

    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    parts["concepts"].row = None
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, validated)

    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    parts["transcript_segments"].row = None
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, validated)

    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    parts["concepts"].row = make_concept(language_code="ja")
    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, validated)


def test_persistence_repository_failure_has_no_partial_success_response():
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validated = validated_activity_for(service, generated)
    parts["activities"].fail_update = True

    with pytest.raises(ActivityPersistenceError):
        persist_validated(service, parts, validated)


def test_persistence_does_not_regenerate_revalidate_or_mutate_learner_state():
    service, parts, generated = generated_supported_activity(ActivityType.MCQ)
    validated = validated_activity_for(service, generated)
    original_calls = service.generator.provider.calls

    result = persist_validated(service, parts, validated)

    assert result.status.value == "persisted"
    assert service.generator.provider.calls == original_calls
    assert parts["sessions"].upserts == 0
    assert parts["activities"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["concepts"].upserts == 0
    assert parts["transcript_segments"].upserts == 0
    assert parts["translations"].upserts == 0
    assert parts["romanizations"].upserts == 0


def materialized_supported_activity(activity_type):
    service, parts, generated = generated_supported_activity(activity_type)
    validated = validated_activity_for(service, generated)
    persisted = persist_validated(service, parts, validated)
    assert persisted.status.value == "persisted"
    return service, parts, parts["activities"].row


def execute_activity(service):
    return ExecutionDeliveryService(generation_service=service).get_execution(current_user(USER_A), ACTIVITY_ID)


def serialized_execution(result: ActivityExecutionResult) -> str:
    return str(result.model_dump(mode="json"))


def assert_no_answer_leakage(result: ActivityExecutionResult):
    body = serialized_execution(result)
    for forbidden in [
        "correct_option",
        "expected_answer",
        "expected_response",
        "target_span",
        "assessment",
        "mastery",
        "skill_state",
        "validator",
        "raw_ai_diagnostics",
        "prompt_version",
        "model",
        "internal_provenance",
    ]:
        assert forbidden not in body


def assert_no_dictation_answer_in_response(body: dict):
    serialized = str(body)
    assert "I kept putting it off." not in serialized
    for forbidden in [
        "request",
        "generated_activity",
        "validated_activity",
        "persisted_activity",
        "expected_response_payload",
        "expected_response",
        "expected_answer",
        "transcript_segment",
        "source_text",
    ]:
        assert forbidden not in serialized


@pytest.mark.parametrize(
    "activity_type",
    [ActivityType.WATCH, ActivityType.NOTICE, ActivityType.DICTATION, ActivityType.MCQ, ActivityType.CLOZE],
)
def test_execution_delivery_supports_materialized_activity_types_without_raw_payload(activity_type):
    service, parts, activity = materialized_supported_activity(activity_type)

    result = execute_activity(service)

    assert result.status == "ready"
    assert result.activity.session_activity_id == ACTIVITY_ID
    assert result.activity.activity_type == activity_type
    assert result.activity.learning_object_id == LO_ID
    assert result.activity.language_code == "en"
    assert "prompt_payload" not in serialized_execution(result)
    assert "expected_response_payload" not in serialized_execution(result)
    assert_no_answer_leakage(result)
    assert parts["activities"].materialize_calls == 1


def test_watch_execution_contains_safe_source_timing_and_text():
    service, _, _ = materialized_supported_activity(ActivityType.WATCH)

    result = execute_activity(service)

    execution = result.activity.execution
    assert execution.start_ms == 1000
    assert execution.end_ms == 3000
    assert execution.transcript_text == "I kept putting it off."


def test_notice_execution_contains_safe_context_and_concept_display():
    service, _, _ = materialized_supported_activity(ActivityType.NOTICE)

    result = execute_activity(service)

    execution = result.activity.execution
    assert execution.evidence_text == "I kept putting it off."
    assert execution.previous_context == "I had homework."
    assert execution.next_context == "Then I rushed."
    assert execution.concept_display == {
        "canonical_text": "put something off",
        "normalized_text": "put something off",
        "type": "phrasal_verb",
    }


def test_dictation_execution_never_exposes_expected_transcript_answer():
    service, _, _ = materialized_supported_activity(ActivityType.DICTATION)

    result = execute_activity(service)

    execution = result.activity.execution
    assert execution.prompt == "Type what you hear."
    assert execution.start_ms == 1000
    assert execution.end_ms == 3000
    assert execution.audio.kind.value == "source_media_window"
    assert execution.audio.provider == "youtube"
    assert execution.audio.external_video_id == "yt-123"
    assert execution.audio.start_ms == 1000
    assert execution.audio.end_ms == 3000
    assert "I kept putting it off." not in serialized_execution(result)
    assert "transcript_segment_id" not in serialized_execution(result)
    assert str(VIDEO_ID) not in serialized_execution(result)
    assert_no_answer_leakage(result)


def test_mcq_execution_never_exposes_correct_option():
    service, _, _ = materialized_supported_activity(ActivityType.MCQ)

    result = execute_activity(service)

    execution = result.activity.execution
    assert execution.question == "What does putting it off mean here?"
    assert execution.options == ["delay", "finish", "lose", "repeat"]
    assert_no_answer_leakage(result)


def test_cloze_execution_never_exposes_expected_answer_or_target_span():
    service, _, _ = materialized_supported_activity(ActivityType.CLOZE)

    result = execute_activity(service)

    execution = result.activity.execution
    assert execution.cloze_text == "I kept ______ it off."
    assert "putting" not in serialized_execution(result)
    assert_no_answer_leakage(result)


def test_execution_rejects_unmaterialized_activity_without_auto_generation_validation_or_persistence():
    provider = FakeLLMProvider(responses=[valid_mcq_output(options=["delay", "finish", "lose", "repeat"])])
    service, parts = make_service(
        activity=make_activity(activity_type=ActivityType.MCQ),
        learning_object=make_learning_object(
            raw_ai_diagnostics={"enrichment": {"contextual_meaning": "to delay doing something"}}
        ),
        generator=AIActivityGenerator(provider=provider, max_retries=0),
    )

    with pytest.raises(ActivityExecutionError) as exc:
        execute_activity(service)

    assert str(exc.value) == "activity_not_materialized"
    assert provider.calls == 0
    assert parts["activities"].materialize_calls == 0


def test_execution_rejects_cross_user_access_and_ignores_client_identity():
    service, _, _ = materialized_supported_activity(ActivityType.MCQ)

    with pytest.raises(ActivityExecutionError):
        ExecutionDeliveryService(generation_service=service).get_execution(current_user(USER_B), ACTIVITY_ID)


def test_execution_rejects_activity_type_payload_mismatch_and_bad_source_chain():
    service, parts, activity = materialized_supported_activity(ActivityType.MCQ)
    parts["activities"].row = activity.model_copy(
        deep=True,
        update={"prompt_payload": {**activity.prompt_payload, "activity_kind": "cloze"}},
    )
    with pytest.raises(ActivityExecutionError) as exc:
        execute_activity(service)
    assert str(exc.value) == "inconsistent_persisted_activity_type"

    service, parts, activity = materialized_supported_activity(ActivityType.MCQ)
    materialization = activity.prompt_payload["_materialization"]
    parts["activities"].row = activity.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **activity.prompt_payload,
                "_materialization": {
                    **materialization,
                    "provenance": {
                        **materialization["provenance"],
                        "source_learning_object_id": str(uuid4()),
                    },
                },
            }
        },
    )
    with pytest.raises(ActivityExecutionError) as exc:
        execute_activity(service)
    assert str(exc.value) == "persisted_source_chain_mismatch"


def test_execution_rejects_malformed_persisted_payload_and_language_mismatch():
    service, parts, activity = materialized_supported_activity(ActivityType.MCQ)
    parts["activities"].row = activity.model_copy(deep=True, update={"prompt_payload": {"activity_kind": "mcq"}})
    with pytest.raises(ActivityExecutionError) as exc:
        execute_activity(service)
    assert str(exc.value) == "malformed_persisted_payload"

    service, parts, activity = materialized_supported_activity(ActivityType.MCQ)
    materialization = activity.prompt_payload["_materialization"]
    parts["activities"].row = activity.model_copy(
        deep=True,
        update={
            "prompt_payload": {
                **activity.prompt_payload,
                "_materialization": {
                    **materialization,
                    "provenance": {**materialization["provenance"], "language_code": "ja"},
                },
            }
        },
    )
    with pytest.raises(ActivityExecutionError) as exc:
        execute_activity(service)
    assert str(exc.value) == "persisted_language_mismatch"


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointService:
    def __init__(self):
        self.service, _ = make_service()
        self.last_user = None

    def inspect(self, current_user_arg, session_activity_id):
        self.last_user = current_user_arg
        return self.service.inspect(current_user_arg, session_activity_id)

    def generate(self, current_user_arg, session_activity_id):
        self.last_user = current_user_arg
        return self.service.generate(current_user_arg, session_activity_id)

    def validate(self, current_user_arg, session_activity_id, generated_activity):
        self.last_user = current_user_arg
        return ActivityValidationService(generation_service=self.service).validate(
            current_user_arg,
            session_activity_id,
            generated_activity,
        )


class FakePersistenceEndpointService:
    def __init__(self, service, parts):
        self.service = ActivityPersistenceService(generation_service=service, activities=parts["activities"])
        self.last_user = None
        self.last_request = None

    def persist(self, current_user_arg, session_activity_id, request):
        self.last_user = current_user_arg
        self.last_request = request
        return self.service.persist(current_user_arg, session_activity_id, request)


class FakeExecutionEndpointService:
    def __init__(self, service):
        self.service = ExecutionDeliveryService(generation_service=service)
        self.last_user = None

    def get_execution(self, current_user_arg, session_activity_id):
        self.last_user = current_user_arg
        return self.service.get_execution(current_user_arg, session_activity_id)


def test_generation_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/generation")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_generation_endpoint_uses_current_user_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_generation_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/generation?user_id={USER_B}&session_activity_id={uuid4()}&learning_object_id={uuid4()}&concept_id={uuid4()}&source_text=hacked&expected_answer=hacked&language=ja&mastery=0&score=1&relevance=1",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["session_activity_id"] == str(ACTIVITY_ID)
    assert body["activity_type"] == "mcq"
    assert body["generated"] is False
    assert body["metadata"]["client_safe"] is True
    assert body["metadata"]["trusted_context_exposed"] is False
    assert "hacked" not in str(body)
    assert_no_dictation_answer_in_response(body)
    app.dependency_overrides.clear()


def test_generation_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/generation",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_generate_endpoint_uses_current_user_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    fake.service.activities.row = make_activity(activity_type=ActivityType.DICTATION)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_generation_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/generate?user_id={USER_B}&session_activity_id={uuid4()}&learning_object_id={uuid4()}&concept_id={uuid4()}&source_text=hacked&expected_response=hacked&timestamps=0&difficulty=0&mastery=0&score=1&relevance=1",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["session_activity_id"] == str(ACTIVITY_ID)
    assert body["activity_type"] == "dictation"
    assert body["generated"] is True
    assert body["metadata"]["answer_exposed"] is False
    assert "hacked" not in str(body)
    assert_no_dictation_answer_in_response(body)
    app.dependency_overrides.clear()


def test_validation_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    _, generated = generated_for_validation(ActivityType.DICTATION)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/validate",
        json={"generated_activity": generated.model_dump(mode="json")},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_validation_endpoint_uses_current_user_and_ignores_query_overrides():
    app.dependency_overrides.clear()
    service, generated = generated_for_validation(ActivityType.DICTATION)
    fake = FakeEndpointService()
    fake.service = service
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_validation_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/validate?user_id={USER_B}&source_text=hacked&expected_answer=hacked&language=ja&evidence_policy=hacked",
        json={"generated_activity": generated.model_dump(mode="json")},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["status"] == "valid"
    assert body["session_activity_id"] == str(ACTIVITY_ID)
    assert body["activity_type"] == "dictation"
    assert body["validated"] is True
    assert body["metadata"]["client_safe"] is True
    assert "hacked" not in str(body)
    assert_no_dictation_answer_in_response(body)
    app.dependency_overrides.clear()


def test_persist_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    _, _, generated = generated_supported_activity(ActivityType.DICTATION)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/persist",
        json={"generated_activity": generated.model_dump(mode="json")},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_persist_endpoint_validates_then_persists_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    validation_service = FakeEndpointService()
    validation_service.service = service
    persistence_service = FakePersistenceEndpointService(service, parts)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_validation_service] = lambda: validation_service
    app.dependency_overrides[get_activity_persistence_service] = lambda: persistence_service
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/persist?user_id={USER_B}&learning_object_id={uuid4()}&concept_id={uuid4()}&expected_answer=hacked&evidence_policy=mastery",
        json={"generated_activity": generated.model_dump(mode="json")},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert validation_service.last_user.id == USER_A
    assert persistence_service.last_user.id == USER_A
    assert isinstance(persistence_service.last_request, PersistActivityRequest)
    body = response.json()
    assert body["status"] == "persisted"
    assert body["session_activity_id"] == str(ACTIVITY_ID)
    assert body["activity_type"] == "dictation"
    assert body["persisted"] is True
    assert body["metadata"]["answer_exposed"] is False
    assert "hacked" not in str(body)
    assert_no_dictation_answer_in_response(body)
    app.dependency_overrides.clear()


def test_persist_endpoint_rejects_invalid_generated_activity():
    app.dependency_overrides.clear()
    service, parts, generated = generated_supported_activity(ActivityType.DICTATION)
    invalid = generated.model_copy(deep=True, update={"expected_response_payload": {"text": "wrong"}})
    validation_service = FakeEndpointService()
    validation_service.service = service
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_validation_service] = lambda: validation_service
    app.dependency_overrides[get_activity_persistence_service] = lambda: FakePersistenceEndpointService(service, parts)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/persist",
        json={"generated_activity": invalid.model_dump(mode="json")},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    app.dependency_overrides.clear()


def test_execute_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/execute")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_execute_endpoint_uses_current_user_ignores_overrides_and_leaks_no_answers():
    app.dependency_overrides.clear()
    service, _, _ = materialized_supported_activity(ActivityType.MCQ)
    fake = FakeExecutionEndpointService(service)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_execution_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/execute?user_id={USER_B}&language_code=ja&activity_type=cloze&expected_answer=hacked",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    body_text = str(body)
    assert body["status"] == "ready"
    assert body["activity"]["activity_type"] == "mcq"
    assert body["activity"]["execution"]["options"] == ["delay", "finish", "lose", "repeat"]
    for forbidden in [
        "correct_option",
        "expected_answer",
        "expected_response",
        "target_span",
        "validator",
        "raw_ai_diagnostics",
        "prompt_version",
        "model",
        "hacked",
    ]:
        assert forbidden not in body_text
    app.dependency_overrides.clear()


def test_execute_endpoint_returns_error_for_unmaterialized_activity():
    app.dependency_overrides.clear()
    service, _ = make_service(activity=make_activity(activity_type=ActivityType.WATCH))
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_execution_service] = lambda: FakeExecutionEndpointService(service)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/execute",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "activity_not_materialized"
    app.dependency_overrides.clear()


def test_no_legacy_ai_assessment_or_review_access_in_activity_generation_source():
    source = Path("app/domain/services/activity_generation.py").read_text()

    assert "public." not in source
    assert ".schema(\"public\")" not in source
    assert "ReviewState" not in source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()
    assert "OpenAI" not in source
    assert "Attempt" not in source
    assert "Assessment" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source


def test_write_path_audit_for_activity_generation_source():
    source = Path("app/domain/services/activity_generation.py").read_text()

    assert ".insert(" not in source
    assert ".upsert" not in source
    assert ".update(" not in source
    assert ".delete(" not in source
    assert "create_for_user" not in source
    assert "create_many" not in source


def test_deterministic_generator_has_no_llm_fallback_or_persistence_hooks():
    source = Path("app/domain/services/activity_generation.py").read_text()

    assert "DeterministicActivityGenerator" in source
    assert "ChatCompletion" not in source
    assert "responses.create" not in source
    assert "supabase" not in source.casefold()


def test_activity_validation_source_has_no_write_or_legacy_paths():
    source = Path("app/domain/services/activity_validation.py").read_text()

    assert ".insert(" not in source
    assert ".upsert" not in source
    assert ".update(" not in source
    assert ".delete(" not in source
    assert "public." not in source
    assert ".schema(\"public\")" not in source
    assert "ReviewState" not in source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()
    assert "Neo4j" not in source
    assert "Attempt" not in source
    assert "Assessment" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source


def test_activity_persistence_write_path_and_legacy_audit():
    persistence_source = Path("app/domain/services/activity_persistence.py").read_text()
    repository_source = Path("app/repositories/v3/session_activities.py").read_text()
    router_source = Path("app/api/routers/v3_learner.py").read_text()
    generation_source = Path("app/domain/services/activity_generation.py").read_text()
    validation_source = Path("app/domain/services/activity_validation.py").read_text()

    assert "ValidatedActivity" in persistence_source
    assert "materialize_if_absent" in persistence_source
    assert "update_materialized_payload" not in repository_source
    assert 'self.client.schema(self.schema).rpc("materialize_session_activity_if_absent"' in repository_source
    assert ".update(" in repository_source
    assert "service.persist" in router_source
    assert "supabase_service" not in router_source.split("def persist_validated_activity")[1].split("@router.get")[0]
    assert ".insert(" not in persistence_source
    assert ".upsert" not in persistence_source
    assert ".delete(" not in persistence_source
    assert ".update(" not in generation_source
    assert ".update(" not in validation_source
    for forbidden in ["public.", "legacy", "saved_words", "flashcards", "vocabulary_master", "user_vocabulary_progress"]:
        assert forbidden not in persistence_source
        assert forbidden not in repository_source


def test_activity_execution_source_is_read_only_and_legacy_isolated():
    execution_source = Path("app/domain/services/activity_execution.py").read_text()
    model_source = Path("app/domain/models/activity_execution.py").read_text()
    router_block = Path("app/api/routers/v3_learner.py").read_text().split("def get_activity_execution")[1]
    route_block = Path("app/api/routers/v3_learner.py").read_text().split("def get_activity_execution(")[1].split("@router.post")[0]

    for source in [execution_source, model_source, route_block]:
        assert ".insert(" not in source
        assert ".upsert" not in source
        assert ".update(" not in source
        assert ".delete(" not in source
        assert "ActivityGenerator" not in source
        assert "ActivityValidationService" not in source
        assert "ActivityPersistenceService" not in source
        assert "Attempt" not in source
        assert "Assessment" not in source
        assert "MasteryUpdater" not in source
        assert "SkillAggregator" not in source
        assert "ReviewState" not in source
        assert "review_states" not in source
        assert "fsrs" not in source.casefold()
    for forbidden in ["public.", "legacy", "saved_words", "flashcards", "vocabulary_master", "user_vocabulary_progress"]:
        assert forbidden not in execution_source
        assert forbidden not in model_source
    assert "service.get_execution" in route_block


def test_validation_route_is_registered():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/session-activities/{session_activity_id}/validate" in paths


def test_persistence_route_is_registered():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/session-activities/{session_activity_id}/persist" in paths


def test_execution_route_is_registered():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/session-activities/{session_activity_id}/execute" in paths

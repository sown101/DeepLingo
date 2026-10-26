from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.modules.learning.domain.activity import ActivityGenerationRequest, GenerationContext
from app.modules.learning.domain.persistence import PersistActivityRequest
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.content.domain.catalog import TranscriptSegment, VideoTranscript
from app.modules.learning.application.execution import _cloze_execution
from app.modules.learning.application.generation import AIActivityGenerator
from app.modules.learning.domain.activity_builders import (
    ActivityCapabilityRegistry,
    CompositeActivityGenerator,
    DeterministicActivityGenerator,
    VIDEO_CLOZE_GENERATION_VERSION,
)
from app.modules.learning.application.validation import ActivityValidationService
from app.modules.learning.application.persistence import ActivityPersistenceService
from app.modules.learning.domain.video_cloze import video_cloze_span


def request_for(
    source: str,
    target: str,
    *,
    occurrence: int = 1,
    concept_id=None,
    sense: str = "contextual sense",
    video_learning: bool = True,
    start_override: int | None = None,
    end_override: int | None = None,
):
    user_id, session_id, activity_id = uuid4(), uuid4(), uuid4()
    concept_id = concept_id or uuid4()
    segment_id, transcript_id, video_id, object_id = uuid4(), uuid4(), uuid4(), uuid4()
    if start_override is not None:
        start = start_override
    else:
        start = -1
        for _ in range(occurrence):
            start = source.find(target, start + 1)
            if start < 0:
                raise ValueError("Target occurrence absent from test source")
    end = end_override if end_override is not None else start + len(target)
    segment = TranscriptSegment(
        id=segment_id, transcript_id=transcript_id,
        sequence_number=1, start_ms=0, end_ms=3000, text=source,
    )
    learning_object = LearningObject(
        id=object_id, concept_id=concept_id, video_id=video_id,
        transcript_segment_id=segment_id, evidence_text=target,
        start_codepoint=start if start_override is None else start_override,
        end_codepoint=end if end_override is None else end_override,
        start_ms=0, end_ms=3000,
    )
    concept = Concept(
        id=concept_id, language_code="en", type=ConceptType.VOCABULARY,
        canonical_text=target, normalized_text=target.casefold(), sense_key=sense,
    )
    session = LearningSession(
        id=session_id, user_id=user_id, language_code="en",
        type="practice" if video_learning else "review",
        goal={"origin": "video_learning"} if video_learning else {"origin": "review"},
    )
    activity = SessionActivity(
        id=activity_id, session_id=session_id, concept_id=concept_id,
        learning_object_id=object_id, activity_type=ActivityType.CLOZE, position=1,
    )
    capability = ActivityCapabilityRegistry().resolve(ActivityType.CLOZE, video_learning=video_learning)
    context = GenerationContext(
        user_id=user_id, session=session, session_activity=activity,
        learning_object=learning_object, concept=concept,
        transcript_segment=segment,
        transcript=VideoTranscript(
            id=transcript_id, video_id=video_id, language_code="en", is_original=True,
        ),
        evidence_policy=capability.evidence_policy,
    )
    return ActivityGenerationRequest(
        user_id=user_id, session_activity_id=activity_id, activity_type=ActivityType.CLOZE,
        language_code="en", learning_object_id=object_id,
        concept_id=concept_id, context=context, capability=capability,
    )


def generate_and_validate(request):
    ai = Mock()
    generated = CompositeActivityGenerator(
        deterministic=DeterministicActivityGenerator(), ai=ai,
    ).generate(request).generated_activity
    assert generated is not None
    ai.generate.assert_not_called()
    result = ActivityValidationService(
        generation_service=SimpleNamespace(build_request=lambda _user, _id: request),
    ).validate(CurrentUser(id=request.user_id, role="authenticated", claims={}),
               request.session_activity_id, generated)
    assert result.status.value == "valid", result.reasons
    return generated


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        ("I paused here.", "paused", "I ______ here."),
        ("I kept putting it off.", "putting it off", "I kept ______."),
        ("Stay civil, please.", "civil", "Stay ______, please."),
        ("😀 Café is open.", "Café", "😀 ______ is open."),
        ("She writes a paper.", "writes a paper", "She ______."),
    ],
)
def test_video_cloze_exact_span_shapes(source, target, expected):
    request = request_for(source, target)
    generated = generate_and_validate(request)
    assert generated.prompt_payload["cloze_text"] == expected
    assert generated.expected_response_payload["answer"] == target
    assert generated.generation_version == VIDEO_CLOZE_GENERATION_VERSION
    delivered = _cloze_execution(generated.prompt_payload).model_dump(mode="json")
    assert delivered == {"cloze_text": expected}
    assert "answer" not in delivered and "target_span" not in delivered


def test_repeated_occurrence_blanks_only_selected_codepoint_span():
    request = request_for(
        "I put it off, then put it off again.", "put it off",
        occurrence=2, start_override=19, end_override=29,
    )
    generated = generate_and_validate(request)
    assert generated.prompt_payload["cloze_text"] == "I put it off, then ______ again."
    source = generated.prompt_payload["source"]
    assert source["start_codepoint"] == 19 and source["end_codepoint"] == 29


def test_polysemy_keeps_concept_identity_for_same_visible_answer():
    river = request_for("The bank was quiet.", "bank", sense="river edge")
    finance = request_for("The bank was quiet.", "bank", sense="financial institution")
    first = generate_and_validate(river)
    second = generate_and_validate(finance)
    assert first.expected_response_payload["answer"] == second.expected_response_payload["answer"]
    assert first.provenance["source_concept_id"] != second.provenance["source_concept_id"]


@pytest.mark.parametrize(
    ("source", "target", "start", "end"),
    [
        ("whole", "whole", None, None),
        ("word.", "word", None, None),
        ("I write.", "write", 1, None),
        ("I write.", "write", None, 50),
        ("I ______ write.", "write", None, None),
        ("e\u0301 is here.", "\u0301", None, None),
    ],
)
def test_non_executable_or_malformed_span_is_rejected(source, target, start, end):
    request = request_for(source, target, start_override=start, end_override=end)
    assert video_cloze_span(request.context.learning_object, request.context.transcript_segment) is None


def test_review_origin_cloze_remains_on_existing_ai_generator():
    request = request_for("I kept putting it off.", "putting it off", video_learning=False)
    assert request.capability.allowed_future_strategies[0].value == "ai"
    ai = Mock()
    CompositeActivityGenerator(deterministic=DeterministicActivityGenerator(), ai=ai).generate(request)
    ai.generate.assert_called_once_with(request)


def test_video_cloze_never_calls_ai_generator_even_if_invoked_directly():
    request = request_for("I kept putting it off.", "putting it off")
    provider = Mock()
    result = AIActivityGenerator(provider=provider).generate(request)
    assert result.status == "deferred"
    provider.generate_structured.assert_not_called()


def test_deterministic_cloze_materialization_retry_reuses_same_payload():
    request = request_for("She writes a paper.", "writes a paper")
    generated = generate_and_validate(request)

    class Activities:
        row = request.context.session_activity
        updates = 0

        def update_materialized_payload(self, *, activity_id, prompt_payload, expected_response_payload, status):
            assert activity_id == self.row.id
            self.updates += 1
            self.row = self.row.model_copy(update={
                "prompt_payload": prompt_payload,
                "expected_response_payload": expected_response_payload,
                "status": status,
            })
            return self.row

    activities = Activities()
    activities.materialize_if_absent = lambda **kwargs: (activities.update_materialized_payload(
        activity_id=kwargs["activity_id"], prompt_payload=kwargs["prompt_payload"],
        expected_response_payload=kwargs["expected_response_payload"], status="active",
    ), True)
    generation_service = SimpleNamespace(build_request=lambda _user, _id: request.model_copy(update={
        "context": request.context.model_copy(update={"session_activity": activities.row}),
    }))
    validator = ActivityValidationService(generation_service=generation_service)
    user = CurrentUser(id=request.user_id, role="authenticated", claims={})
    validated = validator.validate(user, request.session_activity_id, generated).validated_activity
    assert validated is not None
    persistence = ActivityPersistenceService(generation_service=generation_service, activities=activities)
    first = persistence.persist(user, request.session_activity_id, PersistActivityRequest(validated_activity=validated))
    second = persistence.persist(user, request.session_activity_id, PersistActivityRequest(validated_activity=validated))
    assert first.status.value == "persisted"
    assert second.status.value == "reused"
    assert activities.updates == 1
    assert activities.row.expected_response_payload["answer"] == "writes a paper"

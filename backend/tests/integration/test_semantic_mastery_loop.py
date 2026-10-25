from __future__ import annotations
from tests.assessment.test_evidence_application import (
    seed_attempt,
    SESSION_A,
    make_service as make_deterministic_mastery_service,
)

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.content.domain.knowledge import ConceptType
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import AttemptCreateRequest
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.domain.semantic import SemanticAssessmentVerdict
from app.modules.assessment.application.evidence_application import MasteryUpdateError
from app.modules.assessment.domain.semantic_evidence_policy import SEMANTIC_EVIDENCE_MIN_CONFIDENCE
from tests.assessment.test_semantic_assessment import (
    ATTEMPT_ID,
    CONCEPT_ID,
    LEARNING_OBJECT_ID,
    USER_A,
    FakeProvider,
    current_user,
    make_activity,
    make_attempt,
    make_mastery_compat_service,
    semantic_output,
)


def assess_semantic(activity_type, *, score=1, confidence=0.9, verdict="correct"):
    activity = make_activity(activity_type=activity_type, expected=_expected_for(activity_type))
    provider = FakeProvider(responses=[semantic_output(verdict=verdict, score=score, confidence=confidence)])
    compat, parts = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt(_response_for(activity_type)),
        provider=provider,
    )
    return compat.assess_attempt(current_user(USER_A), ATTEMPT_ID), parts


def _expected_for(activity_type):
    if activity_type == ActivityType.RECALL:
        return {"semantic_target": "The concept means delaying something until later."}
    if activity_type == ActivityType.TRANSLATION:
        return {"semantic_target": "The speaker delayed it.", "reference_translation": "I kept delaying it."}
    if activity_type == ActivityType.SENTENCE_BUILD:
        return {"expected_meaning": "The sentence should mean the person delayed homework."}
    return {}


def _response_for(activity_type):
    if activity_type == ActivityType.TRANSLATION:
        return {"translation": "I continued to put it off."}
    if activity_type == ActivityType.SENTENCE_BUILD:
        return {"sentence": "I put my homework off until Sunday."}
    return {"text": "It means doing it later."}


@pytest.mark.parametrize(
    ("activity_type", "dimension", "skill"),
    [
        (ActivityType.RECALL, MasteryDimension.RECALL, "vocabulary"),
        (ActivityType.TRANSLATION, MasteryDimension.COMPREHENSION, "reading"),
        (ActivityType.SENTENCE_BUILD, MasteryDimension.PRODUCTION, "grammar"),
    ],
)
@pytest.mark.parametrize(
    ("verdict", "score"),
    [
        ("correct", 1),
        ("partially_correct", 0.5),
        ("incorrect", 0),
    ],
)
def test_accepted_semantic_evidence_has_the_dimension_of_its_activity(
    activity_type,
    dimension,
    skill,
    verdict,
    score,
):
    result, parts = assess_semantic(activity_type, score=score, confidence=0.91, verdict=verdict)

    assert result.status == "created"
    assert result.assessment.assessor_type == "llm"
    assert result.evidence[0].dimension == dimension
    assert result.evidence[0].score == score
    assert result.evidence[0].confidence == 0.91
    assert parts["assessments"].inserts == 1


@pytest.mark.parametrize("score", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_semantic_evidence_preserves_score_exactly(score):
    result, _ = assess_semantic(ActivityType.RECALL, score=score, confidence=0.9)

    assert result.assessment.overall_score == score
    assert result.evidence[0].score == score
    assert result.evidence[0].confidence == 0.9


@pytest.mark.parametrize(
    ("confidence", "has_evidence"),
    [
        (0.69, False),
        (0.70, True),
        (0.71, True),
    ],
)
def test_confidence_boundary_is_owned_by_semantic_evidence_policy(confidence, has_evidence):
    result, _ = assess_semantic(ActivityType.RECALL, score=1, confidence=confidence)

    assert SEMANTIC_EVIDENCE_MIN_CONFIDENCE == 0.7
    assert bool(result.evidence) is has_evidence


@pytest.mark.parametrize(
    ("verdict", "confidence"),
    [
        ("uncertain", 0.2),
        ("correct", 0.69),
        ("partially_correct", 0.69),
        ("incorrect", 0.69),
    ],
)
def test_semantic_no_evidence_cases_create_no_evidence(verdict, confidence):
    result, parts = assess_semantic(ActivityType.RECALL, score=0.4, confidence=confidence, verdict=verdict)

    assert result.evidence == []
    assert parts["assessments"].inserts == 1


def test_duplicate_semantic_assessment_reuse_does_not_reapply_the_application():
    activity = make_activity(activity_type=ActivityType.RECALL, expected=_expected_for(ActivityType.RECALL))
    provider = FakeProvider(responses=[semantic_output(score=0.75, confidence=0.91)])
    compat, _ = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt({"text": "It means doing it later."}),
        provider=provider,
    )

    first = compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)
    second = compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)

    assert first.status == "created"
    assert second.status == "reused"
    assert len(compat.assessment_applications.rows) == 1


def test_missing_trusted_concept_fails_before_assessment_or_learner_state_mutation():
    activity = make_activity(activity_type=ActivityType.RECALL, expected=_expected_for(ActivityType.RECALL))
    provider = FakeProvider(responses=[semantic_output(score=1, confidence=0.9)])
    compat, parts = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt({"text": "It means doing it later."}),
        provider=provider,
    )
    parts["concepts"].row = None

    with pytest.raises(MasteryUpdateError):
        compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)

    assert parts["assessments"].inserts == 0


def test_missing_trusted_language_fails_before_any_assessment():
    activity = make_activity(activity_type=ActivityType.RECALL, expected=_expected_for(ActivityType.RECALL))
    provider = FakeProvider(responses=[semantic_output(score=1, confidence=0.9)])
    compat, parts = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt({"text": "It means doing it later."}),
        provider=provider,
    )
    parts["concepts"].row = parts["concepts"].row.model_copy(update={"language_code": ""})

    with pytest.raises(MasteryUpdateError):
        compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)

    assert parts["assessments"].inserts == 0


def test_missing_dimension_mapping_produces_no_fabricated_evidence(monkeypatch):
    import app.modules.assessment.domain.semantic_evidence_policy as policy_module

    monkeypatch.delitem(policy_module.SEMANTIC_ACTIVITY_DIMENSION_POLICY, ActivityType.SENTENCE_BUILD)

    result, parts = assess_semantic(ActivityType.SENTENCE_BUILD, score=1, confidence=0.9)

    assert result.evidence == []
    assert parts["assessments"].inserts == 1


def test_malformed_semantic_output_and_invalid_score_fail_closed_without_mutation():
    activity = make_activity(activity_type=ActivityType.RECALL, expected=_expected_for(ActivityType.RECALL))
    bad_output = {"verdict": "correct", "score": 2, "confidence": 0.9, "rationale": "x", "evidence_alignment": "x"}
    provider = FakeProvider(responses=[bad_output, bad_output, bad_output])
    compat, parts = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt({"text": "It means doing it later."}),
        provider=provider,
    )

    with pytest.raises(MasteryUpdateError):
        compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)

    assert parts["assessments"].inserts == 0


def test_invalid_provenance_is_rejected_before_evidence_can_exist():
    from app.modules.assessment.domain.semantic_evidence import SemanticEvidenceProvenance

    with pytest.raises(ValidationError):
        SemanticEvidenceProvenance(
            user_id=USER_A,
            attempt_id=ATTEMPT_ID,
            assessment_id=None,
            activity_id=uuid4(),
            concept_id=CONCEPT_ID,
            learning_object_id=LEARNING_OBJECT_ID,
        )


def test_client_cannot_inject_semantic_authority_through_attempt_payload():
    activity = make_activity(activity_type=ActivityType.RECALL, expected=_expected_for(ActivityType.RECALL))
    provider = FakeProvider(responses=[semantic_output(score=0.25, confidence=0.9)])
    compat, _ = make_mastery_compat_service(
        activity=activity,
        attempt=make_attempt(
            {
                "text": "It means doing it later.",
                "score": 1,
                "confidence": 1,
                "verdict": "correct",
                "dimension": "speaking",
                "mastery": {"recall": 1},
                "skill": "speaking",
                "language": "ja",
                "concept_id": str(uuid4()),
                "provenance": "client",
                "expected_answer": "hacked",
            }
        ),
        provider=provider,
    )

    result = compat.assess_attempt(current_user(USER_A), ATTEMPT_ID)

    assert result.evidence[0].score == 0.25
    assert result.evidence[0].confidence == 0.9
    assert result.evidence[0].dimension == MasteryDimension.RECALL
    assert "hacked" not in str(result.model_dump(mode="json", exclude_none=True))


def test_deterministic_paths_remain_separate_and_unchanged():
    cases = [
        (ActivityType.MCQ, {"selected_option": "delay"}, MasteryDimension.RECOGNITION),
        (ActivityType.CLOZE, {"answer": " put  IT off "}, MasteryDimension.RECALL),
        (ActivityType.DICTATION, {"text": "I kept putting it off."}, MasteryDimension.LISTENING),
    ]
    for activity_type, response, dimension in cases:
        service, parts = make_deterministic_mastery_service(
            activity=_deterministic_activity(activity_type),
        )
        attempt = seed_attempt(service,
            current_user(USER_A),
            AttemptCreateRequest(activity_id=parts["activities"].row.id, response_payload=response),
        )

        result = service.assess_attempt(current_user(USER_A), attempt.id)

        assert result.status == "created"
        assert result.evidence[0].dimension == dimension
        assert result.assessment.assessor_type == "deterministic"


@pytest.mark.parametrize("activity_type", [ActivityType.WATCH, ActivityType.NOTICE])
def test_watch_and_notice_remain_no_evidence(activity_type):
    service, parts = make_deterministic_mastery_service(activity=_deterministic_activity(activity_type))
    attempt = seed_attempt(service,
        current_user(USER_A),
        AttemptCreateRequest(activity_id=parts["activities"].row.id, response_payload={}),
    )

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "no_evidence"
    assert result.evidence == []


def _deterministic_activity(activity_type):
    expected = {}
    response_kind = activity_type.value
    if activity_type == ActivityType.MCQ:
        expected = {"correct_option": "delay"}
    if activity_type == ActivityType.CLOZE:
        expected = {"answer": "Put it off"}
    if activity_type == ActivityType.DICTATION:
        expected = {"text": "I kept putting it off."}
    from app.modules.learning.domain.session import SessionActivity

    return SessionActivity(
        id=uuid4(),
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=activity_type,
        position=1,
        prompt_payload={"activity_kind": response_kind},
        expected_response_payload=expected,
        status="active",
    )

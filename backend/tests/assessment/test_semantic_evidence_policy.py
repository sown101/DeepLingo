from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.assessment.domain.policy import DeterministicAssessment
from app.kernel.activity_types import ActivityType
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.domain.semantic import SemanticAssessmentVerdict
from app.modules.assessment.domain.semantic_evidence import (
    SemanticEvidenceStatus,
    SemanticNoEvidenceReason,
)
from app.modules.assessment.domain.evidence_policy import resolve_activity_policy
from app.modules.assessment.domain.semantic_evidence_policy import (
    SEMANTIC_ACTIVITY_DIMENSION_POLICY,
    SEMANTIC_EVIDENCE_MIN_CONFIDENCE,
    SemanticEvidencePolicy,
)


USER_ID = UUID("11111111-1111-1111-1111-111111111111")
ATTEMPT_ID = UUID("22222222-2222-2222-2222-222222222222")
ASSESSMENT_ID = UUID("33333333-3333-3333-3333-333333333333")
ACTIVITY_ID = UUID("44444444-4444-4444-4444-444444444444")
CONCEPT_ID = UUID("55555555-5555-5555-5555-555555555555")
LEARNING_OBJECT_ID = UUID("66666666-6666-6666-6666-666666666666")


def semantic_assessment(verdict, *, score=1, confidence=0.9, activity_type=ActivityType.RECALL):
    return DeterministicAssessment(
        activity_type=activity_type,
        evaluator_type=f"semantic_{activity_type.value}",
        status="assessed" if verdict != SemanticAssessmentVerdict.UNCERTAIN else "uncertain",
        correct=verdict == SemanticAssessmentVerdict.CORRECT,
        score=score,
        confidence=confidence,
        reason="learner-safe semantic assessment",
        metadata={"verdict": verdict.value if isinstance(verdict, SemanticAssessmentVerdict) else verdict},
    )


def decide(activity_type=ActivityType.RECALL, assessment=None, **overrides):
    data = {
        "activity_type": activity_type,
        "assessment": assessment or semantic_assessment(SemanticAssessmentVerdict.CORRECT, activity_type=activity_type),
        "user_id": USER_ID,
        "attempt_id": ATTEMPT_ID,
        "assessment_id": ASSESSMENT_ID,
        "activity_id": ACTIVITY_ID,
        "concept_id": CONCEPT_ID,
        "learning_object_id": LEARNING_OBJECT_ID,
    }
    data.update(overrides)
    return SemanticEvidencePolicy().decide(**data)


@pytest.mark.parametrize(
    ("activity_type", "dimension"),
    [
        (ActivityType.RECALL, MasteryDimension.RECALL),
        (ActivityType.TRANSLATION, MasteryDimension.COMPREHENSION),
        (ActivityType.SENTENCE_BUILD, MasteryDimension.PRODUCTION),
    ],
)
def test_correct_high_confidence_is_accepted_when_dimension_supported(activity_type, dimension):
    decision = decide(activity_type=activity_type)

    evidence = decision.to_evidence()

    assert decision.status == SemanticEvidenceStatus.ACCEPTED
    assert decision.dimension == dimension
    assert evidence.dimension == dimension


def test_partially_correct_high_confidence_is_accepted_and_preserves_score():
    assessment = semantic_assessment(SemanticAssessmentVerdict.PARTIALLY_CORRECT, score=0.62, confidence=0.88)

    decision = decide(ActivityType.RECALL, assessment)

    assert decision.status == SemanticEvidenceStatus.ACCEPTED
    assert decision.score == 0.62
    assert decision.to_evidence().score == 0.62


def test_incorrect_high_confidence_is_accepted_with_score_zero():
    assessment = semantic_assessment(SemanticAssessmentVerdict.INCORRECT, score=0, confidence=0.91)

    decision = decide(ActivityType.TRANSLATION, assessment)

    assert decision.status == SemanticEvidenceStatus.ACCEPTED
    assert decision.assessment_verdict == SemanticAssessmentVerdict.INCORRECT
    assert decision.to_evidence().score == 0


@pytest.mark.parametrize("confidence", [0.9, 0.2])
def test_uncertain_is_no_evidence_regardless_of_confidence(confidence):
    assessment = semantic_assessment(SemanticAssessmentVerdict.UNCERTAIN, score=None, confidence=confidence)

    decision = decide(ActivityType.RECALL, assessment)

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == SemanticNoEvidenceReason.UNCERTAIN_ASSESSMENT


@pytest.mark.parametrize(
    "verdict",
    [
        SemanticAssessmentVerdict.CORRECT,
        SemanticAssessmentVerdict.PARTIALLY_CORRECT,
        SemanticAssessmentVerdict.INCORRECT,
    ],
)
def test_low_confidence_is_no_evidence_for_non_uncertain_verdicts(verdict):
    assessment = semantic_assessment(verdict, score=1 if verdict != SemanticAssessmentVerdict.INCORRECT else 0, confidence=0.69)

    decision = decide(ActivityType.RECALL, assessment)

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == SemanticNoEvidenceReason.LOW_CONFIDENCE


def test_unsupported_activity_is_no_evidence():
    assessment = semantic_assessment(SemanticAssessmentVerdict.CORRECT, activity_type=ActivityType.SPEAKING)

    decision = decide(ActivityType.SPEAKING, assessment)

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == SemanticNoEvidenceReason.UNSUPPORTED_ACTIVITY


@pytest.mark.parametrize(
    ("assessment", "reason"),
    [
        (semantic_assessment(SemanticAssessmentVerdict.CORRECT, score=None, confidence=0.9), SemanticNoEvidenceReason.INVALID_SCORE),
        (semantic_assessment(SemanticAssessmentVerdict.CORRECT, score=1, confidence=None), SemanticNoEvidenceReason.INVALID_CONFIDENCE),
        (semantic_assessment("not_a_verdict", score=1, confidence=0.9), SemanticNoEvidenceReason.INVALID_ASSESSMENT),
    ],
)
def test_invalid_or_incomplete_assessment_is_no_evidence(assessment, reason):
    decision = decide(ActivityType.RECALL, assessment)

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == reason


def test_missing_learning_object_context_is_no_evidence():
    decision = decide(ActivityType.RECALL, learning_object_id=None)

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == SemanticNoEvidenceReason.INSUFFICIENT_CONTEXT


def test_score_remains_independent_from_confidence_and_score_is_not_multiplied():
    assessment = semantic_assessment(SemanticAssessmentVerdict.PARTIALLY_CORRECT, score=0.4, confidence=0.95)

    decision = decide(ActivityType.RECALL, assessment)
    evidence = decision.to_evidence()

    assert evidence.score == 0.4
    assert evidence.confidence == 0.95


def test_provenance_is_preserved_exactly():
    decision = decide(ActivityType.SENTENCE_BUILD)
    evidence = decision.to_evidence()

    assert evidence.user_id == USER_ID
    assert evidence.attempt_id == ATTEMPT_ID
    assert evidence.assessment_id == ASSESSMENT_ID
    assert evidence.activity_id == ACTIVITY_ID
    assert evidence.concept_id == CONCEPT_ID
    assert evidence.learning_object_id == LEARNING_OBJECT_ID


def test_no_expected_answer_or_reference_leaks_into_evidence():
    decision = decide(ActivityType.TRANSLATION)
    body = str(decision.to_evidence().model_dump(mode="json"))

    for forbidden in ["expected_answer", "reference_answer", "reference_translation", "prompt", "model"]:
        assert forbidden not in body


def test_policy_is_deterministic_for_same_input():
    assessment = semantic_assessment(SemanticAssessmentVerdict.PARTIALLY_CORRECT, score=0.58, confidence=0.8)

    first = decide(ActivityType.RECALL, assessment)
    second = decide(ActivityType.RECALL, assessment)

    assert first == second


def test_one_assessment_produces_at_most_one_evidence_decision():
    decision = decide(ActivityType.RECALL)
    evidence = [decision.to_evidence()] if decision.status == SemanticEvidenceStatus.ACCEPTED else []

    assert len(evidence) == 1


def test_no_new_mastery_dimension_taxonomy():
    source = Path("app/modules/assessment/domain/semantic_evidence_policy.py").read_text()

    assert "class MasteryDimension" not in source
    assert set(SEMANTIC_ACTIVITY_DIMENSION_POLICY.values()).issubset(set(MasteryDimension))


def test_activity_dimension_mapping_is_explicit():
    assert SEMANTIC_ACTIVITY_DIMENSION_POLICY == {
        ActivityType.RECALL: MasteryDimension.RECALL,
        ActivityType.TRANSLATION: MasteryDimension.COMPREHENSION,
        ActivityType.SENTENCE_BUILD: MasteryDimension.PRODUCTION,
    }


def test_threshold_is_central_conservative_and_documented_constant():
    assert SEMANTIC_EVIDENCE_MIN_CONFIDENCE == 0.7
    assert 0 < SEMANTIC_EVIDENCE_MIN_CONFIDENCE < 1


def test_policy_has_no_repository_database_llm_or_http_side_effects():
    source = Path("app/modules/assessment/domain/semantic_evidence_policy.py").read_text()

    for forbidden in [
        "Repository",
        "Supabase",
        "FastAPI",
        "LLMProvider",
        "generate_structured",
        ".insert(",
        ".update(",
        ".upsert",
        ".delete(",
        ".table(",
        "MasteryUpdater",
        "SkillAggregator",
    ]:
        assert forbidden not in source


def test_policy_rejects_client_style_authority_fields():
    with pytest.raises(TypeError):
        SemanticEvidencePolicy().decide(
            activity_type=ActivityType.RECALL,
            assessment=semantic_assessment(SemanticAssessmentVerdict.CORRECT),
            user_id=USER_ID,
            attempt_id=ATTEMPT_ID,
            assessment_id=ASSESSMENT_ID,
            activity_id=ACTIVITY_ID,
            concept_id=CONCEPT_ID,
            learning_object_id=LEARNING_OBJECT_ID,
            score=1,
        )


def test_deterministic_4e_policy_remains_unchanged():
    assert resolve_activity_policy(ActivityType.MCQ).evidence_dimensions == [MasteryDimension.RECOGNITION]
    assert resolve_activity_policy(ActivityType.CLOZE).evidence_dimensions == [MasteryDimension.RECALL]
    assert resolve_activity_policy(ActivityType.DICTATION).evidence_dimensions == [MasteryDimension.LISTENING]
    assert resolve_activity_policy(ActivityType.RECALL).produces_evidence is False
    assert resolve_activity_policy(ActivityType.TRANSLATION).produces_evidence is False
    assert resolve_activity_policy(ActivityType.SENTENCE_BUILD).produces_evidence is False

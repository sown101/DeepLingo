from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Evidence
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.domain.semantic import SemanticAssessmentVerdict
from app.modules.assessment.domain.semantic_evidence import (
    SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES,
    SemanticEvidenceDecision,
    SemanticEvidenceProvenance,
    SemanticEvidenceStatus,
    SemanticNoEvidenceReason,
    accepted_semantic_evidence,
    no_semantic_evidence,
)
from app.modules.assessment.domain.evidence_policy import resolve_activity_policy


USER_ID = UUID("11111111-1111-1111-1111-111111111111")
ATTEMPT_ID = UUID("22222222-2222-2222-2222-222222222222")
ASSESSMENT_ID = UUID("33333333-3333-3333-3333-333333333333")
ACTIVITY_ID = UUID("44444444-4444-4444-4444-444444444444")
CONCEPT_ID = UUID("55555555-5555-5555-5555-555555555555")
LEARNING_OBJECT_ID = UUID("66666666-6666-6666-6666-666666666666")


def provenance(**overrides):
    data = {
        "user_id": USER_ID,
        "attempt_id": ATTEMPT_ID,
        "assessment_id": ASSESSMENT_ID,
        "activity_id": ACTIVITY_ID,
        "concept_id": CONCEPT_ID,
        "learning_object_id": LEARNING_OBJECT_ID,
    }
    data.update(overrides)
    return SemanticEvidenceProvenance(**data)


def test_contract_accepts_valid_semantic_evidence_and_converts_to_existing_evidence():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        dimension=MasteryDimension.RECALL,
        score=0.95,
        confidence=0.72,
        provenance=provenance(),
    )

    evidence = decision.to_evidence()

    assert decision.status == SemanticEvidenceStatus.ACCEPTED
    assert isinstance(evidence, Evidence)
    assert evidence.dimension == MasteryDimension.RECALL
    assert evidence.score == 0.95
    assert evidence.confidence == 0.72
    assert evidence.provenance == "semantic_assessment:recall"
    assert evidence.assessment_id == ASSESSMENT_ID


@pytest.mark.parametrize("score", [-0.01, 1.01])
def test_score_must_be_bounded(score):
    with pytest.raises(ValidationError):
        accepted_semantic_evidence(
            activity_type=ActivityType.RECALL,
            assessment_verdict=SemanticAssessmentVerdict.CORRECT,
            dimension=MasteryDimension.RECALL,
            score=score,
            confidence=0.8,
            provenance=provenance(),
        )


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_must_be_bounded(confidence):
    with pytest.raises(ValidationError):
        accepted_semantic_evidence(
            activity_type=ActivityType.RECALL,
            assessment_verdict=SemanticAssessmentVerdict.CORRECT,
            dimension=MasteryDimension.RECALL,
            score=0.8,
            confidence=confidence,
            provenance=provenance(),
        )


def test_score_and_confidence_are_independent_fields():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.TRANSLATION,
        assessment_verdict=SemanticAssessmentVerdict.PARTIALLY_CORRECT,
        dimension=MasteryDimension.COMPREHENSION,
        score=0.4,
        confidence=0.9,
        provenance=provenance(),
    )

    assert decision.score == 0.4
    assert decision.confidence == 0.9


def test_evidence_status_is_explicit():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.SENTENCE_BUILD,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        dimension=MasteryDimension.PRODUCTION,
        score=1,
        confidence=0.8,
        provenance=provenance(),
    )

    assert decision.status == SemanticEvidenceStatus.ACCEPTED
    assert decision.no_evidence_reason is None


def test_no_evidence_has_machine_readable_reason():
    decision = no_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.UNCERTAIN,
        reason=SemanticNoEvidenceReason.UNCERTAIN_ASSESSMENT,
        provenance=provenance(),
    )

    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE
    assert decision.no_evidence_reason == SemanticNoEvidenceReason.UNCERTAIN_ASSESSMENT
    assert decision.score is None
    with pytest.raises(ValueError):
        decision.to_evidence()


def test_incorrect_semantic_assessment_can_still_be_valid_evidence():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.TRANSLATION,
        assessment_verdict=SemanticAssessmentVerdict.INCORRECT,
        dimension=MasteryDimension.COMPREHENSION,
        score=0,
        confidence=0.87,
        provenance=provenance(),
    )

    evidence = decision.to_evidence()

    assert evidence.score == 0
    assert evidence.confidence == 0.87


def test_uncertain_semantic_assessment_can_represent_no_evidence_but_not_accepted_evidence():
    no_evidence = no_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.UNCERTAIN,
        reason=SemanticNoEvidenceReason.UNCERTAIN_ASSESSMENT,
        provenance=provenance(),
    )

    assert no_evidence.status == SemanticEvidenceStatus.NO_EVIDENCE
    with pytest.raises(ValidationError):
        accepted_semantic_evidence(
            activity_type=ActivityType.RECALL,
            assessment_verdict=SemanticAssessmentVerdict.UNCERTAIN,
            dimension=MasteryDimension.RECALL,
            score=0.5,
            confidence=0.2,
            provenance=provenance(),
        )


def test_unsupported_semantic_activity_cannot_silently_become_evidence():
    with pytest.raises(ValidationError):
        accepted_semantic_evidence(
            activity_type=ActivityType.SPEAKING,
            assessment_verdict=SemanticAssessmentVerdict.CORRECT,
            dimension=MasteryDimension.SPEAKING,
            score=1,
            confidence=0.9,
            provenance=provenance(),
        )

    decision = no_semantic_evidence(
        activity_type=ActivityType.SPEAKING,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        reason=SemanticNoEvidenceReason.UNSUPPORTED_ACTIVITY,
        provenance=provenance(),
    )
    assert decision.status == SemanticEvidenceStatus.NO_EVIDENCE


def test_provenance_requires_assessment_identity():
    with pytest.raises(ValidationError):
        provenance(assessment_id=None)


@pytest.mark.parametrize(
    "field",
    [
        "language_code",
        "expected_answer",
        "reference_translation",
        "mastery_score",
        "skill_state",
        "review_state",
        "fsrs",
        "model_metadata",
    ],
)
def test_contract_rejects_forbidden_client_authority_fields(field):
    with pytest.raises(ValidationError):
        SemanticEvidenceDecision.model_validate(
            {
                "status": "accepted",
                "activity_type": "recall",
                "assessment_verdict": "correct",
                "dimension": "recall",
                "score": 1,
                "confidence": 0.8,
                "provenance": provenance().model_dump(),
                field: "client-controlled",
            }
        )


def test_extra_unexpected_fields_are_rejected_on_provenance():
    with pytest.raises(ValidationError):
        SemanticEvidenceProvenance.model_validate(
            {
                **provenance().model_dump(),
                "session_id": UUID("77777777-7777-7777-7777-777777777777"),
            }
        )


def test_existing_mastery_dimensions_are_reused_not_duplicated():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        dimension=MasteryDimension.RECALL,
        score=1,
        confidence=0.8,
        provenance=provenance(),
    )

    assert decision.dimension is MasteryDimension.RECALL
    assert {item.value for item in MasteryDimension} >= {"recall", "production", "comprehension"}


def test_evidence_contract_has_no_answer_or_reference_fields():
    fields = set(SemanticEvidenceDecision.model_fields)
    provenance_fields = set(SemanticEvidenceProvenance.model_fields)

    for forbidden in {"expected_answer", "expected_response", "reference_answer", "reference_translation", "prompt"}:
        assert forbidden not in fields
        assert forbidden not in provenance_fields


def test_evidence_contract_is_immutable():
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        dimension=MasteryDimension.RECALL,
        score=1,
        confidence=0.8,
        provenance=provenance(),
    )

    with pytest.raises(ValidationError):
        decision.score = 0


def test_constructing_semantic_evidence_has_no_persistence_side_effects():
    source = Path("app/modules/assessment/domain/semantic_evidence.py").read_text()
    decision = accepted_semantic_evidence(
        activity_type=ActivityType.RECALL,
        assessment_verdict=SemanticAssessmentVerdict.CORRECT,
        dimension=MasteryDimension.RECALL,
        score=0.7,
        confidence=0.6,
        provenance=provenance(),
    )

    assert decision.to_evidence().score == 0.7
    for forbidden in [".insert(", ".update(", ".upsert", ".delete(", ".table(", "Repository", "Supabase"]:
        assert forbidden not in source


def test_existing_4e_deterministic_evidence_policy_remains_unaffected():
    assert resolve_activity_policy(ActivityType.MCQ).evidence_dimensions == [MasteryDimension.RECOGNITION]
    assert resolve_activity_policy(ActivityType.CLOZE).evidence_dimensions == [MasteryDimension.RECALL]
    assert resolve_activity_policy(ActivityType.DICTATION).evidence_dimensions == [MasteryDimension.LISTENING]
    assert resolve_activity_policy(ActivityType.RECALL).produces_evidence is False
    assert resolve_activity_policy(ActivityType.TRANSLATION).produces_evidence is False
    assert resolve_activity_policy(ActivityType.SENTENCE_BUILD).produces_evidence is False


def test_semantic_contract_static_architecture_boundaries():
    model_source = Path("app/modules/assessment/domain/semantic_evidence.py").read_text()
    semantic_source = Path("app/modules/assessment/application/semantic.py").read_text()
    mastery_source = Path("app/modules/assessment/application/evidence_application.py").read_text()
    assessment_repo_source = Path("app/modules/assessment/infrastructure/assessments.py").read_text()

    assert "class SemanticEvidenceDecision" in model_source
    assert "Evidence(" in model_source
    assert "ConceptMasteryRepository" not in model_source
    assert "LearnerSkillStateRepository" not in model_source
    assert "ReviewState" not in model_source
    assert "MasteryUpdater" not in semantic_source
    assert "SkillAggregator" not in semantic_source
    assert mastery_source.count("self.mastery.upsert_for_user") == 1
    assert "def insert" in assessment_repo_source


def test_supported_semantic_activity_set_is_narrow():
    assert SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES == {
        ActivityType.RECALL,
        ActivityType.TRANSLATION,
        ActivityType.SENTENCE_BUILD,
    }

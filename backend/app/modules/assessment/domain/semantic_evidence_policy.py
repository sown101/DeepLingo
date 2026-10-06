from __future__ import annotations

import math
from uuid import UUID

from app.modules.assessment.domain.policy import DeterministicAssessment
from app.kernel.activity_types import ActivityType
from app.modules.learner.contracts import MasteryDimension
from app.modules.assessment.domain.semantic import SemanticAssessmentVerdict
from app.modules.assessment.domain.semantic_evidence import (
    SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES,
    SemanticEvidenceDecision,
    SemanticEvidenceProvenance,
    SemanticNoEvidenceReason,
    accepted_semantic_evidence,
    no_semantic_evidence,
)


SEMANTIC_EVIDENCE_MIN_CONFIDENCE = 0.7
SEMANTIC_EVIDENCE_WEIGHT = 1.0
SEMANTIC_ACTIVITY_DIMENSION_POLICY: dict[ActivityType, MasteryDimension] = {
    ActivityType.RECALL: MasteryDimension.RECALL,
    ActivityType.TRANSLATION: MasteryDimension.COMPREHENSION,
    ActivityType.SENTENCE_BUILD: MasteryDimension.PRODUCTION,
}
SEMANTIC_ASSESSMENT_VERDICTS = {item.value for item in SemanticAssessmentVerdict}


class SemanticEvidencePolicy:
    def decide(
        self,
        *,
        activity_type: ActivityType,
        assessment: DeterministicAssessment,
        user_id: UUID,
        attempt_id: UUID,
        assessment_id: UUID,
        activity_id: UUID,
        concept_id: UUID,
        learning_object_id: UUID | None,
    ) -> SemanticEvidenceDecision:
        provenance = SemanticEvidenceProvenance(
            user_id=user_id,
            attempt_id=attempt_id,
            assessment_id=assessment_id,
            activity_id=activity_id,
            concept_id=concept_id,
            learning_object_id=learning_object_id,
        )
        if activity_type not in SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=_assessment_verdict(assessment) or SemanticAssessmentVerdict.UNCERTAIN,
                reason=SemanticNoEvidenceReason.UNSUPPORTED_ACTIVITY,
                provenance=provenance,
            )
        if learning_object_id is None:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=_assessment_verdict(assessment) or SemanticAssessmentVerdict.UNCERTAIN,
                reason=SemanticNoEvidenceReason.INSUFFICIENT_CONTEXT,
                provenance=provenance,
            )
        verdict = _assessment_verdict(assessment)
        if verdict is None:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict or SemanticAssessmentVerdict.UNCERTAIN,
                reason=SemanticNoEvidenceReason.INVALID_ASSESSMENT,
                provenance=provenance,
            )
        if verdict == SemanticAssessmentVerdict.UNCERTAIN:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.UNCERTAIN_ASSESSMENT,
                provenance=provenance,
            )
        if assessment.score is None:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.INVALID_SCORE,
                provenance=provenance,
            )
        if assessment.confidence is None:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.INVALID_CONFIDENCE,
                provenance=provenance,
            )
        if not math.isfinite(assessment.score) or not 0 <= assessment.score <= 1:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.INVALID_SCORE,
                provenance=provenance,
            )
        if not math.isfinite(assessment.confidence) or not 0 <= assessment.confidence <= 1:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.INVALID_CONFIDENCE,
                provenance=provenance,
            )
        if assessment.confidence < SEMANTIC_EVIDENCE_MIN_CONFIDENCE:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.LOW_CONFIDENCE,
                provenance=provenance,
            )
        dimension = SEMANTIC_ACTIVITY_DIMENSION_POLICY.get(activity_type)
        if dimension is None:
            return no_semantic_evidence(
                activity_type=activity_type,
                assessment_verdict=verdict,
                reason=SemanticNoEvidenceReason.UNSUPPORTED_ACTIVITY,
                provenance=provenance,
            )
        return accepted_semantic_evidence(
            activity_type=activity_type,
            assessment_verdict=verdict,
            dimension=dimension,
            score=assessment.score,
            confidence=assessment.confidence,
            provenance=provenance,
            weight=SEMANTIC_EVIDENCE_WEIGHT,
        )


def _assessment_verdict(assessment: DeterministicAssessment) -> SemanticAssessmentVerdict | None:
    verdict = assessment.metadata.get("verdict") if assessment.metadata else None
    if verdict in SEMANTIC_ASSESSMENT_VERDICTS:
        return SemanticAssessmentVerdict(verdict)
    return None

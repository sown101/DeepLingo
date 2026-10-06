from __future__ import annotations

from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Evidence
from app.modules.learner.contracts import MasteryDimension
from app.modules.assessment.domain.semantic import SemanticAssessmentVerdict


SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES = frozenset(
    {
        ActivityType.RECALL,
        ActivityType.TRANSLATION,
        ActivityType.SENTENCE_BUILD,
    }
)
SEMANTIC_EVIDENCE_PROVENANCE = "semantic_assessment"


class SemanticEvidenceStatus(str, Enum):
    ACCEPTED = "accepted"
    NO_EVIDENCE = "no_evidence"


class SemanticNoEvidenceReason(str, Enum):
    UNCERTAIN_ASSESSMENT = "uncertain_assessment"
    LOW_CONFIDENCE = "low_confidence"
    UNSUPPORTED_ACTIVITY = "unsupported_activity"
    INVALID_ASSESSMENT = "invalid_assessment"
    INSUFFICIENT_CONTEXT = "insufficient_context"
    MISSING_CONTEXT = "missing_context"
    INVALID_LANGUAGE = "invalid_language"
    INVALID_SCORE = "invalid_score"
    INVALID_CONFIDENCE = "invalid_confidence"
    UNSAFE_OUTPUT = "unsafe_output"
    SOURCE_NOT_GROUNDED = "source_not_grounded"
    POLICY_REJECTED = "policy_rejected"


class SemanticEvidenceProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    attempt_id: UUID
    assessment_id: UUID
    activity_id: UUID
    concept_id: UUID
    learning_object_id: UUID | None = None
    source: str = SEMANTIC_EVIDENCE_PROVENANCE


class SemanticEvidenceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: SemanticEvidenceStatus
    activity_type: ActivityType
    assessment_verdict: SemanticAssessmentVerdict
    provenance: SemanticEvidenceProvenance
    dimension: MasteryDimension | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    weight: float = Field(default=1, gt=0, le=5)
    no_evidence_reason: SemanticNoEvidenceReason | None = None

    @model_validator(mode="after")
    def validate_decision(self) -> "SemanticEvidenceDecision":
        if self.activity_type not in SUPPORTED_SEMANTIC_EVIDENCE_ACTIVITY_TYPES:
            if self.status == SemanticEvidenceStatus.ACCEPTED:
                raise ValueError("unsupported semantic activity cannot become evidence")
            if self.no_evidence_reason != SemanticNoEvidenceReason.UNSUPPORTED_ACTIVITY:
                raise ValueError("unsupported semantic activity must use unsupported_activity reason")
        if self.status == SemanticEvidenceStatus.ACCEPTED:
            self._validate_accepted()
        if self.status == SemanticEvidenceStatus.NO_EVIDENCE:
            self._validate_no_evidence()
        return self

    def _validate_accepted(self) -> None:
        if self.assessment_verdict == SemanticAssessmentVerdict.UNCERTAIN:
            raise ValueError("uncertain semantic assessment cannot become evidence")
        if self.dimension is None:
            raise ValueError("accepted semantic evidence requires a mastery dimension")
        if self.score is None:
            raise ValueError("accepted semantic evidence requires a score")
        if self.confidence is None:
            raise ValueError("accepted semantic evidence requires confidence")
        if self.no_evidence_reason is not None:
            raise ValueError("accepted semantic evidence cannot include a no-evidence reason")

    def _validate_no_evidence(self) -> None:
        if self.no_evidence_reason is None:
            raise ValueError("no-evidence semantic decision requires a reason")
        if self.dimension is not None or self.score is not None or self.confidence is not None:
            raise ValueError("no-evidence semantic decision cannot include evidence fields")

    def to_evidence(self) -> Evidence:
        if self.status != SemanticEvidenceStatus.ACCEPTED:
            raise ValueError("only accepted semantic decisions can be converted to Evidence")
        if self.dimension is None or self.score is None or self.confidence is None:
            raise ValueError("accepted semantic decision is missing evidence fields")
        return Evidence(
            user_id=self.provenance.user_id,
            concept_id=self.provenance.concept_id,
            attempt_id=self.provenance.attempt_id,
            assessment_id=self.provenance.assessment_id,
            activity_id=self.provenance.activity_id,
            learning_object_id=self.provenance.learning_object_id,
            dimension=self.dimension,
            score=self.score,
            weight=self.weight,
            confidence=self.confidence,
            provenance=f"{SEMANTIC_EVIDENCE_PROVENANCE}:{self.activity_type.value}",
        )


def accepted_semantic_evidence(
    *,
    activity_type: ActivityType,
    assessment_verdict: SemanticAssessmentVerdict,
    dimension: MasteryDimension,
    score: float,
    confidence: float,
    provenance: SemanticEvidenceProvenance,
    weight: float = 1,
) -> SemanticEvidenceDecision:
    return SemanticEvidenceDecision(
        status=SemanticEvidenceStatus.ACCEPTED,
        activity_type=activity_type,
        assessment_verdict=assessment_verdict,
        dimension=dimension,
        score=score,
        confidence=confidence,
        weight=weight,
        provenance=provenance,
    )


def no_semantic_evidence(
    *,
    activity_type: ActivityType,
    assessment_verdict: SemanticAssessmentVerdict,
    reason: SemanticNoEvidenceReason,
    provenance: SemanticEvidenceProvenance,
) -> SemanticEvidenceDecision:
    return SemanticEvidenceDecision(
        status=SemanticEvidenceStatus.NO_EVIDENCE,
        activity_type=activity_type,
        assessment_verdict=assessment_verdict,
        no_evidence_reason=reason,
        provenance=provenance,
    )

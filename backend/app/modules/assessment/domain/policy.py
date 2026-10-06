from typing import Any

from pydantic import BaseModel, Field

from app.kernel.activity_types import ActivityType
from app.modules.learner.contracts import MasteryDimension


class ActivityEvidencePolicy(BaseModel):
    activity_type: ActivityType
    expected_response_type: str
    evaluator_type: str | None = None
    evidence_dimensions: list[MasteryDimension] = Field(default_factory=list)
    evidence_weight: float = Field(default=1, gt=0, le=5)
    assessment_confidence: float = Field(default=1, ge=0, le=1)
    modality_requirements: list[str] = Field(default_factory=list)
    produces_evidence: bool
    no_evidence_reason: str | None = None


class DeterministicAssessment(BaseModel):
    activity_type: ActivityType
    evaluator_type: str | None = None
    status: str
    correct: bool | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    reason: str
    metadata: dict[str, Any] = Field(default_factory=dict)

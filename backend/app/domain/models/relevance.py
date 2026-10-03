from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.models.learner import SkillType


class RelevanceFactor(BaseModel):
    name: str
    value: float | None = Field(default=None, ge=0, le=1)
    configured_weight: float = Field(ge=0, le=1)
    effective_weight: float = Field(default=0, ge=0, le=1)
    weighted_score: float = Field(default=0, ge=0, le=1)
    status: str
    reason: str


class LearnerRelevanceResult(BaseModel):
    learning_object_id: UUID
    concept_id: UUID
    language_code: str | None = None
    eligible: bool
    eligibility_reason: str
    relevance_score: float = Field(ge=0, le=1)
    priority_score: float = Field(ge=0, le=1)
    target_skills: list[SkillType] = Field(default_factory=list)
    factors: dict[str, RelevanceFactor] = Field(default_factory=dict)
    explanation: str
    completeness: float = Field(ge=0, le=1)
    messages: list[str] = Field(default_factory=list)

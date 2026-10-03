from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.models.activity_policy import ActivityEvidencePolicy
from app.domain.models.knowledge import LearningObject
from app.domain.models.learner import ActivityType, ConceptMastery, LearnerSkillState, LearningSession, SessionActivity
from app.domain.models.relevance import LearnerRelevanceResult
from app.domain.models.v3 import UserLanguagePreference


class PlanningGoal(str, Enum):
    BALANCED = "balanced"
    LISTENING = "listening"
    VOCABULARY = "vocabulary"
    REVIEW = "review"
    DISCOVERY = "discovery"
    PRODUCTION = "production"


class PlannerSessionType(str, Enum):
    DISCOVERY = "discovery"
    PRACTICE = "practice"
    REVIEW = "review"
    PRODUCTION = "production"


class PlannerConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_language_code: str | None = None
    time_budget_seconds: int | None = Field(default=None, gt=0, le=7200)
    max_activities: int | None = Field(default=None, gt=0, le=50)
    session_type: PlannerSessionType = PlannerSessionType.PRACTICE

    @field_validator("target_language_code")
    @classmethod
    def normalize_target_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().casefold()
        if not normalized:
            raise ValueError("target_language_code cannot be empty")
        return normalized


class PlannerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: PlanningGoal = PlanningGoal.BALANCED
    constraints: PlannerConstraints = Field(default_factory=PlannerConstraints)


class PlannerCandidate(BaseModel):
    candidate_id: str
    learning_object_id: UUID
    concept_id: UUID
    activity_type: ActivityType
    language_code: str
    learning_object: LearningObject
    relevance: LearnerRelevanceResult | None = None
    evidence_policies: list[ActivityEvidencePolicy] = Field(default_factory=list)
    candidate_reason: str | None = None
    variant_key: str = "default"
    generation_metadata: dict[str, Any] = Field(default_factory=dict)


class EligibilityStatus(str, Enum):
    ELIGIBLE = "eligible"
    REJECTED = "rejected"


class EligibilityReasonCode(str, Enum):
    WRONG_LANGUAGE = "wrong_language"
    TARGET_LANGUAGE_MISMATCH = "target_language_mismatch"
    MISSING_SOURCE = "missing_source"
    INVALID_LEARNING_OBJECT = "invalid_learning_object"
    MISSING_CONCEPT = "missing_concept"
    UNSUPPORTED_ACTIVITY = "unsupported_activity"
    MISSING_REQUIRED_CONTEXT = "missing_required_context"
    INVALID_CONSTRAINT = "invalid_constraint"
    OTHER_STRUCTURAL_REASON = "other_structural_reason"


class EligibilityReason(BaseModel):
    code: EligibilityReasonCode
    message: str


class EligibilityResult(BaseModel):
    candidate_id: str
    status: EligibilityStatus
    eligible: bool
    reasons: list[EligibilityReason] = Field(default_factory=list)
    candidate: PlannerCandidate


class EligibilityEvaluation(BaseModel):
    user_id: UUID
    target_language_code: str
    eligible_candidates: list[PlannerCandidate] = Field(default_factory=list)
    rejected_candidates: list[EligibilityResult] = Field(default_factory=list)
    results: list[EligibilityResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CandidateScoreFactor(BaseModel):
    name: str
    value: float | None = Field(default=None, ge=0, le=1)
    configured_weight: float = Field(ge=0, le=1)
    effective_weight: float = Field(default=0, ge=0, le=1)
    weighted_score: float = Field(default=0, ge=0, le=1)
    status: str
    source: str
    reason: str
    overlaps_with_learner_relevance: bool = False


class CandidateScore(BaseModel):
    total_score: float = Field(ge=0, le=1)
    factors: dict[str, CandidateScoreFactor] = Field(default_factory=dict)
    scoring_version: str
    diagnostics: dict[str, Any] = Field(default_factory=dict)


class ScoredCandidate(BaseModel):
    candidate: PlannerCandidate
    score: CandidateScore


class CandidateScoringEvaluation(BaseModel):
    user_id: UUID
    target_language_code: str
    scored_candidates: list[ScoredCandidate] = Field(default_factory=list)
    rejected_candidates: list[EligibilityResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SelectedCandidate(BaseModel):
    scored_candidate: ScoredCandidate
    selection_reason: str
    selection_metadata: dict[str, Any] = Field(default_factory=dict)


class CandidateSelectionEvaluation(BaseModel):
    user_id: UUID
    target_language_code: str
    selected_candidates: list[SelectedCandidate] = Field(default_factory=list)
    unselected_candidates: list[ScoredCandidate] = Field(default_factory=list)
    rejected_candidates: list[EligibilityResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class OrderedCandidate(BaseModel):
    selected_candidate: SelectedCandidate
    sequence_position: int = Field(gt=0)
    sequencing_reason: str
    sequencing_metadata: dict[str, Any] = Field(default_factory=dict)


class CandidateSequencingEvaluation(BaseModel):
    user_id: UUID
    target_language_code: str
    ordered_candidates: list[OrderedCandidate] = Field(default_factory=list)
    unselected_candidates: list[ScoredCandidate] = Field(default_factory=list)
    rejected_candidates: list[EligibilityResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SessionAssemblyResult(BaseModel):
    user_id: UUID
    session: LearningSession
    activities: list[SessionActivity] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlannerContext(BaseModel):
    user_id: UUID
    target_language_code: str
    language_preference: UserLanguagePreference
    learner_skill_states: list[LearnerSkillState] = Field(default_factory=list)
    concept_mastery: list[ConceptMastery] = Field(default_factory=list)
    relevant_learning_objects: list[LearningObject] = Field(default_factory=list)
    learner_relevance: list[LearnerRelevanceResult] = Field(default_factory=list)
    activity_evidence_policies: list[ActivityEvidencePolicy] = Field(default_factory=list)
    candidates: list[PlannerCandidate] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlannerDecision(BaseModel):
    request: PlannerRequest
    context: PlannerContext
    status: str
    selected_candidates: list[PlannerCandidate] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)

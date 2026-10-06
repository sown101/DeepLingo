from datetime import UTC, datetime
from enum import Enum
from importlib.metadata import PackageNotFoundError, version
from math import isfinite
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.learning.contracts import AudioContext, LearningSession, SessionActivity
from app.kernel.activity_types import ActivityType
from app.modules.assessment.contracts import Assessment, Attempt, Evidence


class ReviewMode(str, Enum):
    CONCEPT_TO_MEANING = "concept_to_meaning"
    MEANING_TO_CONCEPT = "meaning_to_concept"
    AUDIO_TO_TEXT = "audio_to_text"
    TEXT_TO_MEANING = "text_to_meaning"
    PRODUCTION_PROMPT = "production_prompt"
    SHADOWING_PROMPT = "shadowing_prompt"


class FSRSState(str, Enum):
    NEW = "new"
    LEARNING = "learning"
    REVIEW = "review"
    RELEARNING = "relearning"


class ReviewRating(str, Enum):
    AGAIN = "again"
    HARD = "hard"
    GOOD = "good"
    EASY = "easy"


ReviewGrade = ReviewRating


class ReviewUpdateStatus(str, Enum):
    UPDATE = "update"
    NO_UPDATE = "no_update"


class ReviewCandidateStatus(str, Enum):
    NEW = "new"
    DUE = "due"
    OVERDUE = "overdue"


class ReviewEligibilityReason(str, Enum):
    WRONG_OWNER = "wrong_owner"
    INVALID_REVIEW_STATE = "invalid_review_state"
    MISSING_CONCEPT = "missing_concept"
    INVALID_REVIEW_MODE = "invalid_review_mode"
    INVALID_LANGUAGE = "invalid_language"
    MISSING_REQUIRED_CONTEXT = "missing_required_context"
    UNSUPPORTED_REVIEW_MODE = "unsupported_review_mode"
    OTHER_STRUCTURAL_REASON = "other_structural_reason"


class ReviewScoreFactorName(str, Enum):
    MASTERY_GAP = "mastery_gap"
    SKILL_GAP = "skill_gap"
    RELEVANCE = "relevance"
    LEARNING_VALUE = "learning_value"
    DIFFICULTY_FIT = "difficulty_fit"
    OVERDUE_SIGNAL = "overdue_signal"


class ReviewScoreFactorStatus(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


REVIEW_SELECTION_MAX_CANDIDATES = 50


class NoReviewUpdateReason(str, Enum):
    EXPOSURE_ONLY = "exposure_only"
    NO_VALIDATED_OUTCOME = "no_validated_outcome"
    DUPLICATE_ASSESSMENT = "duplicate_assessment"
    UNSUPPORTED_ACTIVITY = "unsupported_activity"
    MISSING_ASSESSMENT = "missing_assessment"
    MISSING_EVIDENCE = "missing_evidence"
    INVALID_ASSESSMENT = "invalid_assessment"
    LOW_CONFIDENCE = "low_confidence"
    UNCERTAIN_SEMANTIC_ASSESSMENT = "uncertain_semantic_assessment"
    INSUFFICIENT_MAPPING = "insufficient_mapping"
    MISSING_REVIEW_STATE = "missing_review_state"
    INVALID_REVIEW_MODE = "invalid_review_mode"


REVIEW_RATING_TO_FSRS_VALUE = {
    ReviewRating.AGAIN: 1,
    ReviewRating.HARD: 2,
    ReviewRating.GOOD: 3,
    ReviewRating.EASY: 4,
}


class FSRSLibraryInfo(BaseModel):
    package_name: str = "fsrs"
    installed_version: str | None = None
    selected_version: str = "6.3.1"
    scheduler_class: str = "fsrs.Scheduler"
    card_class: str = "fsrs.Card"
    state_representation: str = "py-fsrs 6.x Card fields mapped to v3.review_states columns"
    execution_enabled: bool = True


def fsrs_library_info() -> FSRSLibraryInfo:
    try:
        installed = version("fsrs")
    except PackageNotFoundError:
        installed = None
    return FSRSLibraryInfo(installed_version=installed)


class ReviewState(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID | None = None
    user_id: UUID
    concept_id: UUID
    review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING
    state: FSRSState = Field(default=FSRSState.NEW, alias="fsrs_state")
    due_at: datetime
    stability: float = Field(default=0, ge=0)
    difficulty: float = Field(default=0, ge=0, le=10)
    elapsed_days: int = Field(default=0, ge=0)
    scheduled_days: int = Field(default=0, ge=0)
    reps: int = Field(default=0, ge=0)
    lapses: int = Field(default=0, ge=0)
    version: int = Field(default=0, ge=0)
    last_reviewed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @model_validator(mode="after")
    def validate_initial_state(self) -> "ReviewState":
        if self.state == FSRSState.NEW:
            if self.reps != 0:
                raise ValueError("new review state cannot have reps")
            if self.lapses != 0:
                raise ValueError("new review state cannot have lapses")
            if self.last_reviewed_at is not None:
                raise ValueError("new review state cannot have last_reviewed_at")
        return self


class ReviewStateRead(BaseModel):
    user_id: UUID
    concept_id: UUID
    review_mode: ReviewMode
    status: str
    review_state: ReviewState | None = None
    fsrs: FSRSLibraryInfo = Field(default_factory=fsrs_library_info)


class ReviewCandidate(BaseModel):
    candidate_id: str
    concept_id: UUID
    review_mode: ReviewMode
    review_state_id: UUID
    source_review_state_version: int | None = Field(default=None, ge=0)
    language_code: str
    status: ReviewCandidateStatus
    due_at: datetime
    state: FSRSState
    overdue_by_seconds: int = Field(default=0, ge=0)


class ReviewCandidateList(BaseModel):
    items: list[ReviewCandidate] = Field(default_factory=list)
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewCandidateEligibility(BaseModel):
    candidate_id: str
    concept_id: UUID
    review_mode: ReviewMode | str
    review_state_id: UUID | None = None
    source_review_state_version: int | None = Field(default=None, ge=0)
    language_code: str | None = None
    candidate_status: ReviewCandidateStatus | None = None
    eligible: bool
    reasons: list[ReviewEligibilityReason] = Field(default_factory=list)


class ReviewCandidateEligibilityList(BaseModel):
    items: list[ReviewCandidateEligibility] = Field(default_factory=list)
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewScoreFactor(BaseModel):
    name: ReviewScoreFactorName
    value: float | None = None
    configured_weight: float = Field(ge=0, le=1)
    effective_weight: float = Field(default=0, ge=0, le=1)
    weighted_score: float = Field(default=0, ge=0, le=1)
    status: ReviewScoreFactorStatus
    source: str
    reason: str | None = None

    @field_validator("value")
    @classmethod
    def validate_score_value(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not isfinite(value) or value < 0 or value > 1:
            raise ValueError("review score factor value must be between 0 and 1")
        return value

    @model_validator(mode="after")
    def validate_factor_state(self) -> "ReviewScoreFactor":
        if self.status == ReviewScoreFactorStatus.AVAILABLE and self.value is None:
            raise ValueError("available review score factor requires a value")
        if self.status == ReviewScoreFactorStatus.UNAVAILABLE and self.value is not None:
            raise ValueError("unavailable review score factor cannot include a value")
        return self


class ReviewScoreFactors(BaseModel):
    mastery_gap: ReviewScoreFactor
    skill_gap: ReviewScoreFactor
    relevance: ReviewScoreFactor
    learning_value: ReviewScoreFactor
    difficulty_fit: ReviewScoreFactor
    overdue_signal: ReviewScoreFactor


class ReviewCandidateScore(BaseModel):
    candidate_id: str
    concept_id: UUID
    review_mode: ReviewMode | str
    review_state_id: UUID | None = None
    source_review_state_version: int | None = Field(default=None, ge=0)
    language_code: str | None = None
    candidate_status: ReviewCandidateStatus | None = None
    eligible: bool
    score: float | None = Field(default=None, ge=0, le=1)
    factors: ReviewScoreFactors | None = None
    eligibility: ReviewCandidateEligibility
    scoring_policy_version: str
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_scoring_shape(self) -> "ReviewCandidateScore":
        if self.eligible:
            if self.score is None or self.factors is None:
                raise ValueError("eligible scored review candidate requires score and factors")
        else:
            if self.score is not None:
                raise ValueError("ineligible review candidate cannot include score")
        return self


class ReviewCandidateScoreList(BaseModel):
    items: list[ReviewCandidateScore] = Field(default_factory=list)
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_candidates: int = Field(default=10, ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES)


class SelectedReviewCandidate(BaseModel):
    candidate_id: str
    concept_id: UUID
    review_mode: ReviewMode | str
    review_state_id: UUID | None = None
    source_review_state_version: int | None = Field(default=None, ge=0)
    language_code: str | None = None
    candidate_status: ReviewCandidateStatus | None = None
    score: float = Field(ge=0, le=1)
    rank_position: int = Field(ge=1)
    selection_position: int = Field(ge=1)
    selection_reason: str
    scoring_policy_version: str
    selection_policy_version: str


class ReviewSelectionResult(BaseModel):
    selected: list[SelectedReviewCandidate] = Field(default_factory=list)
    count: int = Field(ge=0)
    max_candidates: int = Field(ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES)
    generated_at: datetime
    selection_policy_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_selection_count(self) -> "ReviewSelectionResult":
        if self.count != len(self.selected):
            raise ValueError("selection count must match selected candidates")
        if self.count > self.max_candidates:
            raise ValueError("selection count cannot exceed max_candidates")
        return self


class ReviewContextResolutionStatus(str, Enum):
    RESOLVED = "resolved"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"


class ReviewContextResolutionReason(str, Enum):
    MISSING_SELECTED_CANDIDATE = "missing_selected_candidate"
    MISSING_CONCEPT = "missing_concept"
    MISSING_LEARNING_OBJECT = "missing_learning_object"
    INCOMPATIBLE_LEARNING_OBJECT = "incompatible_learning_object"
    MISSING_SOURCE_SEGMENT = "missing_source_segment"
    MISSING_SOURCE_TEXT = "missing_source_text"
    MISSING_TRANSCRIPT = "missing_transcript"
    INVALID_LANGUAGE = "invalid_language"
    UNSUPPORTED_REVIEW_MODE = "unsupported_review_mode"
    MISSING_REQUIRED_AUDIO = "missing_required_audio"
    AMBIGUOUS_CONTEXT = "ambiguous_context"


class ReviewContext(BaseModel):
    concept_id: UUID
    review_mode: ReviewMode
    learning_object_id: UUID
    transcript_segment_id: UUID
    source_text: str
    language_code: str
    translation: str | None = None
    translation_language_code: str | None = None
    romanizations: list[dict[str, Any]] = Field(default_factory=list)
    evidence_text: str
    previous_context: str | None = None
    next_context: str | None = None
    start_ms: int
    end_ms: int
    audio_context: AudioContext | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("source_text", "evidence_text")
    @classmethod
    def require_context_text(cls, value: str) -> str:
        text = " ".join((value or "").strip().split())
        if not text:
            raise ValueError("review context text fields must be non-empty")
        return text


class ReviewContextResolutionResult(BaseModel):
    status: ReviewContextResolutionStatus
    context: ReviewContext | None = None
    selected_candidate: SelectedReviewCandidate | None = None
    reason: ReviewContextResolutionReason | None = None
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_context_status(self) -> "ReviewContextResolutionResult":
        if self.status == ReviewContextResolutionStatus.RESOLVED:
            if self.context is None or self.reason is not None:
                raise ValueError("resolved review context requires context and no unresolved reason")
        else:
            if self.context is not None or self.reason is None:
                raise ValueError("unresolved review context requires a reason and no context")
        return self


class ReviewActivityPlanStatus(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNRESOLVED = "unresolved"


class ReviewActivityPlanReason(str, Enum):
    CONTEXT_UNRESOLVED = "context_unresolved"
    UNSUPPORTED_REVIEW_MODE = "unsupported_review_mode"
    MISSING_REQUIRED_CONTEXT = "missing_required_context"
    MISSING_SOURCE_TEXT = "missing_source_text"
    MISSING_TRANSLATION = "missing_translation"
    MISSING_AUDIO = "missing_audio"
    MISSING_PRODUCTION_CONTEXT = "missing_production_context"
    INCOMPATIBLE_CONTEXT = "incompatible_context"
    UNSUPPORTED_ACTIVITY_TYPE = "unsupported_activity_type"
    UNSUPPORTED_GENERATION_CAPABILITY = "unsupported_generation_capability"
    UNSUPPORTED_ASSESSMENT_CAPABILITY = "unsupported_assessment_capability"
    UNSUPPORTED_EVIDENCE_CAPABILITY = "unsupported_evidence_capability"


class ReviewActivityPlan(BaseModel):
    status: ReviewActivityPlanStatus
    review_mode: ReviewMode
    activity_type: ActivityType | None = None
    concept_id: UUID | None = None
    learning_object_id: UUID | None = None
    transcript_segment_id: UUID | None = None
    required_context: dict[str, bool] = Field(default_factory=dict)
    reason: ReviewActivityPlanReason | None = None
    mapping_policy_version: str
    generation_capability: str
    assessment_capability: str
    evidence_capability: str
    review_scheduling_compatible: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_plan_shape(self) -> "ReviewActivityPlan":
        if self.status == ReviewActivityPlanStatus.SUPPORTED:
            if self.activity_type is None or self.concept_id is None or self.learning_object_id is None:
                raise ValueError("supported review activity plan requires activity and trusted source identity")
            if self.reason is not None:
                raise ValueError("supported review activity plan cannot include an unresolved reason")
        else:
            if self.reason is None:
                raise ValueError("unsupported or unresolved review activity plan requires a reason")
        return self


class ReviewEvent(BaseModel):
    id: UUID | None = None
    review_state_id: UUID
    assessment_id: UUID
    attempt_id: UUID | None = None
    review_mode: ReviewMode
    rating: ReviewRating
    previous_scheduling_state: dict[str, Any]
    resulting_scheduling_state: dict[str, Any]
    reviewed_at: datetime
    created_at: datetime | None = None
    provenance: str | None = None

    @field_validator("rating", mode="before")
    @classmethod
    def parse_fsrs_rating(cls, value) -> ReviewRating:
        if isinstance(value, ReviewRating):
            return value
        if isinstance(value, int):
            for rating, fsrs_value in REVIEW_RATING_TO_FSRS_VALUE.items():
                if fsrs_value == value:
                    return rating
        return ReviewRating(value)

    @field_validator("previous_scheduling_state", "resulting_scheduling_state")
    @classmethod
    def reject_payload_leaks(cls, value: dict[str, Any]) -> dict[str, Any]:
        forbidden = {
            "answer",
            "answers",
            "expected_answer",
            "expected_response",
            "prompt",
            "prompts",
            "raw_ai_diagnostics",
            "model_metadata",
            "llm",
            "transcript",
            "response_payload",
        }
        keys = _flatten_keys(value)
        leaked = sorted(key for key in keys if key in forbidden)
        if leaked:
            raise ValueError("review event scheduling snapshots cannot contain answer, prompt, or model diagnostics")
        return value


class ReviewTransitionPreview(BaseModel):
    review_state: ReviewState
    rating: ReviewRating
    fsrs: FSRSLibraryInfo = Field(default_factory=fsrs_library_info)
    status: str = "not_implemented"
    message: str = "Use ReviewScheduler for trusted FSRS transitions; preview transitions are not implemented."


class ReviewUpdateContext(BaseModel):
    current_user_id: UUID
    activity: SessionActivity
    attempt: Attempt
    learning_session: LearningSession | None = None
    assessment: Assessment | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    assessment_status: str


class ReviewUpdateDecision(BaseModel):
    status: ReviewUpdateStatus
    user_id: UUID
    concept_id: UUID | None = None
    activity_id: UUID
    attempt_id: UUID
    assessment_id: UUID | None = None
    learning_object_id: UUID | None = None
    review_mode: ReviewMode | None = None
    grade: ReviewGrade | None = None
    provenance: str
    reason: NoReviewUpdateReason | None = None

    @model_validator(mode="after")
    def validate_decision(self) -> "ReviewUpdateDecision":
        if self.status == ReviewUpdateStatus.UPDATE:
            if self.concept_id is None or self.assessment_id is None:
                raise ValueError("review update requires trusted concept and assessment identity")
            if self.review_mode is None or self.grade is None:
                raise ValueError("review update requires review mode and grade")
            if self.reason is not None:
                raise ValueError("review update cannot include no-update reason")
        if self.status == ReviewUpdateStatus.NO_UPDATE and self.reason is None:
            raise ValueError("no-update decision requires a reason")
        return self


class ReviewSchedulingResult(BaseModel):
    decision: ReviewUpdateDecision
    previous_state: ReviewState
    review_state: ReviewState
    review_event: ReviewEvent
    fsrs: FSRSLibraryInfo = Field(default_factory=fsrs_library_info)
    status: str = "created"


def initial_review_state(
    *,
    user_id: UUID,
    concept_id: UUID,
    review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    due_at: datetime | None = None,
) -> ReviewState:
    return ReviewState(
        user_id=user_id,
        concept_id=concept_id,
        review_mode=review_mode,
        due_at=due_at or datetime.now(UTC),
        state=FSRSState.NEW,
        stability=0,
        difficulty=0,
        elapsed_days=0,
        scheduled_days=0,
        reps=0,
        lapses=0,
        last_reviewed_at=None,
    )


def serialize_review_state_for_insert(review_state: ReviewState) -> dict[str, Any]:
    payload = review_state.model_dump(by_alias=True)
    payload.pop("id", None)
    payload.pop("created_at", None)
    payload.pop("updated_at", None)
    payload["user_id"] = str(review_state.user_id)
    payload["concept_id"] = str(review_state.concept_id)
    payload["review_mode"] = review_state.review_mode.value
    payload["fsrs_state"] = review_state.state.value
    payload["due_at"] = review_state.due_at.isoformat()
    if review_state.last_reviewed_at is not None:
        payload["last_reviewed_at"] = review_state.last_reviewed_at.isoformat()
    return payload


def serialize_review_state_for_update(review_state: ReviewState) -> dict[str, Any]:
    payload = serialize_review_state_for_insert(review_state)
    return payload


def serialize_review_event_for_insert(event: ReviewEvent) -> dict[str, Any]:
    payload = event.model_dump()
    payload.pop("id", None)
    payload.pop("created_at", None)
    payload["review_state_id"] = str(event.review_state_id)
    payload["assessment_id"] = str(event.assessment_id)
    payload["attempt_id"] = str(event.attempt_id) if event.attempt_id else None
    payload["review_mode"] = event.review_mode.value
    payload["rating"] = REVIEW_RATING_TO_FSRS_VALUE[event.rating]
    payload["reviewed_at"] = event.reviewed_at.isoformat()
    payload["provenance"] = event.provenance or "review_update_policy"
    return payload


def scheduling_snapshot(review_state: ReviewState) -> dict[str, Any]:
    return {
        "review_state_id": str(review_state.id) if review_state.id else None,
        "user_id": str(review_state.user_id),
        "concept_id": str(review_state.concept_id),
        "review_mode": review_state.review_mode.value,
        "fsrs_state": review_state.state.value,
        "stability": review_state.stability,
        "difficulty": review_state.difficulty,
        "elapsed_days": review_state.elapsed_days,
        "scheduled_days": review_state.scheduled_days,
        "reps": review_state.reps,
        "lapses": review_state.lapses,
        "version": review_state.version,
        "due_at": review_state.due_at.isoformat(),
        "last_reviewed_at": review_state.last_reviewed_at.isoformat() if review_state.last_reviewed_at else None,
    }


def _flatten_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        keys: set[str] = set()
        for key, nested in value.items():
            keys.add(str(key).casefold())
            keys.update(_flatten_keys(nested))
        return keys
    if isinstance(value, list):
        keys = set()
        for item in value:
            keys.update(_flatten_keys(item))
        return keys
    return set()

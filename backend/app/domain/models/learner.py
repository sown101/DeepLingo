from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learner.contracts import ConceptMastery, LearnerSkillState, MasteryDimension, SkillContribution


class ActivityType(str, Enum):
    WATCH = "watch"
    NOTICE = "notice"
    MCQ = "mcq"
    CLOZE = "cloze"
    DICTATION = "dictation"
    RECALL = "recall"
    TRANSLATION = "translation"
    SENTENCE_BUILD = "sentence_build"
    SPEAKING = "speaking"
    SHADOWING = "shadowing"
    ROLEPLAY = "roleplay"
    REVIEW = "review"


class LearningSession(BaseModel):
    id: UUID
    user_id: UUID
    language_code: str
    type: str
    status: str = "planned"
    goal: dict[str, Any] = Field(default_factory=dict)
    time_budget_seconds: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SessionActivity(BaseModel):
    id: UUID
    session_id: UUID
    concept_id: UUID | None = None
    learning_object_id: UUID | None = None
    activity_type: ActivityType
    position: int = Field(gt=0)
    review_origin: bool = False
    review_mode: str | None = None
    review_state_id: UUID | None = None
    source_review_state_version: int | None = Field(default=None, ge=0)
    review_provenance_version: str | None = None
    prompt_payload: dict[str, Any] = Field(default_factory=dict)
    expected_response_payload: dict[str, Any] | None = None
    status: str = "planned"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Attempt(BaseModel):
    id: UUID | None = None
    submission_id: UUID | None = None  # Historical rows predate transport identity.
    activity_id: UUID
    user_id: UUID
    attempt_number: int = Field(default=1, gt=0)
    status: str = "submitted"
    response_payload: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    submitted_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    client_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AttemptCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: UUID
    attempt_number: int = Field(default=1, gt=0)
    response_payload: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    submitted_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    client_metadata: dict[str, Any] = Field(default_factory=dict)


class Assessment(BaseModel):
    id: UUID | None = None
    attempt_id: UUID
    assessor_type: str = "deterministic"
    meaning_score: float | None = Field(default=None, ge=0, le=1)
    grammar_score: float | None = Field(default=None, ge=0, le=1)
    naturalness_score: float | None = Field(default=None, ge=0, le=1)
    pronunciation_score: float | None = Field(default=None, ge=0, le=1)
    fluency_score: float | None = Field(default=None, ge=0, le=1)
    overall_score: float | None = Field(default=None, ge=0, le=1)
    feedback: dict[str, Any] = Field(default_factory=dict)
    raw_ai_diagnostics: dict[str, Any] | None = None
    assessed_at: datetime | None = None
    created_at: datetime | None = None


class Evidence(BaseModel):
    user_id: UUID
    concept_id: UUID
    attempt_id: UUID
    assessment_id: UUID | None = None
    activity_id: UUID
    learning_object_id: UUID | None = None
    dimension: MasteryDimension
    score: float = Field(ge=0, le=1)
    weight: float = Field(default=1, gt=0, le=5)
    confidence: float = Field(default=0.6, ge=0, le=1)
    provenance: str = "deterministic_assessment"


class AssessmentResult(BaseModel):
    attempt: Attempt
    assessment: Assessment | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    mastery: ConceptMastery | None = None
    skill_contributions: list["SkillContribution"] = Field(default_factory=list)
    skill_states: list[LearnerSkillState] = Field(default_factory=list)
    review_update: dict[str, Any] | None = None
    review_schedule: dict[str, Any] | None = None
    status: str
    messages: list[str] = Field(default_factory=list)



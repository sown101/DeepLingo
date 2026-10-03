from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.models.v3 import Profile, UserLanguagePreference


class SkillType(str, Enum):
    LISTENING = "listening"
    READING = "reading"
    VOCABULARY = "vocabulary"
    GRAMMAR = "grammar"
    SPEAKING = "speaking"
    PRONUNCIATION = "pronunciation"


class MasteryState(str, Enum):
    UNKNOWN = "unknown"
    INTRODUCED = "introduced"
    FAMILIAR = "familiar"
    UNDERSTOOD = "understood"
    WEAK = "weak"
    MASTERED = "mastered"


class LearnerSkillState(BaseModel):
    user_id: UUID
    language_code: str
    skill: SkillType
    score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    sample_count: int = Field(ge=0)
    version: int = Field(default=0, ge=0)
    updated_at: datetime | None = None


class ConceptMastery(BaseModel):
    user_id: UUID
    concept_id: UUID
    recognition: float = Field(ge=0, le=1)
    comprehension: float = Field(ge=0, le=1)
    listening: float = Field(ge=0, le=1)
    recall: float = Field(ge=0, le=1)
    production: float = Field(ge=0, le=1)
    speaking: float = Field(ge=0, le=1)
    overall: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    state: MasteryState = MasteryState.UNKNOWN
    sample_count: int = Field(ge=0)
    version: int = Field(default=0, ge=0)
    last_seen_at: datetime | None = None
    last_assessed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConceptMasteryRead(BaseModel):
    user_id: UUID
    concept_id: UUID
    status: str
    mastery: ConceptMastery | None = None


class LearnerModelSnapshot(BaseModel):
    user_id: UUID
    profile: Profile | None = None
    language_preferences: list[UserLanguagePreference] = Field(default_factory=list)
    skill_states: list[LearnerSkillState] = Field(default_factory=list)
    missing_skill_states: list[dict[str, str]] = Field(default_factory=list)


class LearnerInitializationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_codes: list[str] = Field(default_factory=list)
    create_profile: bool = True

    @field_validator("language_codes")
    @classmethod
    def normalize_language_codes(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for code in value:
            text = (code or "").strip().casefold()
            if not text:
                raise ValueError("language_codes cannot contain empty values")
            if text not in seen:
                normalized.append(text)
                seen.add(text)
        return normalized


class LearnerInitializationResult(BaseModel):
    user_id: UUID
    profile_status: str
    initialized_skill_states: list[LearnerSkillState] = Field(default_factory=list)
    existing_skill_states: list[LearnerSkillState] = Field(default_factory=list)


class LanguagePreferenceUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_level: str | None = None
    learning_goal: str | None = None
    is_primary: bool = False
    preferences: dict[str, Any] = Field(default_factory=dict)


class LearnerLanguageProfile(BaseModel):
    learning_language: str | None = None
    support_language: str | None = None
    is_complete: bool = False


class LearnerLanguageProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learning_language: str
    support_language: str

    @field_validator("learning_language", "support_language")
    @classmethod
    def normalize_language_code(cls, value: str) -> str:
        normalized = (value or "").strip().casefold()
        if not normalized:
            raise ValueError("language code cannot be empty")
        return normalized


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


class MasteryDimension(str, Enum):
    RECOGNITION = "recognition"
    COMPREHENSION = "comprehension"
    LISTENING = "listening"
    RECALL = "recall"
    PRODUCTION = "production"
    SPEAKING = "speaking"
    PRONUNCIATION = "pronunciation"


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


class SkillContribution(BaseModel):
    user_id: UUID
    language_code: str
    skill: SkillType
    evidence_score: float = Field(ge=0, le=1)
    evidence_confidence: float = Field(ge=0, le=1)
    evidence_weight: float = Field(default=1, gt=0, le=5)
    evidence_dimension: MasteryDimension
    attempt_id: UUID
    assessment_id: UUID | None = None
    concept_id: UUID
    learning_object_id: UUID | None = None
    provenance: str

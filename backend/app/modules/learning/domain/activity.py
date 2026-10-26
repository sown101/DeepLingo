from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.learning.domain.audio import AudioContext
from app.modules.assessment.contracts import ActivityEvidencePolicy
from app.modules.content.contracts import (
    Concept,
    LearningObject,
    SegmentRomanization,
    SegmentTranslation,
    TranscriptSegment,
    Video,
    VideoTranscript,
)
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import LearningSession, SessionActivity


class ActivityCapabilityStatus(str, Enum):
    SUPPORTED = "supported"
    DEFERRED = "deferred"
    UNSUPPORTED = "unsupported"


class ActivityGenerationStrategy(str, Enum):
    NONE = "none"
    DETERMINISTIC = "deterministic"
    AI = "ai"


class ActivityCapability(BaseModel):
    activity_type: ActivityType
    status: ActivityCapabilityStatus
    reason: str
    allowed_future_strategies: list[ActivityGenerationStrategy] = Field(default_factory=list)
    evidence_policy: ActivityEvidencePolicy


class GenerationContext(BaseModel):
    user_id: UUID
    session: LearningSession
    session_activity: SessionActivity
    learning_object: LearningObject
    concept: Concept
    video: Video | None = None
    transcript_segment: TranscriptSegment | None = None
    transcript: VideoTranscript | None = None
    translation: SegmentTranslation | None = None
    support_language_code: str | None = None
    romanizations: list[SegmentRomanization] = Field(default_factory=list)
    evidence_policy: ActivityEvidencePolicy
    audio_context: AudioContext | None = None


class ActivityGenerationRequest(BaseModel):
    user_id: UUID
    session_activity_id: UUID
    activity_type: ActivityType
    language_code: str
    learning_object_id: UUID
    concept_id: UUID
    context: GenerationContext
    capability: ActivityCapability


class GeneratedActivity(BaseModel):
    session_activity_id: UUID
    activity_type: ActivityType
    prompt_payload: dict[str, Any] = Field(default_factory=dict)
    expected_response_payload: dict[str, Any] | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)
    generation_strategy: ActivityGenerationStrategy = ActivityGenerationStrategy.NONE
    generation_version: str
    status: str


class ActivityGenerationResult(BaseModel):
    request: ActivityGenerationRequest
    generated_activity: GeneratedActivity | None = None
    status: str
    messages: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMMCQActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_option: int = Field(ge=0, le=3)
    explanation: str
    source_span: str

    @field_validator("question", "explanation", "source_span")
    @classmethod
    def require_non_empty_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("MCQ fields must be non-empty")
        return value.strip()

    @field_validator("options")
    @classmethod
    def require_four_non_empty_options(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value]
        if any(not item for item in normalized):
            raise ValueError("MCQ options must be non-empty")
        return normalized


class LLMClozeActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    original_source_text: str
    cloze_text: str
    target_span: str
    expected_answer: str
    explanation: str | None = None
    source_span: str

    @field_validator("original_source_text", "cloze_text", "target_span", "expected_answer", "source_span")
    @classmethod
    def require_non_empty_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("CLOZE fields must be non-empty")
        return value.strip()

    @field_validator("explanation")
    @classmethod
    def normalize_optional_explanation(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

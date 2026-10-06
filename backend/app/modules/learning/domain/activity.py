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


class TranslationSemanticTarget(BaseModel):
    """Server-owned rubric for one Concept occurrence; never a learner DTO."""

    model_config = ConfigDict(extra="forbid")

    rubric_version: str = "translation-semantic-target-v1"
    concept_id: UUID
    learning_object_id: UUID
    transcript_segment_id: UUID
    concept_type: str
    concept_text: str
    concept_sense_key: str
    target_text: str
    contextual_meaning: str
    source_language: str
    response_language: str

    @field_validator(
        "rubric_version",
        "concept_type",
        "concept_text",
        "concept_sense_key",
        "target_text",
        "contextual_meaning",
        "source_language",
        "response_language",
    )
    @classmethod
    def require_translation_rubric_text(cls, value: str) -> str:
        normalized = " ".join((value or "").strip().split())
        if not normalized:
            raise ValueError("translation semantic target fields must be non-empty")
        if len(normalized) > 1000:
            raise ValueError("translation semantic target fields must be concise")
        return normalized


class ProductionSemanticTarget(BaseModel):
    """Server-owned SENTENCE_BUILD rubric; never serialize as a learner DTO."""

    model_config = ConfigDict(extra="forbid")

    rubric_version: str = "production-semantic-target-v1"
    concept_id: UUID
    learning_object_id: UUID
    transcript_segment_id: UUID
    concept_type: str
    canonical_target_expression: str
    concept_sense_key: str
    occurrence_text: str
    contextual_meaning: str
    learning_language: str
    support_language: str
    source_occurrence: str
    production_requirement: str = "independent_target_concept_usage"
    copy_policy: str = "exact_source_reproduction_is_not_independent_evidence"

    @field_validator(
        "rubric_version",
        "concept_type",
        "canonical_target_expression",
        "concept_sense_key",
        "occurrence_text",
        "contextual_meaning",
        "learning_language",
        "support_language",
        "source_occurrence",
        "production_requirement",
        "copy_policy",
    )
    @classmethod
    def require_production_rubric_text(cls, value: str) -> str:
        normalized = " ".join((value or "").strip().split())
        if not normalized:
            raise ValueError("production semantic target fields must be non-empty")
        if len(normalized) > 1000:
            raise ValueError("production semantic target fields must be concise")
        return normalized

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class Profile(BaseModel):
    id: UUID
    display_name: str | None = None
    timezone: str = "UTC"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class UserLanguagePreference(BaseModel):
    id: UUID | None = None
    user_id: UUID
    language_code: str
    support_language_code: str | None = None
    target_level: str | None = None
    declared_level: str | None = None
    daily_new_limit: int = 10
    learning_goal: str | None = None
    is_primary: bool = False
    preferences: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime | None = None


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


class MasteryDimension(str, Enum):
    RECOGNITION = "recognition"
    COMPREHENSION = "comprehension"
    LISTENING = "listening"
    RECALL = "recall"
    PRODUCTION = "production"
    SPEAKING = "speaking"
    PRONUNCIATION = "pronunciation"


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

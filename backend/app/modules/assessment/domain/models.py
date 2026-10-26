from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class AssessmentResult(BaseModel):
    attempt: Attempt
    assessment: Assessment | None = None
    review_update: dict[str, Any] | None = None
    review_schedule: dict[str, Any] | None = None
    status: str
    messages: list[str] = Field(default_factory=list)

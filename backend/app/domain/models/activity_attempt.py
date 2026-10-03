from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.models.learner import ActivityType


class AttemptSubmissionStatus(str, Enum):
    SUBMITTED = "submitted"


class AttemptSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID
    raw_response: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    submitted_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    client_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("raw_response", "client_metadata")
    @classmethod
    def require_object(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("value must be an object")
        return value

    @model_validator(mode="after")
    def validate_timing(self) -> "AttemptSubmission":
        if self.started_at and self.submitted_at and self.submitted_at < self.started_at:
            raise ValueError("submitted_at cannot be earlier than started_at")
        return self


class AttemptRecord(BaseModel):
    attempt_id: UUID
    submission_id: UUID
    session_activity_id: UUID
    attempt_number: int = Field(gt=0)
    activity_type: ActivityType
    status: AttemptSubmissionStatus = AttemptSubmissionStatus.SUBMITTED
    submitted_at: datetime | None = None


class AttemptSubmissionResult(BaseModel):
    status: AttemptSubmissionStatus
    attempt: AttemptRecord
    metadata: dict[str, Any] = Field(default_factory=dict)

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class AssessmentApplicationStatus(str, Enum):
    APPLIED = "applied"
    REUSED = "reused"
    CONFLICT = "conflict"


class AssessmentApplicationResult(BaseModel):
    status: AssessmentApplicationStatus
    assessment_id: UUID
    application_id: UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AssessmentApplicationCommit(BaseModel):
    user_id: UUID
    assessment_id: UUID
    attempt_id: UUID
    mastery: dict[str, Any] | None = None
    skill_states: list[dict[str, Any]] = Field(default_factory=list)
    review_transition: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


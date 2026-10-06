from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.learning.contracts import ActivityExecutionResult, LearningSession
from app.kernel.activity_types import ActivityType
from app.modules.review.domain.models import (
    REVIEW_SELECTION_MAX_CANDIDATES,
    ReviewCandidateStatus,
    ReviewMode,
)


class ReviewSessionStatus(str, Enum):
    NOTHING_DUE = "nothing_due"
    ACTIVE = "active"
    COMPLETED = "completed"
    MATERIALIZATION_FAILED = "materialization_failed"


class ReviewSessionStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_items: int = Field(default=10, ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES)
    target_language_code: str | None = None

    @field_validator("target_language_code")
    @classmethod
    def normalize_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().casefold()
        if not normalized:
            raise ValueError("target_language_code cannot be empty")
        return normalized


class ReviewQueuePreviewItem(BaseModel):
    concept_id: UUID
    review_mode: ReviewMode
    status: ReviewCandidateStatus
    language_code: str


class ReviewQueuePreview(BaseModel):
    available_count: int = Field(ge=0)
    due_count: int = Field(ge=0)
    overdue_count: int = Field(ge=0)
    new_count: int = Field(ge=0)
    preview: list[ReviewQueuePreviewItem] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewSessionProgress(BaseModel):
    total: int = Field(ge=0)
    completed: int = Field(ge=0)
    pending: int = Field(ge=0)
    ready: int = Field(ge=0)
    failed: int = Field(ge=0)
    remaining: int = Field(ge=0)
    current_position: int | None = Field(default=None, ge=1)


class ReviewSessionActivitySummary(BaseModel):
    session_activity_id: UUID
    position: int = Field(gt=0)
    status: str
    activity_type: ActivityType
    review_mode: ReviewMode | None = None
    concept_id: UUID | None = None
    learning_object_id: UUID | None = None
    ready: bool = False
    completed: bool = False
    failed: bool = False


class ReviewSessionState(BaseModel):
    status: ReviewSessionStatus
    session: LearningSession | None = None
    progress: ReviewSessionProgress
    activities: list[ReviewSessionActivitySummary] = Field(default_factory=list)
    current_activity: ActivityExecutionResult | None = None
    messages: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewSessionStartResult(ReviewSessionState):
    created: bool = False


class ReviewSessionNextResult(ReviewSessionState):
    pass

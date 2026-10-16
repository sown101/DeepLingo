from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.kernel.activity_types import ActivityType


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
    example_sentence_id: UUID | None = None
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

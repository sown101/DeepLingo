from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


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
    # Grading (B4.2): set once with the Attempt; null on a legacy Attempt that was never graded.
    outcome: str | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    graded_at: datetime | None = None
    effects: str | None = None
    grader: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GradedAnswer(BaseModel):
    """What one answer to an activity came to: stored once, replayed unchanged for the same submission."""

    status: str  # "created" or "reused"
    attempt_id: UUID
    outcome: str  # "correct" or "incorrect"
    score: float = Field(ge=0, le=1)
    effects: str  # "none", "practice_only" or "review_state"

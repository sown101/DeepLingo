from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.models.learner import ActivityType


class LearnerActivityProofResult(BaseModel):
    status: str
    session_activity_id: UUID | None = None
    activity_type: ActivityType | None = None
    generated: bool = False
    validated: bool = False
    persisted: bool = False
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

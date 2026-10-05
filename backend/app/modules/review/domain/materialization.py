from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.learning.contracts import ActivityType
from app.modules.review.domain.models import ReviewMode


class ReviewMaterializationStatus(str, Enum):
    RESERVED = "reserved"
    ACTIVE = "active"
    FAILED = "failed"


class ReviewMaterializationReservation(BaseModel):
    materialization_id: UUID
    user_id: UUID
    concept_id: UUID
    review_mode: ReviewMode
    review_state_id: UUID
    source_review_state_version: int = Field(ge=0)
    learning_session_id: UUID
    session_activity_id: UUID
    activity_type: ActivityType
    status: ReviewMaterializationStatus
    created: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learning.domain.validation import ValidatedActivity
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import SessionActivity


class ActivityPersistenceStatus(str, Enum):
    PERSISTED = "persisted"
    REUSED = "reused"
    CONFLICT = "conflict"


class PersistActivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    validated_activity: ValidatedActivity


class PersistedActivity(BaseModel):
    session_activity_id: UUID
    activity_type: ActivityType
    prompt_payload: dict[str, Any] = Field(default_factory=dict)
    expected_response_payload: dict[str, Any] | None = None
    status: str
    session_activity: SessionActivity
    persistence_identity: str


class ActivityPersistenceResult(BaseModel):
    status: ActivityPersistenceStatus
    session_activity_id: UUID
    activity_type: ActivityType
    persisted_activity: PersistedActivity | None = None
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

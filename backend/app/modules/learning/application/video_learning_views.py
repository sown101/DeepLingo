from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learning.application.views import ActivityExecutionResult


class VideoLearningStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KnownCheckStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learning_object_id: UUID


class VideoLearningSessionStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    session_type: str = "practice"
    status: str
    created: bool
    activity_count: int = Field(ge=1)
    next_session_activity_id: UUID | None = None


class VideoLearningSessionNext(BaseModel):
    session_id: UUID
    status: str
    activity_count: int = Field(ge=1)
    completed_count: int = Field(ge=0)
    current_activity: ActivityExecutionResult | None = None
    # Known checks only (ADR-020): whether the finished check marked the word known.
    known: bool | None = None

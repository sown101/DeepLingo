from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.learning.domain.audio import AudioExecutionPayload
from app.kernel.activity_types import ActivityType


class WatchExecution(BaseModel):
    video_id: UUID | str
    transcript_segment_id: UUID | str
    start_ms: int
    end_ms: int
    transcript_text: str


class NoticeExecution(BaseModel):
    evidence_text: str
    previous_context: str | None = None
    next_context: str | None = None
    concept_display: dict[str, str] = Field(default_factory=dict)


class DictationExecution(BaseModel):
    audio: AudioExecutionPayload
    start_ms: int
    end_ms: int
    prompt: str = "Type what you hear."


class MCQContext(BaseModel):
    """M1 S7d: where a Quick review sentence can be seen again ("Xem ngữ cảnh"); never the answer."""

    kind: Literal["video", "example"]
    library_item_id: UUID | None = None
    start_ms: int | None = Field(default=None, ge=0)
    source_kind: str | None = None


class MCQExecution(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    context: MCQContext | None = None


class ClozeExecution(BaseModel):
    cloze_text: str


class TranslationExecution(BaseModel):
    instruction: str
    source_text: str
    target_text: str
    response_language: str


class SentenceBuildExecution(BaseModel):
    instruction: str
    target_expression: str
    meaning_hint: str
    response_language: str


ActivityExecutionPayload = (
    WatchExecution
    | NoticeExecution
    | DictationExecution
    | MCQExecution
    | ClozeExecution
    | TranslationExecution
    | SentenceBuildExecution
)


class ActivityExecution(BaseModel):
    session_activity_id: UUID
    activity_type: ActivityType
    learning_object_id: UUID | None = None
    language_code: str
    execution: ActivityExecutionPayload


class ActivityExecutionResult(BaseModel):
    status: str
    activity: ActivityExecution | None = None
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

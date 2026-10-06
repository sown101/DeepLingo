from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


AUDIO_CONTEXT_PROVENANCE_VERSION = "audio-context-v1"


class AudioContextKind(str, Enum):
    SOURCE_MEDIA_WINDOW = "source_media_window"


class AudioContextAvailability(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class AudioContext(BaseModel):
    kind: Literal[AudioContextKind.SOURCE_MEDIA_WINDOW] = AudioContextKind.SOURCE_MEDIA_WINDOW
    provider: str
    video_id: UUID
    external_video_id: str | None = None
    transcript_segment_id: UUID
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    availability: AudioContextAvailability
    provenance_version: str = AUDIO_CONTEXT_PROVENANCE_VERSION
    watch_url: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def validate_window(self) -> "AudioContext":
        if self.end_ms <= self.start_ms:
            raise ValueError("AudioContext end_ms must be greater than start_ms")
        if self.availability == AudioContextAvailability.AVAILABLE and not self.external_video_id:
            raise ValueError("available source audio requires external_video_id")
        return self

    @property
    def is_available(self) -> bool:
        return self.availability == AudioContextAvailability.AVAILABLE


class AudioExecutionPayload(BaseModel):
    kind: Literal[AudioContextKind.SOURCE_MEDIA_WINDOW] = AudioContextKind.SOURCE_MEDIA_WINDOW
    provider: str
    external_video_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    watch_url: str | None = None

    @model_validator(mode="after")
    def validate_window(self) -> "AudioExecutionPayload":
        if self.end_ms <= self.start_ms:
            raise ValueError("AudioExecutionPayload end_ms must be greater than start_ms")
        return self


def audio_context_prompt_payload(audio_context: AudioContext) -> dict:
    return {
        "kind": audio_context.kind.value,
        "provider": audio_context.provider,
        "video_id": str(audio_context.video_id),
        "external_video_id": audio_context.external_video_id,
        "transcript_segment_id": str(audio_context.transcript_segment_id),
        "start_ms": audio_context.start_ms,
        "end_ms": audio_context.end_ms,
        "availability": audio_context.availability.value,
        "provenance_version": audio_context.provenance_version,
        "watch_url": audio_context.watch_url,
    }


def audio_context_execution_payload(audio_context: dict) -> AudioExecutionPayload:
    return AudioExecutionPayload(
        kind=AudioContextKind(audio_context["kind"]),
        provider=str(audio_context["provider"]),
        external_video_id=str(audio_context["external_video_id"]),
        start_ms=int(audio_context["start_ms"]),
        end_ms=int(audio_context["end_ms"]),
        watch_url=audio_context.get("watch_url"),
    )

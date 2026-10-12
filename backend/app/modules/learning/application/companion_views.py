"""Learner-facing voice-companion projections (ADR-018). Practice only: no scores, no internals."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompanionItemView(_View):
    id: str
    text: str
    meaning: str | None


class CompanionFrameView(_View):
    frame: str
    reason: str


class CompanionHintsView(_View):
    """The four-step ladder for the learner's next answer, opened one level at a time."""

    question: str | None
    items: list[CompanionItemView]
    frame: CompanionFrameView | None
    model_sentence: str | None


class CompanionCorrectionView(_View):
    quote: str
    suggestion: str
    note: str


class CompanionAudioView(_View):
    mime_type: str
    base64: str


class CompanionTurnView(_View):
    session_ticket: str | None = Field(description="Send back with the next turn; null when the session ended.")
    expires_at: datetime | None
    turn: int = Field(ge=0)
    max_turns: int
    finished: bool
    language_code: str
    support_language_code: str
    entry: Literal["video", "review", "home"]
    library_item_id: UUID | None
    topic: str
    learner_transcript: str | None
    reply: str
    reply_support: str
    hints: CompanionHintsView
    correction: CompanionCorrectionView | None
    used_items: list[CompanionItemView]
    next: Literal["continue", "retry", "close"]
    audio: CompanionAudioView | None
    audio_status: Literal["ready", "unavailable"]
    memory_status: Literal["ask", "on", "off"] = Field(
        description="ask: the learner has not decided about memory yet (show the consent prompt).")


class CompanionFinishView(_View):
    remembered: bool

"""Learner-facing voice-companion projections (ADR-018). Practice only: no scores, no internals."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learning.application.study_plan import StudyPlanItemView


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


class CompanionSenseView(_View):
    text: str
    part_of_speech: str | None


class CompanionPracticeSuggestionView(_View):
    """M1 S3: the companion suggests one tool on one study-region line; the learner decides."""

    tool: Literal["dictation", "shadowing"]
    segment_id: UUID
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    reason: str


class CompanionWordView(_View):
    """A word the companion looked up (ADR-021 G2): dictionary text with its source, not model text."""

    word: str
    headword: str
    senses: list[CompanionSenseView]
    source_name: str | None
    source_license: str | None
    source_url: str | None


class CompanionMemoryUsedView(_View):
    """A note the companion read for this conversation (ADR-021 G3), shown so the learner knows."""

    id: UUID
    kind: Literal["interest", "recurring_error", "practised_item", "preference", "session_summary"]
    text: str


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
    memory_used: list[CompanionMemoryUsedView] = Field(
        default_factory=list, description="Notes the companion read for this conversation (opening turn only).")
    follow_ups: list[StudyPlanItemView] = Field(
        default_factory=list, description="Next steps added to today's plan when the conversation ends (ADR-021 G4).")
    looked_up: list[CompanionWordView] = Field(
        default_factory=list, description="Dictionary entries for a word the learner used (ADR-021 G2).")
    practice_suggestion: CompanionPracticeSuggestionView | None = Field(
        default=None, description="A practice tool on one line of the study region (M1 S3); opens only on request.")


class CompanionFinishView(_View):
    remembered: bool
    follow_ups: list[StudyPlanItemView] = Field(default_factory=list)

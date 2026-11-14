"""Learner-facing projections of the agent's text channel. Practice only: no scores, no internals."""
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
    """A word the companion looked up: dictionary text with its source, not model text."""

    word: str
    headword: str
    senses: list[CompanionSenseView]
    source_name: str | None
    source_license: str | None
    source_url: str | None


class CompanionStudyRequestView(_View):
    """Practice the agent added to the learner's notebook (a corrected grammar point); the learner can dismiss it."""

    kind: Literal["grammar_redo", "word_review"]
    item: str
    title: str | None = None


class CompanionAudioView(_View):
    mime_type: str
    base64: str


class CompanionScenarioView(_View):
    id: str
    title: str
    context: str
    roles: list[str] = Field(min_length=2, max_length=2)
    goals: list[str] = Field(min_length=2, max_length=2)


class CompanionChoiceView(_View):
    """One thing the agent offers when the learner opened it without a topic (the client words the label)."""

    id: Literal["video", "words", "roleplay", "free"]
    count: int | None = Field(default=None, ge=1)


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
    follow_ups: list[StudyPlanItemView] = Field(
        default_factory=list, description="Next steps added to today's plan when the conversation ends.")
    looked_up: list[CompanionWordView] = Field(
        default_factory=list, description="Dictionary entries for a word the learner used.")
    practice_suggestion: CompanionPracticeSuggestionView | None = Field(
        default=None, description="A practice tool on one line of the study region (M1 S3); opens only on request.")
    analysis: dict | None = None
    weak_words: list[str] = Field(default_factory=list, max_length=6)
    auto_hint_level: int | None = Field(
        default=None, ge=1, le=3, description="The learner hesitated: open the hints at this step without a tap.")
    study_request: CompanionStudyRequestView | None = Field(
        default=None, description="Practice this turn added to the learner's notebook.")
    choices: list[CompanionChoiceView] = Field(
        default_factory=list, description="Opening choices when no topic was chosen; the agent picks no topic.")


class CompanionFinishView(_View):
    follow_ups: list[StudyPlanItemView] = Field(default_factory=list)
    analysis: dict | None = None
    weak_words: list[str] = Field(default_factory=list, max_length=6)

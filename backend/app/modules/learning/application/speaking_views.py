"""Learner-facing speaking-practice projections. No grading authority, no internals."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learning.domain.speaking import FeedbackBand, PronunciationErrorType


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeakingPhonemeView(_View):
    phoneme: str
    accuracy: float = Field(ge=0, le=100)


class SpeakingWordView(_View):
    word: str
    accuracy: float = Field(ge=0, le=100)
    error_type: PronunciationErrorType
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    phonemes: list[SpeakingPhonemeView] = Field(default_factory=list)


class SpeakingScoresView(_View):
    pronunciation: float = Field(ge=0, le=100)
    accuracy: float = Field(ge=0, le=100)
    fluency: float = Field(ge=0, le=100)
    completeness: float = Field(ge=0, le=100)
    prosody: float | None = Field(default=None, ge=0, le=100)


class ShadowingAssessmentView(_View):
    library_item_id: UUID
    segment_id: UUID
    language_code: str
    reference_text: str
    recognized_text: str
    band: FeedbackBand
    scores: SpeakingScoresView
    words: list[SpeakingWordView]
    attempt_duration_ms: int = Field(ge=0)
    reference_duration_ms: int = Field(ge=0)
    spoken_duration_ms: int | None = Field(default=None, ge=0)


class JamTopicView(_View):
    id: str
    category: str
    title: str


class JamTopicListView(_View):
    topics: list[JamTopicView]


class JamTopicPromptView(_View):
    id: str
    title: str
    prompt: str
    idea_starters: list[str] = Field(default_factory=list)


class JamHintView(_View):
    id: str
    text: str
    kind: str
    meaning: str | None = None
    tip: str | None = None
    example: str | None = None
    source: Literal["practiced", "from_video"]


class JamPhraseView(_View):
    text: str
    meaning: str


class JamSessionView(_View):
    ticket: str
    expires_at: datetime
    language_code: str
    support_language_code: str
    topic: JamTopicPromptView
    hints: list[JamHintView]
    extra_phrases: list[JamPhraseView] = Field(default_factory=list)
    duration_seconds: int
    chunk_seconds: int
    hint_source: Literal["coach", "basic"]


class JamLiveView(_View):
    sequence: int = Field(ge=0)
    text: str
    used_hint_ids: list[str]
    suggested_hint_ids: list[str]


class JamCorrectionView(_View):
    quote: str
    better: str
    explanation: str
    kind: Literal["grammar", "vocabulary", "naturalness"]


class JamMissedOpportunityView(_View):
    hint_id: str
    text: str
    example: str


class JamMetricsView(_View):
    duration_ms: int = Field(ge=0)
    speech_ms: int = Field(ge=0)
    word_count: int = Field(ge=0)
    words_per_minute: int | None = Field(default=None, ge=0)
    filler_count: int = Field(ge=0)
    long_pause_count: int = Field(ge=0)
    longest_pause_ms: int = Field(ge=0)


class JamPronunciationView(_View):
    band: FeedbackBand
    scores: SpeakingScoresView
    weak_words: list[str] = Field(default_factory=list)


class JamReportView(_View):
    topic: JamTopicPromptView
    transcript: str
    metrics: JamMetricsView
    used_hint_ids: list[str]
    hint_count: int = Field(ge=0)
    feedback_status: Literal["ready", "unavailable"]
    summary: str | None = None
    strengths: list[str] = Field(default_factory=list)
    corrections: list[JamCorrectionView] = Field(default_factory=list)
    missed_opportunities: list[JamMissedOpportunityView] = Field(default_factory=list)
    on_topic: bool | None = None
    pronunciation: JamPronunciationView | None = None

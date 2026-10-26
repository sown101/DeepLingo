"""M1 S7: the end-of-session summary of one Library video (practice only).

The learner presses Finish; the server rebuilds what this session practised from its own practice
log (never from client counts), suggests the next part of the video and keeps the summary as one
`session_summarized` event, which also closes the session. The client sends only a UUID, so a
retried request returns the stored summary. Nothing here creates Attempts, Evidence, mastery,
skills or review.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.learning.application.companion_ports import StudyRegionReader
from app.modules.learning.application.practice_log import (
    READY_VIDEO_STATES,
    PracticeEventConflict,
    PracticeEventStore,
    PracticeLogError,
)
from app.modules.learning.domain.practice_log import (
    PracticeEvent,
    PracticeKind,
    PracticeOrigin,
    current_session,
    session_counts,
)

# Reads at most this far back and this many rows; a session longer than that is summarized in part.
SESSION_HORIZON = timedelta(hours=12)
SESSION_EVENT_LIMIT = 500


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionSummaryRequest(_Strict):
    id: UUID  # the client's event UUID: a retried request returns the same summary


class PartView(_Strict):
    start_segment_id: UUID
    end_segment_id: UUID
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    segment_count: int = Field(ge=1)


class SessionSummaryView(_Strict):
    id: UUID
    status: Literal["created", "reused"]
    part: PartView
    started_at: datetime | None = None
    dictation_sentences: int = 0
    dictation_words_right: int = 0
    dictation_words_total: int = 0
    dictation_hints: int = 0
    shadowing_sentences: int = 0
    questions_answered: int = 0
    questions_right: int = 0
    lookups: int = 0
    looked_up: list[str] = Field(default_factory=list)
    companion_turns: int = 0
    completed: bool = False
    next_part: PartView | None = None


class SessionSummaryService:
    def __init__(self, *, library, videos, segments, regions: StudyRegionReader, events: PracticeEventStore,
                 clock=lambda: datetime.now(UTC)):
        self.library = library
        self.videos = videos
        self.segments = segments
        self.regions = regions
        self.events = events
        self.clock = clock

    def summarize(self, user, library_item_id: UUID, request: SessionSummaryRequest) -> SessionSummaryView:
        association = self.library.get_for_user(library_item_id=library_item_id, user_id=user.id)
        video = self.videos.get_by_id(association.video_id) if association is not None else None
        if video is None:
            raise PracticeLogError(404, "library_item_not_found", "Library item not found.")
        if video.processing_status not in READY_VIDEO_STATES:
            raise PracticeLogError(409, "video_not_ready", "This video is not ready yet.")
        region = self.regions.for_learner(user.id, library_item_id)
        if region is None or not region.lines:
            raise PracticeLogError(409, "no_study_part", "Choose a part of the video first.")
        first = self.segments.get_by_id(UUID(region.lines[0].segment_id))
        if first is None:
            raise PracticeLogError(409, "no_study_part", "Choose a part of the video first.")
        part = PartView(start_segment_id=UUID(region.lines[0].segment_id),
                        end_segment_id=UUID(region.lines[-1].segment_id), start_ms=region.lines[0].start_ms,
                        end_ms=region.lines[-1].end_ms, segment_count=len(region.lines))

        now = self.clock()
        session = current_session(self.events.since(
            user_id=user.id, library_item_id=library_item_id, after=now - SESSION_HORIZON, limit=SESSION_EVENT_LIMIT,
        ), now=now)
        counts = session_counts(session)
        started_at = session[0].created_at if session else None
        next_part = self._next_part(first.transcript_id, part)
        payload = {**counts, "started_at": started_at.isoformat() if started_at else None,
                   "part": part.model_dump(mode="json"),
                   "next_part": next_part.model_dump(mode="json") if next_part else None}
        try:
            stored, created = self.events.record(PracticeEvent(
                id=request.id, user_id=user.id, library_item_id=library_item_id,
                kind=PracticeKind.SESSION_SUMMARIZED, origin=PracticeOrigin.OBSERVED,
                transcript_id=first.transcript_id, segment_id=part.start_segment_id, payload=payload,
            ))
        except PracticeEventConflict as exc:
            raise PracticeLogError(409, "practice_event_conflict", "This practice record was already sent.") from exc
        stored_payload = stored.payload
        return SessionSummaryView(
            id=stored.id, status="created" if created else "reused",
            **{key: value for key, value in stored_payload.items()
               if key in SessionSummaryView.model_fields and key not in ("id", "status")},
        )

    def _next_part(self, transcript_id: UUID, part: PartView) -> PartView | None:
        """The same number of sentences right after this part, if the video goes on."""
        rows = sorted((row for row in self.segments.list_for_transcript(transcript_id) if row.text.strip()),
                      key=lambda row: row.sequence_number)
        end = next((index for index, row in enumerate(rows) if row.id == part.end_segment_id), None)
        following = rows[end + 1:end + 1 + part.segment_count] if end is not None else []
        if not following:
            return None
        return PartView(start_segment_id=following[0].id, end_segment_id=following[-1].id,
                        start_ms=following[0].start_ms, end_ms=following[-1].end_ms, segment_count=len(following))

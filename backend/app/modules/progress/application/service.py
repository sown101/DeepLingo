"""Progress of one learner: reads their own log rows and review states and sums them."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.modules.progress.domain.models import WINDOW_DAYS, CardRow, LogRow, ProgressView, PronunciationRow, as_utc, build_progress

MAX_UTC_OFFSET_MINUTES = 14 * 60


class ProgressError(ValueError):
    pass


class ProgressStore(Protocol):
    def log_rows(self, *, user_id: UUID, language_code: str | None, since: datetime) -> list[LogRow]:
        """The learner's own log rows since `since`, newest first, capped."""
        ...

    def card_rows(self, *, user_id: UUID, language_code: str | None) -> list[CardRow]: ...

    def pronunciation_rows(self, *, user_id: UUID, language_code: str | None, since: datetime) -> list[PronunciationRow]:
        """The learner's own scored practices since `since`, oldest first, capped."""
        ...

    def languages(self, *, user_id: UUID) -> list[str]:
        """The languages the learner studies."""
        ...


class ProgressService:
    def __init__(self, *, store: ProgressStore, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.store, self.clock = store, clock

    def progress(self, user_id: UUID, *, language: str | None, utc_offset_minutes: int = 0) -> ProgressView:
        if abs(utc_offset_minutes) > MAX_UTC_OFFSET_MINUTES:
            raise ProgressError("utc_offset_out_of_range")
        now = as_utc(self.clock())
        # One extra day covers every local offset at the window's oldest edge.
        since = now - timedelta(days=WINDOW_DAYS + 1)
        languages = self.store.languages(user_id=user_id)
        rows = self.store.log_rows(user_id=user_id, language_code=language, since=since)
        cards = self.store.card_rows(user_id=user_id, language_code=language)
        scores = self.store.pronunciation_rows(user_id=user_id, language_code=language, since=since)
        # A language the learner has data in but no preference row for still appears in the filter.
        extra = sorted({row.language_code for row in rows} | {card.language_code for card in cards})
        return build_progress(rows, cards, languages + [code for code in extra if code not in languages],
                              language=language, now=now, utc_offset_minutes=utc_offset_minutes, pronunciation=scores)

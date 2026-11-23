"""Progress of one learner: asks the store for their totals (summed in the database) and shapes the view."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.modules.progress.domain.models import (
    WINDOW_DAYS,
    EvaluationRow,
    ProgressTotals,
    ProgressView,
    as_utc,
    build_progress,
    evaluation_days,
)

logger = logging.getLogger(__name__)
MAX_UTC_OFFSET_MINUTES = 14 * 60


class ProgressError(ValueError):
    pass


class ProgressStore(Protocol):
    def totals(self, *, user_id: UUID, language_code: str | None, now: datetime,
               utc_offset_minutes: int) -> ProgressTotals:
        """The learner's own log, cards and scores, summed for the window that ends today at that offset."""
        ...

    def languages(self, *, user_id: UUID) -> list[str]:
        """The languages the learner studies."""
        ...


class EvaluationStore(Protocol):
    def rows(self, *, user_id: UUID, language_code: str | None, since: datetime) -> list[EvaluationRow]:
        """The learner's own completed speaking evaluations since then (FR-3.10)."""
        ...


class ProgressService:
    def __init__(self, *, store: ProgressStore, evaluations: EvaluationStore | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.store, self.evaluations, self.clock = store, evaluations, clock

    def progress(self, user_id: UUID, *, language: str | None, utc_offset_minutes: int = 0) -> ProgressView:
        if abs(utc_offset_minutes) > MAX_UTC_OFFSET_MINUTES:
            raise ProgressError("utc_offset_out_of_range")
        now = as_utc(self.clock())
        languages = self.store.languages(user_id=user_id)
        totals = self.store.totals(user_id=user_id, language_code=language, now=now,
                                   utc_offset_minutes=utc_offset_minutes)
        # A language the learner has data in but no preference row for still appears in the filter.
        view = build_progress(totals, languages + [code for code in totals.data_languages if code not in languages],
                              language=language, now=now, utc_offset_minutes=utc_offset_minutes)
        return view.model_copy(update={"evaluations": evaluation_days(
            self._evaluations(user_id, language, now), now=now, utc_offset_minutes=utc_offset_minutes)})

    def _evaluations(self, user_id: UUID, language: str | None, now: datetime) -> list[EvaluationRow]:
        """A failed read leaves the trend empty; the rest of the page still shows."""
        if self.evaluations is None:
            return []
        try:
            return self.evaluations.rows(user_id=user_id, language_code=language,
                                         since=now - timedelta(days=WINDOW_DAYS + 1))
        except Exception as exc:
            logger.warning("speaking evaluations unavailable error=%s", type(exc).__name__)
            return []

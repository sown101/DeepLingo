"""Learner practice calendar: submitted Attempts per local day and the current streak.

A read-only projection of the learner's own Attempts. It counts learner input
only; it is not Evidence, mastery, review scheduling or completion.
"""
from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict

from app.modules.assessment.application.ports import AttemptActivityReader
from app.modules.identity.contracts import CurrentUser

logger = logging.getLogger(__name__)
MAX_CALENDAR_DAYS = 371
MAX_UTC_OFFSET_MINUTES = 14 * 60


class ActivityCalendarError(ValueError):
    pass


class ActivityDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    attempts: int


class ActivityCalendarView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: list[ActivityDay]
    active_days: int
    current_streak_days: int
    utc_offset_minutes: int


def build_activity_calendar(
    submitted_at: Iterable[datetime],
    *,
    now: datetime,
    days: int,
    utc_offset_minutes: int,
) -> ActivityCalendarView:
    """Buckets timestamps into the learner's local days (oldest first).

    The streak counts consecutive active days ending today, or yesterday when
    today has no practice yet, and never reaches beyond the requested window.
    """
    offset = timedelta(minutes=utc_offset_minutes)
    today = (_as_utc(now) + offset).date()
    start = today - timedelta(days=days - 1)
    counts: Counter[date] = Counter()
    for timestamp in submitted_at:
        local_day = (_as_utc(timestamp) + offset).date()
        if start <= local_day <= today:
            counts[local_day] += 1

    series = [
        ActivityDay(date=start + timedelta(days=index), attempts=counts.get(start + timedelta(days=index), 0))
        for index in range(days)
    ]
    streak = 0
    cursor = today if counts.get(today) else today - timedelta(days=1)
    while cursor >= start and counts.get(cursor):
        streak += 1
        cursor -= timedelta(days=1)
    return ActivityCalendarView(
        days=series,
        active_days=sum(1 for day in series if day.attempts > 0),
        current_streak_days=streak,
        utc_offset_minutes=utc_offset_minutes,
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class ActivityCalendarService:
    def __init__(
        self,
        *,
        attempts: AttemptActivityReader,
        speaking: AttemptActivityReader | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.attempts = attempts
        # Recorded speaking sessions count as practice days too (they are not Attempts).
        self.speaking = speaking
        self.clock = clock

    def calendar(self, current_user: CurrentUser, *, days: int, utc_offset_minutes: int) -> ActivityCalendarView:
        if not 1 <= days <= MAX_CALENDAR_DAYS:
            raise ActivityCalendarError("days_out_of_range")
        if abs(utc_offset_minutes) > MAX_UTC_OFFSET_MINUTES:
            raise ActivityCalendarError("utc_offset_out_of_range")
        now = self.clock()
        # One extra day covers every local offset at the window's oldest edge.
        since = _as_utc(now) - timedelta(days=days + 1)
        timestamps = list(self.attempts.list_submitted_at_since(user_id=current_user.id, since=since))
        if self.speaking is not None:
            try:
                timestamps += self.speaking.list_submitted_at_since(user_id=current_user.id, since=since)
            except Exception as exc:
                # Speaking days are an addition: without them the answers still count.
                logger.warning("speaking activity unavailable error=%s", type(exc).__name__)
        return build_activity_calendar(timestamps, now=now, days=days, utc_offset_minutes=utc_offset_minutes)

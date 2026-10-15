"""Review forecast: how many of the learner's ReviewStates come due per local day.

Read-only projection of scheduled due dates. It counts scheduled states, not the
eligibility-filtered review queue, and never changes scheduling.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict

from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.ports import ReviewScheduleReader
from app.modules.review.domain.models import ReviewMode

MAX_FORECAST_DAYS = 30
MAX_UTC_OFFSET_MINUTES = 14 * 60


class ReviewForecastError(ValueError):
    pass


class ForecastDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    due: int


class ModeCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_mode: ReviewMode
    due: int


class ReviewForecastView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    due_now: int
    days: list[ForecastDay]
    due_now_by_mode: list[ModeCount]
    utc_offset_minutes: int


def build_review_forecast(
    schedule: Iterable[tuple[datetime, ReviewMode]],
    *,
    now: datetime,
    days: int,
    utc_offset_minutes: int,
) -> ReviewForecastView:
    """Day 0 is today and also holds everything already overdue."""
    offset = timedelta(minutes=utc_offset_minutes)
    now_utc = _as_utc(now)
    today = (now_utc + offset).date()
    last = today + timedelta(days=days - 1)
    per_day: Counter[date] = Counter()
    per_mode: Counter[ReviewMode] = Counter()
    due_now = 0
    for due_at, mode in schedule:
        due_utc = _as_utc(due_at)
        local_day = max((due_utc + offset).date(), today)
        if local_day <= last:
            per_day[local_day] += 1
        if due_utc <= now_utc:
            due_now += 1
            per_mode[mode] += 1
    return ReviewForecastView(
        due_now=due_now,
        days=[
            ForecastDay(date=today + timedelta(days=index), due=per_day.get(today + timedelta(days=index), 0))
            for index in range(days)
        ],
        due_now_by_mode=[ModeCount(review_mode=mode, due=per_mode[mode]) for mode in ReviewMode if per_mode[mode]],
        utc_offset_minutes=utc_offset_minutes,
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class ReviewForecastService:
    def __init__(
        self,
        *,
        review_states: ReviewScheduleReader,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.review_states = review_states
        self.clock = clock

    def forecast(self, current_user: CurrentUser, *, days: int, utc_offset_minutes: int) -> ReviewForecastView:
        if not 1 <= days <= MAX_FORECAST_DAYS:
            raise ReviewForecastError("days_out_of_range")
        if abs(utc_offset_minutes) > MAX_UTC_OFFSET_MINUTES:
            raise ReviewForecastError("utc_offset_out_of_range")
        now = _as_utc(self.clock())
        local_today = (now + timedelta(minutes=utc_offset_minutes)).date()
        window_end_local = datetime.combine(local_today + timedelta(days=days), datetime.min.time(), timezone.utc)
        until = window_end_local - timedelta(minutes=utc_offset_minutes)
        schedule = self.review_states.list_due_schedule_for_user(user_id=current_user.id, until=until)
        return build_review_forecast(schedule, now=now, days=days, utc_offset_minutes=utc_offset_minutes)

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.forecast import (
    ReviewForecastError,
    ReviewForecastService,
    build_review_forecast,
)
from app.modules.review.domain.models import ReviewMode

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
NOW = datetime(2026, 10, 14, 10, 0, tzinfo=timezone.utc)
MEANING = ReviewMode.CONCEPT_TO_MEANING
AUDIO = ReviewMode.AUDIO_TO_TEXT


def test_overdue_and_due_today_land_on_day_zero():
    schedule = [(NOW - timedelta(days=3), MEANING), (NOW - timedelta(hours=1), AUDIO), (NOW + timedelta(hours=5), MEANING)]
    view = build_review_forecast(schedule, now=NOW, days=7, utc_offset_minutes=0)

    assert view.days[0].date == date(2026, 10, 14)
    assert view.days[0].due == 3
    assert view.due_now == 2


def test_future_days_are_counted_per_local_day():
    schedule = [(NOW + timedelta(days=1), MEANING), (NOW + timedelta(days=1, hours=2), MEANING), (NOW + timedelta(days=6), AUDIO)]
    view = build_review_forecast(schedule, now=NOW, days=7, utc_offset_minutes=0)

    assert [day.due for day in view.days] == [0, 2, 0, 0, 0, 0, 1]
    assert view.due_now == 0


def test_due_now_is_split_by_review_mode_in_enum_order():
    schedule = [(NOW - timedelta(hours=1), AUDIO), (NOW - timedelta(hours=2), MEANING), (NOW - timedelta(hours=3), MEANING)]
    view = build_review_forecast(schedule, now=NOW, days=1, utc_offset_minutes=0)

    assert [(item.review_mode, item.due) for item in view.due_now_by_mode] == [(MEANING, 2), (AUDIO, 1)]


def test_offset_moves_due_dates_into_the_learners_local_day():
    due = datetime(2026, 10, 14, 20, 0, tzinfo=timezone.utc)  # 03:00 on the 15th at UTC+7
    view = build_review_forecast([(due, MEANING)], now=NOW, days=3, utc_offset_minutes=420)
    assert [day.due for day in view.days] == [0, 1, 0]


class _States:
    def __init__(self):
        self.calls = []

    def list_due_schedule_for_user(self, *, user_id, until):
        self.calls.append((user_id, until))
        return [(NOW - timedelta(hours=1), MEANING)]


def test_service_reads_only_the_current_learner_up_to_the_window_end():
    states = _States()
    view = ReviewForecastService(review_states=states, clock=lambda: NOW).forecast(
        CurrentUser(id=USER_A), days=7, utc_offset_minutes=0
    )

    user_id, until = states.calls[0]
    assert user_id == USER_A
    assert until == datetime(2026, 10, 21, tzinfo=timezone.utc)
    assert view.due_now == 1


@pytest.mark.parametrize("days,offset", [(0, 0), (31, 0), (7, -900)])
def test_service_rejects_out_of_range_requests(days, offset):
    with pytest.raises(ReviewForecastError):
        ReviewForecastService(review_states=_States(), clock=lambda: NOW).forecast(
            CurrentUser(id=USER_A), days=days, utc_offset_minutes=offset
        )

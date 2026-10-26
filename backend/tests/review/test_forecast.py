from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.review import get_review_forecast_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.forecast import (
    ReviewForecastError,
    ReviewForecastService,
    build_review_forecast,
)
from app.modules.review.domain.models import ReviewMode

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
NOW = datetime(2026, 10, 14, 10, 0, tzinfo=timezone.utc)
PREFIX = "/api/v1/v3"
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


class _Verifier:
    def verify(self, token: str) -> CurrentUser:
        return CurrentUser(id=USER_A)


def test_route_requires_authentication():
    assert TestClient(app).get(f"{PREFIX}/learner/me/review-forecast").status_code == 401


def test_route_returns_forecast_without_fsrs_internals():
    states = _States()
    app.dependency_overrides[get_jwt_verifier] = lambda: _Verifier()
    app.dependency_overrides[get_review_forecast_service] = lambda: ReviewForecastService(
        review_states=states, clock=lambda: NOW
    )
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer a.b.c"}
        response = client.get(f"{PREFIX}/learner/me/review-forecast?days=7", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"due_now", "days", "due_now_by_mode", "utc_offset_minutes"}
        assert "stability" not in response.text and "fsrs_state" not in response.text
        assert states.calls[0][0] == USER_A
        assert client.get(f"{PREFIX}/learner/me/review-forecast?days=60", headers=headers).status_code == 422
    finally:
        app.dependency_overrides.clear()

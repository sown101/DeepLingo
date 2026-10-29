from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.assessment import get_activity_calendar_service
from app.bootstrap.wiring.identity import get_jwt_verifier
from app.main import app
from app.modules.assessment.application.activity_calendar import (
    ActivityCalendarError,
    ActivityCalendarService,
    build_activity_calendar,
)
from app.modules.identity.contracts import CurrentUser

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
NOW = datetime(2026, 10, 14, 10, 0, tzinfo=timezone.utc)
PREFIX = "/api/v1/v3"


def _at(days_ago: int, hour: int = 9) -> datetime:
    return (NOW - timedelta(days=days_ago)).replace(hour=hour)


def test_buckets_attempts_per_day_oldest_first():
    view = build_activity_calendar([_at(0), _at(0), _at(2)], now=NOW, days=7, utc_offset_minutes=0)

    assert [day.date for day in view.days][0] == date(2026, 10, 8)
    assert view.days[-1].date == date(2026, 10, 14)
    assert view.days[-1].attempts == 2
    assert view.days[-3].attempts == 1
    assert view.active_days == 2


def test_streak_counts_consecutive_days_through_today():
    view = build_activity_calendar([_at(0), _at(1), _at(2), _at(4)], now=NOW, days=10, utc_offset_minutes=0)
    assert view.current_streak_days == 3


def test_streak_survives_until_today_is_practised():
    # Nothing yet today: yesterday's run still counts.
    view = build_activity_calendar([_at(1), _at(2)], now=NOW, days=10, utc_offset_minutes=0)
    assert view.current_streak_days == 2


def test_streak_is_zero_after_a_missed_day():
    view = build_activity_calendar([_at(2), _at(3)], now=NOW, days=10, utc_offset_minutes=0)
    assert view.current_streak_days == 0


def test_offset_moves_late_utc_attempts_to_the_next_local_day():
    late = datetime(2026, 10, 13, 20, 0, tzinfo=timezone.utc)  # 03:00 on the 14th at UTC+7
    view = build_activity_calendar([late], now=NOW, days=3, utc_offset_minutes=420)
    assert view.days[-1].date == date(2026, 10, 14)
    assert view.days[-1].attempts == 1


def test_attempts_outside_the_window_are_ignored():
    view = build_activity_calendar([_at(30)], now=NOW, days=7, utc_offset_minutes=0)
    assert view.active_days == 0


class _Attempts:
    def __init__(self):
        self.calls = []

    def list_submitted_at_since(self, *, user_id, since):
        self.calls.append((user_id, since))
        return [_at(0)]


def test_service_reads_only_the_current_learner():
    attempts = _Attempts()
    service = ActivityCalendarService(attempts=attempts, clock=lambda: NOW)

    view = service.calendar(CurrentUser(id=USER_A), days=7, utc_offset_minutes=0)

    assert attempts.calls[0][0] == USER_A
    assert attempts.calls[0][1] <= NOW - timedelta(days=7)
    assert view.days[-1].attempts == 1


@pytest.mark.parametrize("days,offset", [(0, 0), (400, 0), (7, 900)])
def test_service_rejects_out_of_range_requests(days, offset):
    service = ActivityCalendarService(attempts=_Attempts(), clock=lambda: NOW)
    with pytest.raises(ActivityCalendarError):
        service.calendar(CurrentUser(id=USER_A), days=days, utc_offset_minutes=offset)


class _Verifier:
    def verify(self, token: str) -> CurrentUser:
        return CurrentUser(id=USER_A)


def test_route_requires_authentication():
    response = TestClient(app).get(f"{PREFIX}/learner/me/activity-calendar")
    assert response.status_code == 401


def test_route_returns_the_learners_calendar_and_validates_queries():
    attempts = _Attempts()
    app.dependency_overrides[get_jwt_verifier] = lambda: _Verifier()
    app.dependency_overrides[get_activity_calendar_service] = lambda: ActivityCalendarService(
        attempts=attempts, clock=lambda: NOW
    )
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer a.b.c"}
        ok = client.get(f"{PREFIX}/learner/me/activity-calendar?days=7&utc_offset_minutes=420", headers=headers)
        assert ok.status_code == 200
        body = ok.json()
        assert set(body) == {"days", "active_days", "current_streak_days", "utc_offset_minutes"}
        assert len(body["days"]) == 7
        assert attempts.calls[0][0] == USER_A
        assert client.get(f"{PREFIX}/learner/me/activity-calendar?days=999", headers=headers).status_code == 422
        assert (
            client.get(f"{PREFIX}/learner/me/activity-calendar?utc_offset_minutes=5000", headers=headers).status_code
            == 422
        )
    finally:
        app.dependency_overrides.clear()


class _Spoken:
    def __init__(self, stamps):
        self.stamps, self.calls = stamps, []

    def list_submitted_at_since(self, *, user_id, since):
        self.calls.append(user_id)
        return self.stamps


def test_a_recorded_speaking_session_keeps_the_streak_alive_without_any_answer():
    spoken = _Spoken([_at(0), _at(1)])
    service = ActivityCalendarService(attempts=_NoAttempts(), speaking=spoken, clock=lambda: NOW)
    view = service.calendar(CurrentUser(id=USER_A), days=7, utc_offset_minutes=0)
    assert view.current_streak_days == 2 and view.days[-1].attempts == 1
    assert spoken.calls == [USER_A]


def test_answers_and_speaking_on_the_same_day_are_both_counted():
    service = ActivityCalendarService(attempts=_Attempts(), speaking=_Spoken([_at(0)]), clock=lambda: NOW)
    assert service.calendar(CurrentUser(id=USER_A), days=7, utc_offset_minutes=0).days[-1].attempts == 2


def test_without_a_speaking_reader_only_answers_count():
    service = ActivityCalendarService(attempts=_Attempts(), clock=lambda: NOW)
    assert service.calendar(CurrentUser(id=USER_A), days=7, utc_offset_minutes=0).days[-1].attempts == 1


class _NoAttempts:
    def list_submitted_at_since(self, *, user_id, since):
        return []

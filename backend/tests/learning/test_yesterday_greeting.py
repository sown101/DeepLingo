"""FR-3.10: the "end of day" greeting. Home shows a plain line about yesterday's speaking: how many sessions,
how long, and which words to use again. It is built from counts and word names only (never what the learner
said), by the server from its own session facts."""
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.modules.learning.application.study_plan import YesterdaySpeaking, summarize_yesterday
from app.modules.learning.infrastructure.speaking_activity import SpeakingActivityRepository
from tests.learning.test_companion import OWNER
from tests.learning.test_study_plan import TODAY, USER, make_service

NOW = datetime(2026, 10, 29, 3, 0, tzinfo=UTC)


def row(when, seconds=120, turns=3, words=()):
    return {"occurred_at": when.isoformat(), "seconds": seconds, "turns": turns, "reuse_words": list(words)}


def test_only_yesterdays_sessions_count_in_the_learners_own_day():
    # UTC+7: local yesterday (the 16th) runs from 2026-10-15T17:00Z to 2026-10-16T17:00Z.
    rows = [row(datetime(2026, 10, 15, 18, tzinfo=UTC), 300, 5, ["fly"]),
            row(datetime(2026, 10, 16, 16, tzinfo=UTC), 90, 2, ["airport", "fly"]),
            row(datetime(2026, 10, 16, 18, tzinfo=UTC), 600, 9, ["x"]),   # already the 17th locally
            row(datetime(2026, 10, 15, 16, tzinfo=UTC), 600, 9, ["y"])]   # still the 15th locally
    found = summarize_yesterday(rows, today=date(2026, 10, 17), utc_offset_minutes=420)
    assert found == YesterdaySpeaking(sessions=2, minutes=7, turns=7, reuse_words=["fly", "airport"])


def test_no_session_yesterday_means_no_greeting():
    assert summarize_yesterday([], today=date(2026, 10, 17), utc_offset_minutes=0) is None
    assert summarize_yesterday([row(datetime(2026, 10, 17, 9, tzinfo=UTC))], today=date(2026, 10, 17),
                               utc_offset_minutes=0) is None


def test_words_are_short_unique_and_at_most_six_and_nothing_else_is_kept():
    many = [f"w{n}" for n in range(9)]
    found = summarize_yesterday([row(datetime(2026, 10, 16, 9, tzinfo=UTC), words=[*many, "w0", "x" * 90, 5, ""])],
                                today=date(2026, 10, 17), utc_offset_minutes=0)
    assert found.reuse_words == many[:6]
    assert set(found.model_dump()) == {"sessions", "minutes", "turns", "reuse_words"}


def test_the_plan_carries_yesterdays_line_and_a_stored_plan_still_is_not_recomposed():
    service = make_service()
    service.speaking = Mock()
    service.speaking.rows_between.return_value = [row(datetime(2026, 10, 16, 9, tzinfo=UTC), 125, 4, ["fly"])]
    plan = service.today(USER, TODAY, utc_offset_minutes=0)
    assert plan.yesterday.sessions == 1 and plan.yesterday.minutes == 3 and plan.yesterday.reuse_words == ["fly"]
    window = service.speaking.rows_between.call_args
    assert window.args[0] == USER.id and window.args[2] - window.args[1] == timedelta(days=1)
    service.reviews.ready_count.reset_mock()
    assert service.today(USER, TODAY).plan_id == plan.plan_id
    service.reviews.ready_count.assert_not_called()


def test_without_a_reader_or_when_it_fails_the_plan_simply_has_no_greeting():
    assert make_service().today(USER, TODAY).yesterday is None
    service = make_service()
    service.speaking = Mock()
    service.speaking.rows_between.side_effect = RuntimeError("table missing")
    assert service.today(USER, TODAY).yesterday is None


def test_the_repository_reads_only_the_learners_rows_in_the_window():
    client = Mock()
    query = client.schema.return_value.table.return_value.select.return_value
    query.eq.return_value.gte.return_value.lt.return_value.limit.return_value.execute.return_value.data = [
        {"occurred_at": "2026-10-16T09:00:00Z", "seconds": 60, "turns": 2, "reuse_words": ["fly"]}]
    start = datetime(2026, 10, 16, tzinfo=UTC)
    found = SpeakingActivityRepository(client).rows_between(OWNER, start, start + timedelta(days=1))
    assert found[0]["reuse_words"] == ["fly"]
    query.eq.assert_called_once_with("user_id", str(OWNER))


def test_a_conversation_records_how_many_turns_and_which_words_to_reuse_and_nothing_else():
    from tests.learning.test_speaking_activity import run_conversation
    activity = Mock()
    run_conversation(turns=["I like to fly.", "Every summer."], activity=activity)
    kwargs = activity.record.call_args.kwargs
    assert kwargs["turns"] == 2 and kwargs["reuse_words"] == []
    assert "fly" not in str(kwargs)


def test_the_migration_has_the_columns_the_greeting_reads():
    from pathlib import Path
    sql = next(Path(__file__).parents[2].glob("supabase/migrations/*_speaking_activity.sql")).read_text(encoding="utf-8")
    assert "turns integer" in sql and "reuse_words text[]" in sql
    assert "cardinality(reuse_words) <= 6" in sql


def test_the_route_takes_an_optional_offset_within_a_day():
    from fastapi.testclient import TestClient
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.study_plan import get_study_plan_service
    from app.main import app
    from app.modules.identity.contracts import CurrentUser
    service = make_service()
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=OWNER)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_study_plan_service] = lambda: service
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer owner.test.jwt"}
        url = "/api/v1/v3/learner/me/plan"
        ok = client.get(url, params={"day": "2026-10-17", "utc_offset_minutes": 420}, headers=headers)
        assert ok.status_code == 200 and "yesterday" in ok.json()
        assert client.get(url, params={"day": "2026-10-17", "utc_offset_minutes": 900}, headers=headers).status_code == 422
    finally:
        app.dependency_overrides.clear()

"""FR-4.2: every speaking session counts towards the streak: a conversation, Shadowing and JAM.

Only that a session happened is recorded (when, language, which kind, how long): no content."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.modules.assessment.application.activity_calendar import ActivityCalendarService
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.infrastructure.speaking_activity import SpeakingActivityRepository
from tests.learning.speaking_fixtures import pcm_tone
from tests.learning.test_companion import OWNER
from tests.learning.test_realtime_companion import (
    FakeChannel, FakeVoice, TranscriptPiece, TurnComplete, auth, service as relay_service, start,
)
from tests.learning.test_speaking_services_and_api import (  # noqa: F401  (fixtures and builders)
    FakeAssessor, OWNER as SPEAKER, jam_service, shadowing, speech,
)

NOW = datetime(2026, 10, 29, 10, 0, tzinfo=UTC)


# --- The record ---------------------------------------------------------------------------------

def test_the_repository_stores_only_when_where_and_how_long():
    client = Mock()
    SpeakingActivityRepository(client).record(OWNER, language_code="en", source="shadowing", seconds=7, occurred_at=NOW)
    row = client.schema.return_value.table.return_value.insert.call_args.args[0]
    assert row == {"user_id": str(OWNER), "language_code": "en", "source": "shadowing", "seconds": 7,
                   "occurred_at": NOW.isoformat()}


def test_the_repository_lists_the_learners_own_session_times_since_a_date():
    client = Mock()
    query = client.schema.return_value.table.return_value.select.return_value
    query.eq.return_value.gte.return_value.limit.return_value.execute.return_value.data = [
        {"occurred_at": "2026-10-29T08:00:00+00:00"}, {"occurred_at": "2026-10-28T08:00:00Z"}]
    found = SpeakingActivityRepository(client).list_submitted_at_since(user_id=OWNER, since=NOW - timedelta(days=3))
    assert found == [datetime(2026, 10, 29, 8, tzinfo=UTC), datetime(2026, 10, 28, 8, tzinfo=UTC)]
    query.eq.assert_called_once_with("user_id", str(OWNER))


# --- Shadowing and JAM --------------------------------------------------------------------------

def test_a_scored_shadowing_attempt_counts_and_a_failed_one_does_not(shadowing):
    shadowing.service.activity = Mock()
    shadowing.service.assess(CurrentUser(id=SPEAKER), shadowing.item, shadowing.segment_id, speech())
    call = shadowing.service.activity.record.call_args
    assert call.args == (SPEAKER,) and call.kwargs["source"] == "shadowing" and call.kwargs["language_code"] == "en"
    assert call.kwargs["seconds"] == 2
    shadowing.service.activity.reset_mock()
    shadowing.assessor.outcome = RuntimeError("down")
    with pytest.raises(Exception):
        shadowing.service.assess(CurrentUser(id=SPEAKER), shadowing.item, shadowing.segment_id, speech())
    shadowing.service.activity.record.assert_not_called()


def test_a_failing_activity_record_never_breaks_shadowing(shadowing):
    shadowing.service.activity = Mock()
    shadowing.service.activity.record.side_effect = RuntimeError("database down")
    view = shadowing.service.assess(CurrentUser(id=SPEAKER), shadowing.item, shadowing.segment_id, speech())
    assert view.band


def test_a_jam_report_counts_and_a_failing_record_does_not_break_it():
    service = jam_service(texts=["I like autumn"], assessor=FakeAssessor())
    service.activity = Mock()
    session = service.start(CurrentUser(id=SPEAKER), "nature-season")
    service.report(CurrentUser(id=SPEAKER), session.ticket, speech(5000))
    call = service.activity.record.call_args
    assert call.kwargs["source"] == "jam" and call.kwargs["language_code"] == "en" and call.kwargs["seconds"] == 5
    service.activity.record.side_effect = RuntimeError("down")
    again = jam_service(texts=["I like autumn"], assessor=FakeAssessor())
    again.activity = service.activity
    session = again.start(CurrentUser(id=SPEAKER), "nature-season")
    assert again.report(CurrentUser(id=SPEAKER), session.ticket, speech(5000)).transcript == "I like autumn"


# --- The conversation ----------------------------------------------------------------------------

def run_conversation(*, turns, activity, consent=None):
    voice = FakeVoice()
    relay = relay_service(voice=voice)
    relay.activity = activity
    if consent is not None:
        relay.consent = consent
    channel = FakeChannel([auth(), start()])

    async def scenario():
        task = asyncio.create_task(relay.run(channel))
        await asyncio.sleep(0.05)
        for text in turns:
            for event in (TranscriptPiece("learner", text), TurnComplete()):
                await voice.connection.events_queue.put(event)
            await asyncio.sleep(0.04)
        await channel.inbound.put(("text", '{"type": "end"}'))
        await asyncio.wait_for(task, 3)

    asyncio.run(scenario())
    return channel


def test_a_conversation_where_the_learner_spoke_is_recorded_once():
    activity = Mock()
    run_conversation(turns=["I like to fly.", "Every summer."], activity=activity)
    activity.record.assert_called_once()
    call = activity.record.call_args
    assert call.args == (OWNER,) and call.kwargs["source"] == "conversation" and call.kwargs["language_code"] == "en"
    assert "fly" not in str(call)


def test_a_conversation_where_the_learner_said_nothing_is_not_recorded():
    activity = Mock()
    run_conversation(turns=[], activity=activity)
    activity.record.assert_not_called()


def test_a_revoked_consent_or_a_failing_record_changes_nothing_for_the_learner():
    class Revoked:
        calls = 0

        def has_consent(self, user_id):
            Revoked.calls += 1
            return Revoked.calls == 1  # granted at the start, revoked by the end
    activity = Mock()
    run_conversation(turns=["I like to fly."], activity=activity, consent=Revoked())
    activity.record.assert_not_called()
    broken = Mock()
    broken.record.side_effect = RuntimeError("down")
    channel = run_conversation(turns=["I like to fly."], activity=broken)
    assert channel.json[-1]["type"] == "ended"


# --- The streak ----------------------------------------------------------------------------------

class _Answers:
    def list_submitted_at_since(self, *, user_id, since):
        return [NOW - timedelta(days=2)]


class _Broken:
    def list_submitted_at_since(self, *, user_id, since):
        raise RuntimeError("table missing")


def test_a_speaking_reader_that_fails_leaves_the_answers_counted():
    service = ActivityCalendarService(attempts=_Answers(), speaking=_Broken(), clock=lambda: NOW)
    view = service.calendar(CurrentUser(id=OWNER), days=7, utc_offset_minutes=0)
    assert view.active_days == 1

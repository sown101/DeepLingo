"""M1 S7: session boundaries in the practice log and the end-of-session summary."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.speaking import get_practice_log_limiter, get_session_summary_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.practice_log import (
    PracticeEventConflict,
    PracticeLogError,
    PracticeLogService,
)
from app.modules.learning.application.session_summary import SessionSummaryRequest, SessionSummaryService
from app.modules.learning.domain.companion import RegionLine, StudyRegionContext
from app.modules.learning.domain.practice_log import (
    COMPANION_VISIBLE_KINDS,
    PracticeEvent,
    PracticeKind,
    PracticeOrigin,
    current_session,
    practice_line,
    session_counts,
)
from app.modules.learning.infrastructure.practice_events import PracticeEventRepository
from app.platform.rate_limit import SlidingWindowLimiter
from tests.learning.test_practice_log import _row, _Table

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase/migrations/20261019210000_pilot_events_m1s7.sql"
OWNER, ITEM, VIDEO, TRACK = uuid4(), uuid4(), uuid4(), uuid4()
USER = SimpleNamespace(id=OWNER)
NOW = datetime(2026, 10, 19, 12, 0, tzinfo=UTC)
SEGMENTS = [SimpleNamespace(id=uuid4(), transcript_id=TRACK, sequence_number=i, start_ms=i * 4000,
                            end_ms=(i + 1) * 4000, text=f"sentence {i}" if i != 6 else "  ")
            for i in range(1, 11)]
# The learner's part: sentences 2-4.
REGION = StudyRegionContext(lines=tuple(
    RegionLine(f"s{n}", str(SEGMENTS[i].id), SEGMENTS[i].start_ms, SEGMENTS[i].end_ms, SEGMENTS[i].text)
    for n, i in enumerate((1, 2, 3), start=1)))


def event(kind, minutes_ago, *, payload=None, origin=PracticeOrigin.OBSERVED, segment=None):
    return PracticeEvent(id=uuid4(), user_id=OWNER, library_item_id=ITEM, kind=kind, origin=origin,
                         transcript_id=TRACK, segment_id=segment or SEGMENTS[1].id, payload=payload or {},
                         created_at=NOW - timedelta(minutes=minutes_ago))


class Events:
    def __init__(self, rows=()):
        self.rows = {row.id: row for row in rows}

    def record(self, row):
        existing = self.rows.get(row.id)
        if existing is not None:
            if (existing.kind, existing.user_id) != (row.kind, row.user_id):
                raise PracticeEventConflict("reused")
            return existing, False
        stored = PracticeEvent(**{**row.__dict__, "created_at": row.created_at or NOW})
        self.rows[row.id] = stored
        return stored, True

    def since(self, *, user_id, library_item_id, after, limit):
        rows = [row for row in self.rows.values() if row.user_id == user_id and row.library_item_id == library_item_id
                and row.created_at > after]
        return sorted(rows, key=lambda row: row.created_at, reverse=True)[:limit]


# --- Session window and counts ------------------------------------------------------------

def test_a_session_is_the_practice_since_the_last_pause_or_summary():
    rows = [event(PracticeKind.WORD_LOOKUP, 200), event(PracticeKind.REGION_OPENED, 90),
            event(PracticeKind.SESSION_SUMMARIZED, 80), event(PracticeKind.REGION_OPENED, 50),
            event(PracticeKind.DICTATION_CHECKED, 25), event(PracticeKind.COMPANION_TURN, 5)]
    session = current_session(rows, now=NOW)
    assert [row.kind for row in session] == [PracticeKind.REGION_OPENED, PracticeKind.DICTATION_CHECKED,
                                             PracticeKind.COMPANION_TURN]
    assert current_session([event(PracticeKind.DICTATION_CHECKED, 31)], now=NOW) == []


def test_counts_come_from_observed_events_and_completion_needs_a_tool_or_three_turns():
    rows = [
        event(PracticeKind.DICTATION_CHECKED, 9, payload={"total": 6, "correct": 4,
                                                           "client_reported": {"hint_shown": True}}),
        event(PracticeKind.DICTATION_CHECKED, 8, payload={"total": 6, "correct": 6}),
        event(PracticeKind.SHADOWING_ATTEMPTED, 7, segment=SEGMENTS[2].id),
        event(PracticeKind.REGION_QUESTION_ANSWERED, 6, payload={"correct": True}),
        event(PracticeKind.REGION_QUESTION_ANSWERED, 5, payload={"correct": False}),
        event(PracticeKind.WORD_LOOKUP, 4, payload={"text": "ended up"}),
        event(PracticeKind.WORD_LOOKUP, 3, payload={"text": "ended up"}),
        event(PracticeKind.DICTATION_CHECKED, 2, payload={"total": 99, "correct": 99}, origin=PracticeOrigin.INFERRED),
    ]
    counts = session_counts(rows)
    assert counts["dictation_sentences"] == 1 and counts["dictation_checks"] == 2
    assert (counts["dictation_words_right"], counts["dictation_words_total"], counts["dictation_hints"]) == (10, 12, 1)
    assert counts["shadowing_sentences"] == 1
    assert (counts["questions_answered"], counts["questions_right"]) == (2, 1)
    assert counts["lookups"] == 2 and counts["looked_up"] == ["ended up"]
    assert counts["completed"] is True
    chat = [event(PracticeKind.COMPANION_TURN, minute) for minute in (3, 2)]
    assert session_counts(chat)["completed"] is False
    assert session_counts([*chat, event(PracticeKind.COMPANION_TURN, 1)])["completed"] is True
    assert session_counts([event(PracticeKind.WORD_LOOKUP, 1, payload={"text": "x"})])["completed"] is False


def test_the_companion_never_reads_boundaries_or_its_own_turns_as_practice():
    assert PracticeKind.COMPANION_TURN not in COMPANION_VISIBLE_KINDS
    assert PracticeKind.REGION_OPENED not in COMPANION_VISIBLE_KINDS
    for kind in (PracticeKind.COMPANION_TURN, PracticeKind.REGION_OPENED, PracticeKind.SESSION_SUMMARIZED):
        assert practice_line(event(kind, 1), "s1") is None


# --- Summary service ----------------------------------------------------------------------

def summary_service(events=None, *, region=REGION, video_status="learning_objects_ready"):
    library, videos, segments, regions = Mock(), Mock(), Mock(), Mock()
    library.get_for_user.side_effect = lambda library_item_id, user_id: (
        SimpleNamespace(video_id=VIDEO) if (library_item_id, user_id) == (ITEM, OWNER) else None)
    videos.get_by_id.return_value = SimpleNamespace(id=VIDEO, processing_status=video_status)
    by_id = {row.id: row for row in SEGMENTS}
    segments.get_by_id.side_effect = by_id.get
    segments.list_for_transcript.return_value = list(reversed(SEGMENTS))
    regions.for_learner.return_value = region
    events = events or Events()
    return SessionSummaryService(library=library, videos=videos, segments=segments, regions=regions,
                                 events=events, clock=lambda: NOW), events


def test_the_summary_counts_this_session_records_it_and_suggests_the_next_part():
    store = Events([event(PracticeKind.REGION_OPENED, 20), event(PracticeKind.SHADOWING_ATTEMPTED, 10),
                    event(PracticeKind.COMPANION_TURN, 5), event(PracticeKind.WORD_LOOKUP, 300)])
    service, events = summary_service(store)
    request = SessionSummaryRequest(id=uuid4())
    view = service.summarize(USER, ITEM, request)
    assert view.status == "created" and view.completed and view.shadowing_sentences == 1
    assert view.companion_turns == 1 and view.lookups == 0  # the old lookup belongs to another session
    assert view.part.start_segment_id == SEGMENTS[1].id and view.part.segment_count == 3
    # The next three sentences with text: 5, 7, 8 (sentence 6 is blank).
    assert view.next_part.start_segment_id == SEGMENTS[4].id and view.next_part.end_segment_id == SEGMENTS[7].id
    assert view.next_part.segment_count == 3
    stored = events.rows[request.id]
    assert stored.kind == PracticeKind.SESSION_SUMMARIZED and stored.origin == PracticeOrigin.OBSERVED
    assert stored.transcript_id == TRACK and stored.segment_id == SEGMENTS[1].id
    assert stored.payload["completed"] is True and stored.payload["started_at"]
    again = service.summarize(USER, ITEM, request)
    assert again.status == "reused" and again.shadowing_sentences == 1
    # The summary closes the session: a new Finish right away counts nothing.
    fresh = service.summarize(USER, ITEM, SessionSummaryRequest(id=uuid4()))
    assert fresh.shadowing_sentences == 0 and not fresh.completed


def test_the_last_part_of_the_video_has_no_next_part():
    end = StudyRegionContext(lines=(RegionLine("s1", str(SEGMENTS[9].id), 40_000, 44_000, "sentence 10"),))
    service, _ = summary_service(region=end)
    assert service.summarize(USER, ITEM, SessionSummaryRequest(id=uuid4())).next_part is None


@pytest.mark.parametrize("user,status,region,code", [
    (SimpleNamespace(id=uuid4()), "learning_objects_ready", REGION, "library_item_not_found"),
    (USER, "processing", REGION, "video_not_ready"),
    (USER, "learning_objects_ready", None, "no_study_part"),
])
def test_wrong_owner_unready_video_or_no_part_is_refused(user, status, region, code):
    service, events = summary_service(region=region, video_status=status)
    with pytest.raises(PracticeLogError) as error:
        service.summarize(user, ITEM, SessionSummaryRequest(id=uuid4()))
    assert error.value.code == code and events.rows == {}


def test_a_reused_id_for_another_event_is_a_conflict():
    reused = uuid4()
    service, _ = summary_service(Events([PracticeEvent(id=reused, user_id=OWNER, library_item_id=ITEM,
                                                       kind=PracticeKind.WORD_LOOKUP, origin=PracticeOrigin.OBSERVED,
                                                       transcript_id=TRACK, segment_id=SEGMENTS[1].id,
                                                       created_at=NOW - timedelta(days=1))]))
    with pytest.raises(PracticeLogError) as error:
        service.summarize(USER, ITEM, SessionSummaryRequest(id=reused))
    assert error.value.code == "practice_event_conflict"


# --- Recording region choices and companion turns ----------------------------------------

def test_region_choices_and_companion_turns_are_recorded_as_facts_and_never_fail_the_caller():
    store = Events()
    log = PracticeLogService(library=Mock(), videos=Mock(), transcripts=Mock(), segments=Mock(), events=store)
    log.record_region_opened(user_id=OWNER, library_item_id=ITEM, transcript_id=TRACK,
                             start_segment_id=SEGMENTS[1].id, end_segment_id=SEGMENTS[3].id,
                             start_ms=8000, end_ms=20000, segment_count=3)
    log.record_companion_turn(user_id=OWNER, library_item_id=ITEM, turn=2)
    opened, turn = sorted(store.rows.values(), key=lambda row: row.kind.value != "region_opened")
    assert opened.kind == PracticeKind.REGION_OPENED and opened.segment_id == SEGMENTS[1].id
    assert opened.payload == {"end_segment_id": str(SEGMENTS[3].id), "start_ms": 8000, "end_ms": 20000,
                              "segment_count": 3}
    assert turn.kind == PracticeKind.COMPANION_TURN and turn.payload == {"turn": 2}
    assert turn.transcript_id is None and turn.segment_id is None
    failing = Mock()
    failing.record.side_effect = RuntimeError("database unavailable")
    PracticeLogService(library=Mock(), videos=Mock(), transcripts=Mock(), segments=Mock(),
                       events=failing).record_companion_turn(user_id=OWNER, library_item_id=ITEM, turn=1)


def test_the_repository_stores_a_turn_without_a_sentence_and_hides_boundaries_from_the_companion():
    table = _Table(data=[[], [_row(kind="companion_turn", transcript_id=None, segment_id=None, payload={"turn": 1})],
                         [_row()]])
    repo = PracticeEventRepository(SimpleNamespace(table=lambda name: table))
    repo.table = lambda: table
    stored, _ = repo.record(PracticeEvent(id=uuid4(), user_id=OWNER, library_item_id=ITEM,
                                          kind=PracticeKind.COMPANION_TURN, origin=PracticeOrigin.OBSERVED,
                                          transcript_id=None, segment_id=None, payload={"turn": 1}))
    insert = next(call for call in table.calls if call[0] == "insert")[1][0]
    assert insert["transcript_id"] is None and insert["segment_id"] is None
    assert stored.segment_id is None
    repo.recent(user_id=OWNER, library_item_id=ITEM, limit=5)
    kinds = next(call for call in table.calls if call[0] == "in_")
    assert kinds[1] == ("kind", [kind.value for kind in COMPANION_VISIBLE_KINDS])


def test_the_companion_records_a_turn_about_a_video_and_survives_a_log_failure():
    from tests.learning.test_companion import ITEM_ID, OWNER as COMPANION_OWNER, make_service, speech, turn_output
    from app.modules.learning.domain.companion import CompanionEntry
    service = make_service(outputs=(turn_output(), turn_output()), texts=["I like flying"])
    service.practice = Mock()
    service.practice.recent.return_value = []
    first = service.start(CurrentUser(id=COMPANION_OWNER), CompanionEntry.VIDEO, ITEM_ID)
    service.practice.record_companion_turn.assert_not_called()  # the opening is not a learner turn
    service.turn(CurrentUser(id=COMPANION_OWNER), first.session_ticket, speech())
    service.practice.record_companion_turn.assert_called_once_with(
        user_id=COMPANION_OWNER, library_item_id=ITEM_ID, turn=1)
    service.practice.record_companion_turn.side_effect = RuntimeError("database unavailable")
    second = make_service(outputs=(turn_output(), turn_output()), texts=["I like flying"])
    second.practice = service.practice
    opened = second.start(CurrentUser(id=COMPANION_OWNER), CompanionEntry.VIDEO, ITEM_ID)
    assert second.turn(CurrentUser(id=COMPANION_OWNER), opened.session_ticket, speech()).reply


# --- API and migration -------------------------------------------------------------------

@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=OWNER)
    service, events = summary_service(Events([event(PracticeKind.SHADOWING_ATTEMPTED, 3)]))
    # The forged request is refused by validation before it reaches the limiter.
    limiter = SlidingWindowLimiter({"practice_event": (1, 60)})
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_session_summary_service] = lambda: service
    app.dependency_overrides[get_practice_log_limiter] = lambda: limiter
    try:
        yield SimpleNamespace(client=TestClient(app), headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_the_api_takes_only_an_id_and_is_rate_limited(api):
    url = f"/api/v1/v3/learner/me/library/videos/{ITEM}/session-summary"
    assert api.client.post(url, json={"id": str(uuid4())}).status_code == 401
    forged = api.client.post(url, headers=api.headers, json={"id": str(uuid4()), "completed": True})
    assert forged.status_code == 422
    ok = api.client.post(url, headers=api.headers, json={"id": str(uuid4())})
    assert ok.status_code == 200 and ok.json()["shadowing_sentences"] == 1 and ok.json()["completed"] is True
    assert api.client.post(url, headers=api.headers, json={"id": str(uuid4())}).status_code == 429


def test_the_migration_adds_the_kinds_and_allows_no_sentence_only_for_companion_turns():
    sql = MIGRATION.read_text(encoding="utf-8")
    for kind in ("region_opened", "session_summarized", "companion_turn", "region_question_answered",
                 "dictation_checked", "shadowing_attempted", "word_lookup"):
        assert f"'{kind}'" in sql
    assert "check ((transcript_id is not null and segment_id is not null) or kind = 'companion_turn')" in sql
    assert "grant" not in sql.lower() and "drop table" not in sql.lower()

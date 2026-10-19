"""M1 S4: the practice log (server-rechecked Dictation, lookups, Shadowing) and the companion's view of it."""
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.speaking import get_practice_log_limiter, get_practice_log_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.practice_log import (
    DictationEventRequest,
    LookupEventRequest,
    PracticeEventConflict,
    PracticeLogError,
    PracticeLogService,
)
from app.modules.learning.domain.companion import CompanionEntry
from app.modules.learning.domain.practice_log import (
    PracticeEvent,
    PracticeKind,
    PracticeOrigin,
    dictation_diff,
    dictation_summary,
    dictation_tokens,
    is_unspaced,
    practice_line,
)
from app.modules.learning.infrastructure.practice_events import PracticeEventRepository
from app.platform.rate_limit import SlidingWindowLimiter
from tests.learning.test_companion import ITEM_ID, OWNER, USER, make_service, speech, turn_output
from tests.learning.test_companion_region import REGION, SEG_B

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase/migrations/20261019150000_practice_log_m1s4.sql"
OTHER = uuid4()
VIDEO_ID, TRACK_ID = uuid4(), uuid4()
SENTENCE = SimpleNamespace(id=uuid4(), transcript_id=TRACK_ID, text="So I ended up taking a taxi.",
                           start_ms=12_000, end_ms=15_500)


class MemoryEvents:
    def __init__(self, fail=False):
        self.rows: dict = {}
        self.fail = fail

    def record(self, event):
        if self.fail:
            raise RuntimeError("database unavailable")
        existing = self.rows.get(event.id)
        if existing is not None:
            if (existing.user_id, existing.kind, existing.segment_id) != (event.user_id, event.kind, event.segment_id):
                raise PracticeEventConflict("reused")
            return existing, False
        self.rows[event.id] = event
        return event, True

    def recent(self, *, user_id, library_item_id, limit):
        rows = [row for row in self.rows.values() if row.user_id == user_id and row.library_item_id == library_item_id]
        return list(reversed(rows))[:limit]


def log_service(*, language="en", events=None, video_status="learning_objects_ready"):
    library, videos, transcripts, segments = Mock(), Mock(), Mock(), Mock()
    library.get_for_user.side_effect = lambda library_item_id, user_id: (
        SimpleNamespace(video_id=VIDEO_ID) if (library_item_id, user_id) == (ITEM_ID, OWNER) else None)
    videos.get_by_id.return_value = SimpleNamespace(id=VIDEO_ID, original_language_code=language,
                                                    processing_status=video_status)
    transcripts.get_by_id.side_effect = lambda transcript_id: SimpleNamespace(
        id=TRACK_ID, video_id=VIDEO_ID, is_original=True, language_code=language) if transcript_id == TRACK_ID else None
    foreign = SimpleNamespace(id=uuid4(), transcript_id=uuid4(), text="Elsewhere.")
    segments.get_by_id.side_effect = {SENTENCE.id: SENTENCE, foreign.id: foreign}.get
    service = PracticeLogService(library=library, videos=videos, transcripts=transcripts, segments=segments,
                                 events=events or MemoryEvents())
    return service, foreign


def dictation(**overrides):
    data = {"id": uuid4(), "segment_id": SENTENCE.id, "level": "hard", "answer": "so I end up taking taxi"}
    data.update(overrides)
    return DictationEventRequest(**data)


# --- Domain ---------------------------------------------------------------------------

def test_tokens_and_diff_match_the_web_panel_rules():
    assert dictation_tokens("So, I ended-up taking a TAXI!", False) == ["So", "I", "ended-up", "taking", "a", "TAXI"]
    assert dictation_tokens("我坐了出租车。", True) == ["我", "坐", "了", "出", "租", "车"]
    kinds = [kind for kind, _, _ in dictation_diff(["So", "I", "ended", "up"], ["so", "i", "end", "up", "now"])]
    assert kinds == ["correct", "correct", "wrong", "correct", "extra"]
    assert is_unspaced("zh-CN") and is_unspaced("ja") and not is_unspaced("en")


def test_the_summary_keeps_counts_and_a_few_missed_words_never_the_answer():
    summary = dictation_summary(SENTENCE.text, "so I end up taking taxi", unspaced=False, level="hard", hint_shown=True)
    assert summary["total"] == 7 and summary["correct"] == 5 and summary["missed"] == ["ended", "a"]
    assert summary["client_reported"] == {"hint_shown": True}
    assert "end up taking" not in str(summary)


def test_companion_lines_are_factual_and_only_for_observed_events():
    event = PracticeEvent(id=uuid4(), user_id=OWNER, library_item_id=ITEM_ID, kind=PracticeKind.DICTATION_CHECKED,
                          origin=PracticeOrigin.OBSERVED, transcript_id=TRACK_ID, segment_id=SENTENCE.id,
                          payload={"total": 7, "correct": 5, "missed": ["ended", "a"]})
    assert practice_line(event, "s2") == "dictation of s2: 5 of 7 right; missed: ended, a"
    assert practice_line(event, None).startswith("dictation of another part of the video")
    inferred = PracticeEvent(**{**event.__dict__, "origin": PracticeOrigin.INFERRED})
    assert practice_line(inferred, "s2") is None


# --- Service ---------------------------------------------------------------------------

def test_dictation_is_rechecked_by_the_server_and_stored_once_per_id():
    service, _ = log_service()
    request = dictation()
    first = service.record_dictation(USER, ITEM_ID, request)
    again = service.record_dictation(USER, ITEM_ID, request)
    assert (first.status, again.status) == ("created", "reused")
    assert (first.total, first.correct, first.missed) == (7, 5, ["ended", "a"])
    stored = next(iter(service.events.rows.values()))
    assert stored.kind == PracticeKind.DICTATION_CHECKED and stored.origin == PracticeOrigin.OBSERVED
    assert stored.transcript_id == TRACK_ID and "answer" not in stored.payload


def test_chinese_dictation_counts_characters():
    service, _ = log_service(language="zh")
    service.segments.get_by_id.side_effect = lambda _id: SimpleNamespace(id=SENTENCE.id, transcript_id=TRACK_ID,
                                                                         text="我坐了出租车。")
    view = service.record_dictation(USER, ITEM_ID, dictation(answer="我坐出租车"))
    assert (view.total, view.correct, view.missed) == (6, 5, ["了"])


def test_wrong_owner_foreign_sentence_unready_video_and_reused_ids_are_refused():
    service, foreign = log_service()
    with pytest.raises(PracticeLogError) as other:
        service.record_dictation(CurrentUser(id=OTHER), ITEM_ID, dictation())
    with pytest.raises(PracticeLogError) as elsewhere:
        service.record_dictation(USER, ITEM_ID, dictation(segment_id=foreign.id))
    assert (other.value.status_code, elsewhere.value.status_code) == (404, 404)
    unready, _ = log_service(video_status="pending")
    with pytest.raises(PracticeLogError) as waiting:
        unready.record_dictation(USER, ITEM_ID, dictation())
    assert waiting.value.code == "video_not_ready"
    request = dictation()
    service.record_dictation(USER, ITEM_ID, request)
    with pytest.raises(PracticeLogError) as reused:
        service.record_lookup(USER, ITEM_ID, LookupEventRequest(id=request.id, segment_id=SENTENCE.id,
                                                                start_codepoint=5, end_codepoint=13))
    assert reused.value.status_code == 409


def test_lookups_store_the_server_text_of_a_valid_span_only():
    service, _ = log_service()
    view = service.record_lookup(USER, ITEM_ID, LookupEventRequest(id=uuid4(), segment_id=SENTENCE.id,
                                                                   start_codepoint=5, end_codepoint=13))
    assert view.kind == "word_lookup"
    assert next(iter(service.events.rows.values())).payload["text"] == "ended up"
    for start, end in [(5, 99), (13, 5), (0, 28 + 50)]:
        with pytest.raises((PracticeLogError, ValidationError)):
            service.record_lookup(USER, ITEM_ID, LookupEventRequest(id=uuid4(), segment_id=SENTENCE.id,
                                                                    start_codepoint=start, end_codepoint=end))


def test_requests_carry_selectors_and_raw_input_only():
    with pytest.raises(ValidationError):
        DictationEventRequest(id=uuid4(), segment_id=SENTENCE.id, level="hard", answer="x", correct=7)
    with pytest.raises(ValidationError):
        DictationEventRequest(id=uuid4(), segment_id=SENTENCE.id, level="perfect", answer="x")
    with pytest.raises(ValidationError):
        DictationEventRequest(id=uuid4(), segment_id=SENTENCE.id, level="hard", answer="x" * 601)


def test_a_shadowing_record_never_fails_the_attempt_and_keeps_no_score():
    service, _ = log_service()
    service.record_shadowing(user_id=OWNER, library_item_id=ITEM_ID, transcript_id=TRACK_ID, segment_id=SENTENCE.id)
    stored = next(iter(service.events.rows.values()))
    assert stored.kind == PracticeKind.SHADOWING_ATTEMPTED and stored.payload == {}
    failing, _ = log_service(events=MemoryEvents(fail=True))
    failing.record_shadowing(user_id=OWNER, library_item_id=ITEM_ID, transcript_id=TRACK_ID, segment_id=SENTENCE.id)


# --- Companion ------------------------------------------------------------------------

def test_the_companion_sees_recent_observed_practice_every_turn_by_region_line():
    events = MemoryEvents()
    service = make_service(outputs=(turn_output(), turn_output()), texts=["I could not hear it"])
    reader = Mock()
    reader.for_learner.return_value = REGION
    service.regions = reader
    service.practice = PracticeLogService(library=Mock(), videos=Mock(), transcripts=Mock(), segments=Mock(),
                                          events=events)
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert "<practice>" not in service.model.prompts[0]
    # The learner opens the suggested Dictation during the conversation.
    events.record(PracticeEvent(id=uuid4(), user_id=OWNER, library_item_id=ITEM_ID,
                                kind=PracticeKind.DICTATION_CHECKED, origin=PracticeOrigin.OBSERVED,
                                transcript_id=TRACK_ID, segment_id=UUID(SEG_B),
                                payload={"total": 6, "correct": 4, "missed": ["ended", "up"]},
                                created_at=datetime.now(UTC)))
    service.turn(USER, first.session_ticket, speech())
    assert "<practice>\n- dictation of s2: 4 of 6 right; missed: ended, up\n</practice>" in service.model.prompts[1]
    assert "never score it" in service.model.prompts[1]


def test_a_practice_log_failure_never_fails_a_companion_turn():
    service = make_service()
    service.practice = Mock()
    service.practice.recent.side_effect = RuntimeError("database unavailable")
    assert service.start(USER, CompanionEntry.VIDEO, ITEM_ID).reply
    assert "<practice>" not in service.model.prompts[0]


# --- Repository and API -----------------------------------------------------------------

class _Query:
    def __init__(self, table):
        self.table = table

    def __getattr__(self, name):
        def chain(*args, **kwargs):
            self.table.calls.append((name, args, kwargs))
            return self
        return chain

    def execute(self):
        return SimpleNamespace(data=self.table.data.pop(0) if self.table.data else [])


class _Table:
    def __init__(self, data=(), fail_insert=None):
        self.data, self.calls, self.fail_insert = list(data), [], fail_insert

    def select(self, *args):
        return _Query(self)

    def delete(self):
        return _Query(self)

    def insert(self, payload):
        self.calls.append(("insert", (payload,), {}))
        if self.fail_insert:
            raise self.fail_insert
        return _Query(self)


def _row(**overrides):
    row = {"id": str(uuid4()), "user_id": str(OWNER), "library_item_id": str(ITEM_ID), "kind": "dictation_checked",
           "origin": "observed", "transcript_id": str(TRACK_ID), "segment_id": str(SENTENCE.id),
           "payload": {"total": 1}, "created_at": "2026-10-19T10:00:00Z"}
    row.update(overrides)
    return row


def test_the_repository_purges_expired_rows_and_reconciles_duplicate_ids():
    event = PracticeEvent(id=uuid4(), user_id=OWNER, library_item_id=ITEM_ID, kind=PracticeKind.DICTATION_CHECKED,
                          origin=PracticeOrigin.OBSERVED, transcript_id=TRACK_ID, segment_id=SENTENCE.id)
    duplicate = type("APIError", (Exception,), {"code": "23505"})("duplicate key value")
    same = _Table(data=[[], [_row(id=str(event.id))]], fail_insert=duplicate)
    repo = PracticeEventRepository(SimpleNamespace(table=lambda name: same))
    repo.table = lambda: same
    stored, created = repo.record(event)
    assert not created and stored.id == event.id
    assert any(call[0] == "lte" and call[1][0] == "expires_at" for call in same.calls)  # lazy purge first
    other = _Table(data=[[], [_row(id=str(event.id), user_id=str(OTHER))]], fail_insert=duplicate)
    repo.table = lambda: other
    with pytest.raises(PracticeEventConflict):
        repo.record(event)


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=OWNER)
    service, _ = log_service()
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_practice_log_service] = lambda: service
    limiter = SlidingWindowLimiter({"practice_event": (1, 60)})
    app.dependency_overrides[get_practice_log_limiter] = lambda: limiter
    try:
        yield SimpleNamespace(client=TestClient(app), headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_the_api_rejects_client_authority_and_is_rate_limited(api):
    url = f"/api/v1/v3/learner/me/library/videos/{ITEM_ID}/practice-events/dictation"
    body = {"id": str(uuid4()), "segment_id": str(SENTENCE.id), "level": "hard", "answer": "so I ended up"}
    assert api.client.post(url, json=body).status_code == 401
    assert api.client.post(url, headers=api.headers, json={**body, "correct": 99}).status_code == 422
    created = api.client.post(url, headers=api.headers, json=body)
    assert created.status_code == 200 and created.json()["status"] == "created"
    assert "answer" not in created.json()
    assert api.client.post(url, headers=api.headers, json=body).status_code == 429


def test_the_migration_keeps_the_log_owner_bound_bounded_and_service_written():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "foreign key (library_item_id, user_id)" in sql and "on delete cascade" in sql
    assert "pg_column_size(payload) <= 2048" in sql and "interval '90 days'" in sql
    assert "check (kind in ('dictation_checked', 'shadowing_attempted', 'word_lookup'))" in sql
    assert "revoke all privileges on v3.learner_practice_events from public, anon, authenticated;" in sql
    assert "grant select on v3.learner_practice_events to authenticated;" in sql
    assert "using ((select auth.uid()) = user_id)" in sql and "grant insert" not in sql

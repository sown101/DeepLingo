import base64
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring import session_events as wiring
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.speaking_history import (
    HistoryVideoNotFound, InvalidHistoryCursor, SpeakingHistoryService, decode_cursor,
)
from app.modules.learning.infrastructure.session_events import SpeakingSessionRepository

USER, OTHER, VIDEO, WORD = uuid4(), uuid4(), uuid4(), uuid4()
NOW = datetime(2026, 10, 27, 10, tzinfo=UTC)


def row(n=1, **changes):
    return {"id": str(UUID(int=n)), "user_id": str(USER), "language_code": "en", "library_item_id": str(VIDEO),
            "occurred_at": NOW.isoformat(), "expires_at": (NOW + timedelta(minutes=15)).isoformat(),
            "status": "completed", "targets": [{"concept_id": str(WORD), "text": "share"}],
            "events": [{"concept_id": str(WORD), "text": "share", "kind": "framed_use"}], **changes}


class Reader:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def owns_video(self, user_id, library_item_id):
        return user_id == USER and library_item_id == VIDEO

    def history(self, user_id, **options):
        self.calls.append((user_id, options))
        rows = [r for r in self.rows if r["user_id"] == str(user_id)
                and (options["language_code"] is None or r["language_code"] == options["language_code"])
                and (options["library_item_id"] is None or r["library_item_id"] == str(options["library_item_id"]))]
        key = lambda r: (datetime.fromisoformat(r["occurred_at"]), UUID(r["id"]))
        if options["before"] is not None:
            rows = [r for r in rows if key(r) < options["before"]]
        return sorted(rows, key=key, reverse=True)[:options["limit"]]


def service(rows):
    reader = Reader(rows)
    return SpeakingHistoryService(reader, clock=lambda: NOW), reader


def test_history_is_owned_filtered_and_strips_diagnostics_and_raw_fields():
    own = row(user_metadata="private", context_key="private", error_code="private", transcript="private", audio="private")
    own["events"][0]["quote"] = "private"
    history, reader = service([own, row(2, user_id=str(OTHER)), row(3, language_code="zh")])
    result = history.list(USER, language_code="en", library_item_id=VIDEO).model_dump(mode="json")
    assert len(result["sessions"]) == 1 and result["sessions"][0]["events"][0]["kind"] == "framed_use"
    assert not any(key in json.dumps(result) for key in ["private", "user_id", "context_key", "expires_at", "quote", "audio", "transcript"])
    assert reader.calls[0][0] == USER and reader.calls[0][1]["limit"] == 21


def test_cursor_pages_include_tied_timestamps_exactly_once_and_survive_newer_insertions():
    history, reader = service([row(i) for i in range(1, 8)])
    first = history.list(USER, limit=2)
    assert [x.session_id.int for x in first.sessions] == [7, 6]
    reader.rows.append(row(8, occurred_at=(NOW + timedelta(seconds=1)).isoformat()))
    ids = [x.session_id.int for x in first.sessions]
    cursor = first.next_cursor
    while cursor:
        page = history.list(USER, cursor=cursor, limit=2)
        ids.extend(x.session_id.int for x in page.sessions)
        cursor = page.next_cursor
    assert ids == [7, 6, 5, 4, 3, 2, 1]


@pytest.mark.parametrize("status", ["queued", "processing", "projecting"])
def test_pending_results_never_expose_committed_but_unprojected_events_and_expire_without_writes(status):
    history, reader = service([row(status=status), row(2, status=status, expires_at=NOW.isoformat())])
    result = history.list(USER)
    assert [(x.status, x.events) for x in result.sessions] == [("expired", []), (status, [])]
    assert all(r["status"] == status for r in reader.rows)


def test_deleted_video_and_empty_completed_result_remain_readable():
    history, _ = service([row(library_item_id=None, events=[])])
    result = history.list(USER)
    assert result.sessions[0].library_item_id is None and result.sessions[0].events == []
    assert result.next_cursor is None


@pytest.mark.parametrize("cursor", ["", "bad!", "A" * 513,
    base64.urlsafe_b64encode(b'{}').decode().rstrip('='),
    base64.urlsafe_b64encode(b'["2026-01-01","invalid"] bad').decode().rstrip('='),
    base64.urlsafe_b64encode(json.dumps(["2026-01-01T00:00:00", str(WORD)]).encode()).decode().rstrip('='),
    base64.urlsafe_b64encode(json.dumps(["0),user_id.neq.other", str(WORD)]).encode()).decode().rstrip('=')])
def test_invalid_or_injected_cursor_is_rejected_before_database_read(cursor):
    history, reader = service([])
    with pytest.raises(InvalidHistoryCursor):
        history.list(USER, cursor=cursor)
    assert reader.calls == []


def test_cursor_normalizes_timezone_and_uuid_before_raw_postgrest_filters():
    raw = base64.urlsafe_b64encode(json.dumps(["2026-10-27T17:00:00+07:00", str(WORD)]).encode()).decode().rstrip('=')
    assert decode_cursor(raw) == (NOW, WORD)


def test_foreign_and_missing_library_item_are_indistinguishable_before_history_read():
    history, reader = service([row()])
    for video in [uuid4(), uuid4()]:
        with pytest.raises(HistoryVideoNotFound):
            history.list(USER, library_item_id=video)
    assert reader.calls == []


def test_repository_bounds_and_orders_owner_query_and_only_selects_metadata():
    client = Mock()
    query = client.schema.return_value.table.return_value
    for method in ['select', 'eq', 'or_', 'order', 'limit']:
        getattr(query, method).return_value = query
    query.execute.return_value.data = []
    repo = SpeakingSessionRepository(client)
    repo.history(USER, language_code="en", library_item_id=VIDEO, before=(NOW, WORD), limit=21)
    assert ("user_id", str(USER)) in [c.args for c in query.eq.call_args_list]
    assert ("library_item_id", str(VIDEO)) in [c.args for c in query.eq.call_args_list]
    assert ("language_code", "en") in [c.args for c in query.eq.call_args_list]
    assert query.or_.call_args.args == (f"occurred_at.lt.{NOW.isoformat()},and(occurred_at.eq.{NOW.isoformat()},id.lt.{WORD})",)
    assert [c.args for c in query.order.call_args_list] == [("occurred_at",), ("id",)]
    assert all(c.kwargs == {"desc": True} for c in query.order.call_args_list)
    query.limit.assert_called_once_with(21)
    assert not any(k in query.select.call_args.args[0] for k in ["*", "user_id", "context_key", "error_code", "audio", "transcript", "quote", "judge"])
    query.update.assert_not_called()


def test_repository_video_check_is_owned_and_bounded():
    client = Mock();query = client.schema.return_value.table.return_value
    for method in ['select', 'eq', 'limit']:
        getattr(query, method).return_value = query
    query.execute.return_value.data = []
    assert not SpeakingSessionRepository(client).owns_video(USER, VIDEO)
    assert [("user_id", str(USER)), ("id", str(VIDEO))] == [c.args for c in query.eq.call_args_list]
    query.limit.assert_called_once_with(1)


def test_history_factory_is_available_with_extraction_disabled_and_needs_no_model_or_redis(monkeypatch):
    monkeypatch.setattr(wiring.settings, "COMPANION_SESSION_EVENTS_ENABLED", False)
    monkeypatch.setattr(wiring, "service_client", lambda: Mock())
    monkeypatch.setattr(wiring, "Redis", Mock(side_effect=AssertionError("No Redis needed")))
    monkeypatch.setattr(wiring, "_language_model", Mock(side_effect=AssertionError("No AI needed")))
    wiring.get_speaking_history_service.cache_clear()
    try:
        assert isinstance(wiring.get_speaking_history_service(), SpeakingHistoryService)
    finally:
        wiring.get_speaking_history_service.cache_clear()


@pytest.fixture
def api():
    history, reader = service([row(), row(2, user_id=str(OTHER))])
    verifier = Mock();verifier.verify.return_value = CurrentUser(id=USER)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[wiring.get_speaking_history_service] = lambda: history
    try:
        yield SimpleNamespace(client=TestClient(app), reader=reader, headers={"Authorization": "Bearer synthetic.user.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_api_uses_authenticated_identity_and_private_response_cache_policy(api):
    url = "/api/v1/v3/learner/me/speaking-sessions"
    assert api.client.get(url).status_code == 401
    response = api.client.get(url, params={"user_id": str(OTHER)}, headers=api.headers)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert len(response.json()['sessions']) == 1
    assert all(user == USER for user, _ in api.reader.calls)


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 51}, {"language_code": "xx"},
    {"library_item_id": "bad"}, {"cursor": "bad!"}, {"cursor": "A" * 513}])
def test_api_rejects_invalid_selectors(api, params):
    response = api.client.get('/api/v1/v3/learner/me/speaking-sessions', params=params, headers=api.headers)
    assert response.status_code == 422 and not api.reader.calls


def test_api_foreign_and_missing_video_are_404_and_database_failures_are_sanitized(api):
    url = '/api/v1/v3/learner/me/speaking-sessions'
    for video in [uuid4(), uuid4()]:
        assert api.client.get(url, params={"library_item_id": str(video)}, headers=api.headers).json() == {"detail": {"code": "library_item_not_found"}}
    api.reader.history = Mock(side_effect=RuntimeError("private database diagnostic"))
    response = api.client.get(url, headers=api.headers)
    assert response.status_code == 503 and response.json() == {"detail": {"code": "speaking_history_unavailable"}}

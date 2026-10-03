"""Real HTTP/composition gates, injected persistence only; never live DB/Auth/AI."""
import ast
import importlib
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_content import get_content_ingestion_service
from app.api.routers.v3_foundation import get_v3_foundation_service
from app.api.routers.v3_learner import get_learner_model_service
from app.api.routers.v3_library import get_learner_library_service
from app.api.routers.v3_mastery import get_mastery_evidence_service
from app.domain.models.learner import Attempt
from app.domain.models.review import ReviewGrade
from app.main import app
from test_v6a1_content_library import FakeVerifier, USER_A, USER_B, make_service, user
from test_v3_assessment_application_transaction import make_hardened_service
from test_v3_mastery_update import ACTIVITY_ID
from test_v3_content_ingestion import make_service as make_ingestion_service, FakeVerifier as IngestVerifier


ROOT = Path(__file__).resolve().parents[1]
AUTH = {"Authorization": "Bearer a.b.c"}
LEGACY = "/api/v1"
# Exact old paths/methods: include both Library slash variants and GET side effects.
RETIRED = [
    ("POST", "/library/add"), ("GET", "/library"), ("GET", "/library/"),
    ("GET", "/library/favorites"), ("PUT", "/library/{video_id}"),
    ("POST", "/library/{video_id}/progress"),
    ("POST", "/library/{video_id}/favorite"), ("DELETE", "/library/{video_id}"),
    ("GET", "/vocabulary/groups"), ("POST", "/vocabulary/groups"),
    ("PATCH", "/vocabulary/groups/{group_id}"), ("DELETE", "/vocabulary/groups/{group_id}"),
    ("GET", "/vocabulary/groups/smart"), ("GET", "/vocabulary/saved"),
    ("POST", "/vocabulary/saved"), ("DELETE", "/vocabulary/saved/{saved_word_id}"),
    ("POST", "/vocabulary/saved/{saved_word_id}/groups/{group_id}"),
    ("DELETE", "/vocabulary/saved/{saved_word_id}/groups/{group_id}"),
    ("GET", "/vocabulary/flashcards/due"), ("POST", "/vocabulary/flashcards/rate"),
    ("GET", "/dictionary/lookup"), ("GET", "/dictionary/ai-enrich"),
    ("POST", "/dictionary/ai-chat"), ("POST", "/shadowing/score"),
    ("POST", "/videos/import"), ("POST", "/videos/{video_id}/retry"),
    ("DELETE", "/videos/{video_id}"), ("POST", "/channels/add"),
    ("POST", "/channels/{channel_id}/sync"), ("DELETE", "/channels/{channel_id}"),
    ("POST", "/subtitles/{subtitle_id}/explain"),
    ("POST", "/subtitles/{subtitle_id}/update-analysis"),
]


@pytest.fixture(autouse=True)
def reset_overrides():
    previous = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)


def mounted():
    return {(method, route.path) for route in app.routes for method in getattr(route, "methods", [])}


def test_unsafe_routes_are_not_mounted_or_in_openapi():
    unsafe = {(method, LEGACY + path) for method, path in RETIRED}
    assert not (unsafe & mounted())
    schema = app.openapi()
    assert not any(method.lower() in schema["paths"].get(path, {}) for method, path in unsafe)


@pytest.mark.parametrize("method,path", RETIRED)
@pytest.mark.parametrize("authenticated", [False, True])
def test_retired_routes_fail_closed_even_with_identity_rating_and_correctness(method, path, authenticated):
    # Fail before HTTP if a regression remounts a handler: no accidental live I/O.
    assert (method, LEGACY + path) not in mounted()
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_A)
    concrete = path
    for field in ("video_id", "group_id", "saved_word_id", "channel_id", "subtitle_id"):
        concrete = concrete.replace("{" + field + "}", str(USER_B))
    response = TestClient(app).request(
        method, LEGACY + concrete, headers=AUTH if authenticated else {},
        params={"user_id": str(USER_B), "word": "word", "language": "en", "rating": 4},
        json={"user_id": str(USER_B), "video_id": str(USER_B), "flashcard_id": str(USER_B),
              "rating": 4, "is_correct": True, "correct": True, "due_at": "2099-01-01"},
    )
    read_only_match = path in {"/videos/import", "/videos/{video_id}", "/channels/add", "/channels/{channel_id}"}
    assert response.status_code == (405 if read_only_match else 404)
    assert response.json() == {"detail": "Method Not Allowed" if read_only_match else "Not Found"}
    if read_only_match:
        assert response.headers["allow"] == "GET"


@pytest.mark.parametrize("family", ["library", "vocabulary", "dictionary", "shadowing"])
def test_retired_router_cannot_restore_unsafe_endpoints_via_another_mount(family):
    assert importlib.import_module(f"app.features.{family}.router").router.routes == []


def test_remaining_legacy_content_routers_are_read_only():
    for family in ("videos", "channels", "subtitles"):
        router = importlib.import_module(f"app.features.{family}.router").router
        assert router.routes
        assert all(route.methods == {"GET"} for route in router.routes)


def test_fsrs_math_has_one_production_sdk_boundary():
    users = []
    for source in (ROOT / "app").rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "fsrs":
                users.append(source.relative_to(ROOT).as_posix())
            elif isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "fsrs" for alias in node.names):
                users.append(source.relative_to(ROOT).as_posix())
    assert set(users) == {"app/domain/services/fsrs_adapter.py"}


def test_active_v3_library_mutation_requires_auth_and_rejects_body_identity():
    service, _, library, _, _ = make_service()
    app.dependency_overrides[get_learner_library_service] = lambda: service
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_A)
    client = TestClient(app)
    path = "/api/v1/v3/learner/me/library/videos"
    assert client.post(path, json={"url": "https://youtu.be/shared123"}).status_code == 401
    assert client.post(path, headers=AUTH, json={"url": "https://youtu.be/shared123", "user_id": str(USER_B)}).status_code == 422
    own = client.post(path, headers=AUTH, json={"url": "https://youtu.be/shared123"})
    assert own.status_code == 202
    item_id = own.json()["item"]["library_item_id"]
    from uuid import UUID
    assert library.get_for_user(library_item_id=UUID(item_id), user_id=USER_A) is not None
    assert library.get_for_user(library_item_id=UUID(item_id), user_id=USER_B) is None


def test_cross_user_library_retry_cannot_mutate_resource_but_owner_can_retry():
    service, videos, _, _, dispatcher = make_service()
    item = service.import_video(user(USER_B), "https://youtu.be/shared123").item
    videos.by_id[item.video_id] = videos.by_id[item.video_id].model_copy(update={
        "processing_status": "failed", "processing_retryable": True,
    })
    app.dependency_overrides[get_learner_library_service] = lambda: service
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_A)
    client = TestClient(app)
    path = f"/api/v1/v3/learner/me/library/videos/{item.library_item_id}/retry"
    before = len(dispatcher.video_ids)
    assert client.post(path, headers=AUTH).status_code == 404
    assert len(dispatcher.video_ids) == before
    assert videos.by_id[item.video_id].processing_status == "failed"
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_B)
    assert client.post(path, headers=AUTH).status_code == 202
    assert len(dispatcher.video_ids) == before + 1


def test_server_assessment_not_client_rating_schedules_once_and_rejects_wrong_owner(monkeypatch):
    service, parts = make_hardened_service()
    attempt_id = uuid4()
    parts["attempts"].rows[attempt_id] = Attempt(
        id=attempt_id, activity_id=ACTIVITY_ID, user_id=USER_A,
        response_payload={"selected_option": "delay"},
    )
    adapter = service.review_scheduler.adapter
    calls = []
    original = adapter.apply
    def observed(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)
    monkeypatch.setattr(adapter, "apply", observed)
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_B)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: service
    client = TestClient(app)
    path = f"/api/v1/v3/learner/me/attempts/{attempt_id}/assess"
    assert client.post(path).status_code == 401
    assert client.post(path, headers=AUTH).status_code == 404
    assert not calls and not parts["review_events"].events
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_A)
    # /assess has no caller grading contract. Even supplied junk cannot author grades.
    malicious = {"rating": 1, "is_correct": False, "correct": False, "user_id": str(USER_B)}
    first = client.post(path, headers=AUTH, json=malicious)
    second = client.post(path, headers=AUTH)
    assert first.status_code == second.status_code == 200
    assert first.json()["outcome"] == "correct"
    # Proposal computation may repeat; only its coordinated durable effects are unique.
    assert calls and all(call["grade"] == ReviewGrade.GOOD for call in calls)
    assert len(parts["review_states"].updates) == len(parts["review_events"].events) == 1
    event = parts["review_events"].events[0]
    assert event.rating == ReviewGrade.GOOD and event.attempt_id == attempt_id
    assert len(parts["applications"].rows) == 1


SELF_ROUTES = [("GET", "/language-preferences"), ("GET", "/learner/me/language-profile"),
               ("PUT", "/learner/me/language-profile")]


@pytest.mark.parametrize("method,path", SELF_ROUTES)
@pytest.mark.parametrize("query", [f"user_id={USER_A}", f"user_id={USER_B}", "user_id=", f"user_id={USER_A}&user_id={USER_B}"])
def test_retired_v3_identity_query_is_rejected_before_service_even_if_matching(method, path, query):
    def forbidden_service():
        pytest.fail("Rejected identity must not reach persistence")
    app.dependency_overrides[get_jwt_verifier] = lambda: FakeVerifier(USER_A)
    app.dependency_overrides[get_v3_foundation_service] = forbidden_service
    app.dependency_overrides[get_learner_model_service] = forbidden_service
    response = TestClient(app).request(method, "/api/v1/v3" + path + "?" + query,
        headers=AUTH, json={"learning_language": "en", "support_language": "vi"})
    assert response.status_code == 422
    assert "identity comes from authentication" in response.json()["detail"]


@pytest.mark.parametrize("method,path", SELF_ROUTES)
def test_self_identity_query_does_not_bypass_auth(method, path):
    response = TestClient(app).request(method, "/api/v1/v3" + path + f"?user_id={USER_A}",
        json={"learning_language": "en", "support_language": "vi"})
    assert response.status_code == 401


def test_retired_identity_fields_are_absent_from_active_openapi_contracts():
    schema = app.openapi()
    for method, path in SELF_ROUTES:
        operation = schema["paths"]["/api/v1/v3" + path][method.lower()]
        assert not any(p["name"] == "user_id" for p in operation.get("parameters", []))
    ingest = schema["components"]["schemas"]["VideoIngestRequest"]
    assert "user_id" not in ingest["properties"] and ingest["additionalProperties"] is False


@pytest.mark.parametrize("owner", [USER_A, USER_B])
def test_privileged_ingestion_rejects_any_caller_identity_without_writing(owner):
    service, _ = make_ingestion_service()
    app.dependency_overrides[get_jwt_verifier] = lambda: IngestVerifier(allowed=True)
    app.dependency_overrides[get_content_ingestion_service] = lambda: service
    response = TestClient(app).post("/api/v1/v3/videos/ingest", headers=AUTH,
        json={"url": "https://youtu.be/yt-123", "user_id": str(owner)})
    assert response.status_code == 422 and not service.videos.rows


def test_trusted_ingestor_remains_authorized_without_caller_identity():
    service, _ = make_ingestion_service()
    app.dependency_overrides[get_jwt_verifier] = lambda: IngestVerifier(allowed=True)
    app.dependency_overrides[get_content_ingestion_service] = lambda: service
    response = TestClient(app).post("/api/v1/v3/videos/ingest", headers=AUTH,
        json={"url": "https://youtube.com/watch?v=yt-123", "target_language": "en"})
    assert response.status_code == 200
    assert response.json()["video"]["external_video_id"] == "yt-123"

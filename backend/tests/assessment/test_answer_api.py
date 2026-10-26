"""The answer route: identity from the JWT, safe errors, and a result that leaks nothing."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.assessment import get_activity_answer_service
from app.bootstrap.wiring.identity import get_jwt_verifier
from app.main import app
from tests.assessment.answer_fakes import ACTIVITY_ID, USER_A, USER_B, AuthVerifier, make_answer_service

PATH = f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/answer"
AUTH = {"Authorization": "Bearer a.b.c"}


@pytest.fixture(autouse=True)
def clean_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def client_for(service, user=USER_A):
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(user)
    app.dependency_overrides[get_activity_answer_service] = lambda: service
    return TestClient(app)


def body(**overrides):
    return {"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}, **overrides}


def test_the_route_is_registered_and_the_old_ones_are_gone():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/session-activities/{session_activity_id}/answer" in paths
    assert not [path for path in paths if path.endswith("/attempts") or path.endswith("/assess")]


def test_it_requires_authentication():
    assert TestClient(app).post(PATH, json=body()).status_code == 401


def test_a_correct_answer_returns_only_the_learner_facing_result():
    service, parts = make_answer_service()

    response = client_for(service).post(PATH + f"?user_id={USER_B}&score=0", headers=AUTH, json=body())

    assert response.status_code == 200
    assert response.json() == {"outcome": "correct", "correct": True, "score": 1.0, "feedback_text": "Correct."}
    assert next(iter(parts.attempts.attempts.values())).user_id == USER_A  # identity comes from the JWT only
    text = str(response.json())
    for hidden in ("correct_option", "expected", "evidence", "mastery", "attempt_id", "review"):
        assert hidden not in text


def test_a_wrong_answer_says_so_without_revealing_the_key():
    service, _ = make_answer_service()

    response = client_for(service).post(PATH, headers=AUTH, json=body(raw_response={"selected_option": 2}))

    assert response.status_code == 200
    assert response.json() == {"outcome": "incorrect", "correct": False, "score": 0.0, "feedback_text": "Not quite."}


def test_the_same_submission_returns_the_same_result():
    service, parts = make_answer_service()
    request = body()
    client = client_for(service)

    first = client.post(PATH, headers=AUTH, json=request)
    second = client.post(PATH, headers=AUTH, json=request)

    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    assert len(parts.attempts.attempts) == 1 and len(parts.review_events.events) == 1


@pytest.mark.parametrize("extra", [{"user_id": str(USER_B)}, {"score": 1}, {"outcome": "correct"}, {"rating": 4}])
def test_client_authority_fields_in_the_body_are_rejected(extra):
    service, parts = make_answer_service()

    assert client_for(service).post(PATH, headers=AUTH, json=body(**extra)).status_code == 422
    assert parts.attempts.payloads == []


def test_a_malformed_response_is_a_422_without_an_answer_side_channel():
    service, _ = make_answer_service()

    response = client_for(service).post(
        PATH, headers=AUTH, json=body(raw_response={"selected_option": 99, "expected_answer": "hacked"}))

    assert response.status_code == 422 and response.json()["detail"] == "malformed_raw_response"
    assert "hacked" not in str(response.json())


def test_another_learners_activity_is_not_found():
    service, _ = make_answer_service()

    response = client_for(service, user=USER_B).post(PATH, headers=AUTH, json=body())

    assert response.status_code == 404 and response.json()["detail"] == "activity_not_found"


def test_a_second_answer_is_a_409_and_a_closed_question_is_a_409():
    service, parts = make_answer_service()
    client = client_for(service)
    assert client.post(PATH, headers=AUTH, json=body()).status_code == 200

    again = client.post(PATH, headers=AUTH, json=body(raw_response={"selected_option": 1}))
    assert again.status_code == 409 and again.json()["detail"] == "activity_answered"

    other, other_parts = make_answer_service()
    other_parts.activities.set_status(ACTIVITY_ID, "skipped")
    closed = client_for(other).post(PATH, headers=AUTH, json=body())
    assert closed.status_code == 409 and closed.json()["detail"] == "activity_closed"


def test_the_same_key_with_another_answer_is_a_409_conflict():
    service, _ = make_answer_service()
    request = body()
    client = client_for(service)
    client.post(PATH, headers=AUTH, json=request)

    response = client.post(PATH, headers=AUTH, json={**request, "raw_response": {"selected_option": 3}})

    assert response.status_code == 409 and response.json()["detail"] == "submission_conflict"


def test_a_persistence_failure_is_a_503_and_nothing_is_stored():
    service, parts = make_answer_service(fail_before_commit=True)

    response = client_for(service).post(PATH, headers=AUTH, json=body())

    assert response.status_code == 503 and response.json()["detail"] == "attempt_persistence_unavailable"
    assert parts.attempts.attempts == {}


def test_watch_and_notice_are_a_422():
    from app.kernel.activity_types import ActivityType
    from tests.assessment.answer_fakes import mcq_activity
    service, _ = make_answer_service(activity=mcq_activity(activity_type=ActivityType.WATCH))

    response = client_for(service).post(PATH, headers=AUTH, json=body(raw_response={}))

    assert response.status_code == 422 and response.json()["detail"] == "unsupported_activity_type"

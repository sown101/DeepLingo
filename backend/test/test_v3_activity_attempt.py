from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.assessment import get_activity_attempt_service
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.learning.application.views import (
    ActivityExecution,
    ActivityExecutionResult,
    ClozeExecution,
    DictationExecution,
    MCQExecution,
    NoticeExecution,
    WatchExecution,
)
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Attempt
from app.modules.assessment.application.attempts import ActivityAttemptError, ActivityAttemptService
from app.modules.learning.application.execution import ActivityExecutionError
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
LO_ID = UUID("66666666-6666-6666-6666-666666666666")
SEGMENT_ID = UUID("88888888-8888-8888-8888-888888888888")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def execution_payload(activity_type: ActivityType):
    if activity_type == ActivityType.WATCH:
        return WatchExecution(
            video_id=uuid4(),
            transcript_segment_id=SEGMENT_ID,
            start_ms=1000,
            end_ms=3000,
            transcript_text="I kept putting it off.",
        )
    if activity_type == ActivityType.NOTICE:
        return NoticeExecution(
            evidence_text="I kept putting it off.",
            concept_display={"canonical_text": "put something off"},
        )
    if activity_type == ActivityType.DICTATION:
        return DictationExecution(
            audio={
                "kind": "source_media_window",
                "provider": "youtube",
                "external_video_id": "yt-123",
                "start_ms": 1000,
                "end_ms": 3000,
            },
            start_ms=1000,
            end_ms=3000,
        )
    if activity_type == ActivityType.MCQ:
        return MCQExecution(question="What does it mean?", options=["delay", "finish", "lose", "repeat"])
    if activity_type == ActivityType.CLOZE:
        return ClozeExecution(cloze_text="I kept ______ it off.")
    return MCQExecution(question="Unsupported placeholder", options=["a", "b", "c", "d"])


class FakeExecutionService:
    def __init__(self, *, activity_type=ActivityType.MCQ, owner=USER_A, fail: str | None = None):
        self.activity_type = activity_type
        self.owner = owner
        self.fail = fail
        self.calls = 0

    def get_execution(self, current_user_arg, session_activity_id):
        self.calls += 1
        if self.fail:
            raise ActivityExecutionError(self.fail)
        if current_user_arg.id != self.owner:
            raise ActivityExecutionError("activity_not_found")
        if session_activity_id != ACTIVITY_ID:
            raise ActivityExecutionError("activity_not_found")
        return ActivityExecutionResult(
            status="ready",
            activity=ActivityExecution(
                session_activity_id=session_activity_id,
                activity_type=self.activity_type,
                learning_object_id=LO_ID,
                language_code="en",
                execution=execution_payload(self.activity_type),
            ),
        )


class FakeAttempts:
    def __init__(self):
        self.rows: list[Attempt] = []
        self.insert_calls = 0
        self.upsert_calls = 0

    def create_or_reconcile_attempt(self, data):
        from app.modules.assessment.application.ports import AttemptReconciliationConflict
        for row in self.rows:
            if str(row.user_id) == data["user_id"] and str(row.submission_id) == data["submission_id"]:
                if str(row.activity_id) != data["activity_id"] or row.response_payload != data["response_payload"]:
                    raise AttemptReconciliationConflict("submission_conflict")
                return row, False
        latest = self.get_latest_for_activity_user(activity_id=UUID(data["activity_id"]), user_id=UUID(data["user_id"]))
        return self.insert_for_user({**data, "attempt_number": latest.attempt_number + 1 if latest else 1}), True

    def get_latest_for_activity_user(self, *, activity_id, user_id):
        matches = [
            row for row in self.rows if row.activity_id == activity_id and row.user_id == user_id
        ]
        return max(matches, key=lambda row: row.attempt_number) if matches else None

    def insert_for_user(self, data):
        self.insert_calls += 1
        row = Attempt(id=uuid4(), **data)
        self.rows.append(row)
        return row

    def upsert_for_user(self, data):
        self.upsert_calls += 1
        raise AssertionError("5G-7 must append attempts with insert, not upsert")


def make_service(*, activity_type=ActivityType.MCQ, owner=USER_A, fail: str | None = None):
    attempts = FakeAttempts()
    execution_service = FakeExecutionService(activity_type=activity_type, owner=owner, fail=fail)
    return ActivityAttemptService(execution_service=execution_service, attempts=attempts), attempts, execution_service


def submit(service, *, response=None, user_id=USER_A):
    return service.submit_attempt(
        current_user(user_id),
        ACTIVITY_ID,
        AttemptSubmission(submission_id=uuid4(), raw_response={"selected_option": 0} if response is None else response),
    )


def result_text(result) -> str:
    return str(result.model_dump(mode="json"))


def assert_no_answer_leakage(result) -> None:
    body = result_text(result)
    for forbidden in [
        "expected_answer",
        "expected_response",
        "correct_option",
        "assessment",
        "score",
        "evidence",
        "mastery",
        "validator",
        "materialization",
        "provenance",
        "raw_ai_diagnostics",
        "model",
    ]:
        assert forbidden not in body


def test_submission_model_rejects_client_authority_fields_and_bad_timing():
    with pytest.raises(ValidationError):
        AttemptSubmission.model_validate({"raw_response": {}, "user_id": str(USER_B)})
    with pytest.raises(ValidationError):
        AttemptSubmission.model_validate({"raw_response": {}, "concept_id": str(uuid4())})
    with pytest.raises(ValidationError):
        AttemptSubmission.model_validate({"raw_response": {}, "score": 1})
    with pytest.raises(ValidationError):
        AttemptSubmission.model_validate({"raw_response": {}, "duration_ms": -1})
    with pytest.raises(ValidationError):
        AttemptSubmission(
            submission_id=uuid4(), raw_response={},
            started_at=datetime.now(UTC),
            submitted_at=datetime.now(UTC) - timedelta(seconds=1),
        )


def test_valid_mcq_attempt_is_persisted_without_assessment_or_answer_leakage():
    service, attempts, execution = make_service(activity_type=ActivityType.MCQ)

    result = submit(service, response={"selected_option": 1})

    assert result.status.value == "submitted"
    assert result.attempt.session_activity_id == ACTIVITY_ID
    assert result.attempt.activity_type == ActivityType.MCQ
    assert result.attempt.attempt_number == 1
    assert attempts.rows[0].response_payload == {"selected_option": 1}
    assert attempts.rows[0].user_id == USER_A
    assert attempts.rows[0].activity_id == ACTIVITY_ID
    assert attempts.insert_calls == 1
    assert attempts.upsert_calls == 0
    assert execution.calls == 1
    assert result.metadata["append_only"] is True
    assert_no_answer_leakage(result)


def test_malformed_mcq_response_is_rejected_before_persistence():
    service, attempts, _ = make_service(activity_type=ActivityType.MCQ)

    for raw_response in [{"selected_option": "0"}, {"selected_option": 5}, {"selected_option": True}, {}]:
        with pytest.raises(ActivityAttemptError):
            submit(service, response=raw_response)

    assert attempts.rows == []


@pytest.mark.parametrize("activity_type", [ActivityType.CLOZE, ActivityType.DICTATION])
def test_text_activity_attempts_validate_shape_only(activity_type):
    service, attempts, _ = make_service(activity_type=activity_type)

    result = submit(service, response={"text": "learner typed this"})

    assert result.attempt.activity_type == activity_type
    assert attempts.rows[0].response_payload == {"text": "learner typed this"}

    with pytest.raises(ActivityAttemptError):
        submit(service, response={"text": "   "})


def test_watch_and_notice_attempts_accept_raw_execution_telemetry_without_scoring():
    watch_service, watch_attempts, _ = make_service(activity_type=ActivityType.WATCH)
    notice_service, notice_attempts, _ = make_service(activity_type=ActivityType.NOTICE)

    watch = submit(watch_service, response={"exposure": {"watched_ms": 1800}, "playback_events": []})
    notice = submit(notice_service, response={"noticed": True, "note": "I saw it in context"})

    assert watch.attempt.activity_type == ActivityType.WATCH
    assert notice.attempt.activity_type == ActivityType.NOTICE
    assert watch_attempts.rows[0].response_payload["exposure"]["watched_ms"] == 1800
    assert notice_attempts.rows[0].response_payload["noticed"] is True


def test_raw_response_assessment_fields_are_rejected():
    service, attempts, _ = make_service(activity_type=ActivityType.DICTATION)

    for forbidden in [
        "user_id",
        "session_id",
        "concept_id",
        "learning_object_id",
        "language_code",
        "activity_type",
        "score",
        "correctness",
        "assessment",
        "evidence",
        "mastery",
        "expected_answer",
    ]:
        with pytest.raises(ActivityAttemptError):
            submit(service, response={"text": "answer", forbidden: "client-owned"})

    assert attempts.rows == []


def test_client_metadata_cannot_carry_authoritative_fields():
    service, attempts, _ = make_service(activity_type=ActivityType.MCQ)

    with pytest.raises(ActivityAttemptError):
        service.submit_attempt(
            current_user(USER_A),
            ACTIVITY_ID,
            AttemptSubmission(
                submission_id=uuid4(), raw_response={"selected_option": 0},
                client_metadata={"user_id": str(USER_B), "expected_answer": "hacked"},
            ),
        )

    assert attempts.rows == []


def test_cross_user_and_unmaterialized_activity_are_rejected_without_write():
    service, attempts, _ = make_service(activity_type=ActivityType.MCQ, owner=USER_B)

    with pytest.raises(ActivityAttemptError):
        submit(service, user_id=USER_A)
    assert attempts.rows == []

    service, attempts, _ = make_service(fail="activity_not_materialized")
    with pytest.raises(ActivityAttemptError) as exc:
        submit(service)
    assert str(exc.value) == "activity_not_materialized"
    assert attempts.rows == []


def test_unsupported_activity_type_is_rejected_without_write():
    service, attempts, _ = make_service(fail="unsupported_activity_type")

    with pytest.raises(ActivityAttemptError) as exc:
        submit(service)

    assert str(exc.value) == "unsupported_activity_type"
    assert attempts.rows == []


def test_attempts_are_append_only_and_repeated_payloads_create_new_rows():
    service, attempts, _ = make_service(activity_type=ActivityType.MCQ)

    first = submit(service, response={"selected_option": 0})
    second = submit(service, response={"selected_option": 0})

    assert first.attempt.attempt_id != second.attempt.attempt_id
    assert first.attempt.attempt_number == 1
    assert second.attempt.attempt_number == 2
    assert len(attempts.rows) == 2
    assert attempts.rows[0].response_payload == {"selected_option": 0}
    assert attempts.rows[1].response_payload == {"selected_option": 0}


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointAttemptService:
    def __init__(self, service):
        self.service = service
        self.last_user = None
        self.last_activity_id = None

    def submit_attempt(self, current_user_arg, session_activity_id, submission):
        self.last_user = current_user_arg
        self.last_activity_id = session_activity_id
        return self.service.submit_attempt(current_user_arg, session_activity_id, submission)


def test_attempt_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts",
        json={"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_attempt_endpoint_uses_current_user_ignores_query_overrides_and_leaks_no_answers():
    app.dependency_overrides.clear()
    service, _, _ = make_service(activity_type=ActivityType.MCQ)
    fake = FakeEndpointAttemptService(service)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_attempt_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts?user_id={USER_B}&language_code=ja&score=1&expected_answer=hacked",
        json={"submission_id": str(uuid4()), "raw_response": {"selected_option": 2}, "client_metadata": {"device": "test"}},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert fake.last_activity_id == ACTIVITY_ID
    body = response.json()
    assert body["status"] == "submitted"
    assert body["attempt"]["session_activity_id"] == str(ACTIVITY_ID)
    body_text = str(body)
    for forbidden in ["hacked", "expected_answer", "correct_option", "score", "assessment", "evidence", "mastery"]:
        assert forbidden not in body_text
    app.dependency_overrides.clear()


def test_attempt_endpoint_rejects_client_body_identity_override():
    app.dependency_overrides.clear()
    service, _, _ = make_service(activity_type=ActivityType.MCQ)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_attempt_service] = lambda: FakeEndpointAttemptService(service)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts",
        json={"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}, "user_id": str(USER_B)},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    app.dependency_overrides.clear()


def test_attempt_endpoint_surfaces_malformed_response_without_answer_side_channel():
    app.dependency_overrides.clear()
    service, _, _ = make_service(activity_type=ActivityType.MCQ)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_attempt_service] = lambda: FakeEndpointAttemptService(service)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts",
        json={"submission_id": str(uuid4()), "raw_response": {"selected_option": 99, "expected_answer": "hacked"}},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "malformed_raw_response"
    assert "hacked" not in str(response.json())
    app.dependency_overrides.clear()


def test_attempt_endpoint_uses_not_found_semantics_for_cross_user_activity():
    app.dependency_overrides.clear()
    service, _, _ = make_service(activity_type=ActivityType.MCQ, owner=USER_B)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_activity_attempt_service] = lambda: FakeEndpointAttemptService(service)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts",
        json={"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "activity_not_found"
    app.dependency_overrides.clear()


def test_activity_attempt_route_is_registered():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/session-activities/{session_activity_id}/attempts" in paths


def test_activity_attempt_source_write_path_and_separation_audit():
    service_source = Path("app/modules/assessment/application/attempts.py").read_text()
    router_source = Path("app/modules/assessment/api/routes.py").read_text()
    repo_source = Path("app/modules/assessment/infrastructure/attempts.py").read_text()
    route_block = router_source.split("def submit_activity_attempt(")[1].split("@router.post")[0]

    assert "create_or_reconcile_attempt" in service_source
    assert "upsert_for_user" not in service_source
    assert 'rpc("create_or_reconcile_attempt"' in repo_source
    assert ".upsert(" not in repo_source
    assert ".upsert" not in route_block
    for forbidden in [
        "AssessmentService",
        "MasteryUpdater",
        "SkillAggregator",
        "EvidenceSkillMapper",
        "ReviewScheduler",
        "FSRS",
        "ActivityGenerator",
        "ActivityValidationService",
    ]:
        assert forbidden not in service_source
        assert forbidden not in route_block
    for forbidden in ["public.", ".schema(\"public\")", "legacy", "saved_words", "flashcards", "review_states"]:
        assert forbidden not in service_source

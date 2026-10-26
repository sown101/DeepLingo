from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.assessment.application.attempts import ActivityAttemptError
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.assessment.application.ports import (
    AttemptActivityClosed,
    AttemptReconciliationConflict,
    AttemptOwnershipError,
)
from tests.assessment.test_attempt_submission import (
    make_service,
    current_user,
    ACTIVITY_ID,
    USER_A,
    USER_B,
    AuthVerifier,
)


def submit(service, key, response=None, user=USER_A):
    return service.submit_attempt(current_user(user), ACTIVITY_ID,
        AttemptSubmission(submission_id=key, raw_response=response or {"selected_option": 0}))


def test_submission_identity_is_required_not_generated_by_server_on_retry():
    with pytest.raises(ValidationError):
        AttemptSubmission(raw_response={"text": "answer"})


def test_mutable_repository_and_http_path_are_retired():
    from app.main import app
    from app.modules.assessment.infrastructure.attempts import AttemptRepository
    assert not hasattr(AttemptRepository, "upsert_for_user")
    assert not any(route.path == "/api/v1/v3/learner/me/attempts" for route in app.routes)


def test_first_submission_retry_and_different_key_are_distinct_logical_actions():
    service, rows, _ = make_service()
    key = uuid4()
    first, same, other = submit(service, key), submit(service, key), submit(service, uuid4())
    assert first.attempt.attempt_id == same.attempt.attempt_id != other.attempt.attempt_id
    assert first.metadata["created"] is True and same.metadata["created"] is False
    assert len(rows.rows) == 2
    assert [row.attempt_number for row in rows.rows] == [1, 2]


@pytest.mark.parametrize("response", [{"selected_option": 1}, {"selected_option": 0, "note": "different"}])
def test_conflicting_payload_never_overwrites_even_after_receipt(response):
    service, rows, _ = make_service()
    key = uuid4()
    first = submit(service, key)
    original = rows.rows[0].model_dump(mode="json")
    with pytest.raises(ActivityAttemptError, match="submission_conflict"):
        submit(service, key, response)
    assert len(rows.rows) == 1 and rows.rows[0].model_dump(mode="json") == original
    assert submit(service, key).attempt.attempt_id == first.attempt.attempt_id


def test_reconciliation_keeps_first_observation_metadata_and_timing():
    service, rows, _ = make_service()
    key = uuid4()
    submit(service, key)
    old = rows.rows[0].model_dump(mode="json")
    service.submit_attempt(current_user(), ACTIVITY_ID, AttemptSubmission(submission_id=key,
        raw_response={"selected_option": 0}, duration_ms=999, client_metadata={"device": "retry"}))
    assert rows.rows[0].model_dump(mode="json") == old


def test_foreign_learner_cannot_reconcile_or_discover_existing_key():
    service, rows, _ = make_service()
    key = uuid4()
    submit(service, key)
    with pytest.raises(ActivityAttemptError, match="activity_not_found"):
        submit(service, key, user=USER_B)
    assert len(rows.rows) == 1


def test_exact_text_is_preserved_not_assessment_normalized():
    from app.kernel.activity_types import ActivityType
    service, rows, _ = make_service(activity_type=ActivityType.CLOZE)
    key = uuid4()
    submit(service, key, {"text": " Put  IT off "})
    with pytest.raises(ActivityAttemptError, match="submission_conflict"):
        submit(service, key, {"text": "put it off"})
    assert rows.rows[0].response_payload == {"text": " Put  IT off "}


def test_owned_second_activity_cannot_rebind_existing_key():
    service, rows, execution = make_service()
    key, other = uuid4(), uuid4()
    first = submit(service, key)
    original_get = execution.get_execution
    def owned_execution(user, activity_id):
        result = original_get(user, ACTIVITY_ID)
        return result.model_copy(update={"activity": result.activity.model_copy(update={"session_activity_id": activity_id})})
    execution.get_execution = owned_execution
    with pytest.raises(ActivityAttemptError, match="submission_conflict"):
        service.submit_attempt(current_user(), other, AttemptSubmission(submission_id=key, raw_response={"selected_option": 0}))
    assert len(rows.rows) == 1 and rows.rows[0].activity_id == ACTIVITY_ID
    assert submit(service, key).attempt.attempt_id == first.attempt.attempt_id


def test_object_key_order_does_not_change_transport_identity():
    service, rows, _ = make_service()
    key = uuid4()
    first = submit(service, key, {"selected_option": 0, "note": {"a": 1, "b": 2}})
    retry = submit(service, key, {"note": {"b": 2, "a": 1}, "selected_option": 0})
    assert first.attempt.attempt_id == retry.attempt.attempt_id and len(rows.rows) == 1


def test_http_identity_conflict_and_receipt_loss_reconciliation():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.assessment import get_activity_attempt_service
    service, rows, _ = make_service()
    old = dict(app.dependency_overrides)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier()
    app.dependency_overrides[get_activity_attempt_service] = lambda: service
    try:
        client = TestClient(app)
        url = f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts"
        auth = {"Authorization": "Bearer a.b.c"}
        body = {"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}}
        assert client.post(url, json=body).status_code == 401
        assert client.post(url, headers=auth, json={"raw_response": {"selected_option": 0}}).status_code == 422
        lost = client.post(url, headers=auth, json=body)
        restored = TestClient(app).post(url, headers=auth, json=body)
        assert lost.status_code == restored.status_code == 200
        assert lost.json()["attempt"] == restored.json()["attempt"]
        assert len(rows.rows) == 1
        conflict = client.post(url, headers=auth, json={**body, "raw_response": {"selected_option": 1}})
        assert conflict.status_code == 409 and conflict.json() == {"detail": "submission_conflict"}
        for field in ["user_id", "activity_id", "attempt_number", "score", "review_mode", "fsrs"]:
            assert client.post(url, headers=auth, json={**body, field: "forged"}).status_code == 422
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)


@pytest.mark.parametrize("message,error", [("submission_conflict", AttemptReconciliationConflict),
                                           ("activity_not_found", AttemptOwnershipError),
                                           ("activity_closed", AttemptActivityClosed)])
def test_repository_classifies_only_safe_db_errors(message, error):
    class DbError(Exception):
        pass
    exc = DbError()
    exc.message = message
    class Client:
        def schema(self, schema): return self
        def rpc(self, name, params):
            assert name == "create_or_reconcile_attempt"
            assert "p_user_id" in params and "p_submission_id" in params
            return self
        def execute(self): raise exc
    with pytest.raises(error, match=message):
        AttemptRepository(Client()).create_or_reconcile_attempt({"user_id": str(USER_A),
            "activity_id": str(ACTIVITY_ID), "submission_id": str(uuid4()), "response_payload": {"text": "x"}})


def test_migration_uses_db_identity_immutable_trigger_and_short_owned_rpc():
    sql = Path("supabase/migrations/20260927145417_immutable_attempt_submission_v6b1c.sql").read_text()
    for gate in ["unique (user_id, submission_id)", "attempt_immutable", "submission_id_required",
                 "for update of a", "security invoker", "from public, anon, authenticated", "to service_role",
                 "on conflict (user_id, submission_id) do nothing"]:
        assert gate in sql
    assert "do update" not in sql.lower()
    assert "update v3.attempts" not in sql.lower()  # No historical rewrite/backfill.


def test_reconciliation_does_not_duplicate_existing_assessment_application():
    from tests.assessment.test_application_transaction import make_hardened_service
    from app.modules.assessment.domain.models import Attempt
    service, parts = make_hardened_service()
    attempt = Attempt(id=uuid4(), user_id=USER_A, activity_id=ACTIVITY_ID,
        submission_id=uuid4(), response_payload={"selected_option": "delay"})
    parts["attempts"].rows[attempt.id] = attempt
    first = service.assess_attempt(current_user(), attempt.id)
    again = service.assess_attempt(current_user(), attempt.id)
    assert first.assessment.id == again.assessment.id
    assert len(parts["assessments"].rows) == 1
    assert len(parts["applications"].rows) == 1
    assert len(parts["review_events"].events) == 1


@pytest.mark.parametrize("field", ["score", "rating", "is_correct", "evidence", "review_state", "fsrs", "expected_answer"])
def test_key_never_grants_raw_payload_authority(field):
    service, rows, _ = make_service()
    with pytest.raises(ActivityAttemptError, match="malformed_raw_response"):
        submit(service, uuid4(), {"selected_option": 0, field: 1})
    assert rows.rows == []


def test_persistence_failure_is_safe_and_retryable_not_a_success():
    service, _, _ = make_service()
    def unavailable(data):
        raise RuntimeError("private DB connection information")
    service.attempts.create_or_reconcile_attempt = unavailable
    with pytest.raises(ActivityAttemptError, match="^attempt_persistence_unavailable$"):
        submit(service, uuid4())


def test_invalid_cross_principal_receipt_is_never_returned():
    service, rows, _ = make_service()
    key = uuid4()
    submit(service, key)
    service.attempts.create_or_reconcile_attempt = lambda data: (rows.rows[0].model_copy(update={"user_id": USER_B}), False)
    with pytest.raises(ActivityAttemptError, match="attempt_persistence_unavailable"):
        submit(service, key)


def test_submission_reconciliation_then_assessment_is_not_double_evidence():
    from tests.assessment.test_application_transaction import make_hardened_service
    submitter, rows, _ = make_service()
    grader, parts = make_hardened_service()
    key = uuid4()
    receipt = submit(submitter, key)
    parts["attempts"].rows[receipt.attempt.attempt_id] = rows.rows[0]
    first = grader.assess_attempt(current_user(), receipt.attempt.attempt_id)
    original = rows.rows[0].model_dump(mode="json")
    with pytest.raises(ActivityAttemptError, match="submission_conflict"):
        submit(submitter, key, {"selected_option": 1})
    retry = submit(submitter, key)
    again = grader.assess_attempt(current_user(), retry.attempt.attempt_id)
    assert rows.rows[0].model_dump(mode="json") == original
    assert first.assessment.id == again.assessment.id
    assert len(rows.rows) == len(parts["assessments"].rows) == len(parts["applications"].rows) == 1
    assert len(parts["review_events"].events) == len(parts["review_states"].updates) == 1


# --- A25: an answer to a question closed before it was stored ----------------------------------

A25_MIGRATION = Path("supabase/migrations/20261020120000_attempt_activity_closed_a25.sql")


def _closed_rpc(data):
    raise AttemptActivityClosed("activity_closed")


def close_question(execution):
    """The question is now `skipped`: the real execution service still checks ownership first."""
    from app.modules.learning.contracts import ActivityClosedError
    original = execution.get_execution
    def closed(user, activity_id):
        original(user, activity_id)
        raise ActivityClosedError(execution.activity_type)
    execution.get_execution = closed


def test_a_question_closed_after_the_execution_check_takes_no_attempt():
    # The skip commits between the Python execution check and the RPC row lock.
    service, rows, _ = make_service()
    service.attempts.create_or_reconcile_attempt = _closed_rpc
    with pytest.raises(ActivityAttemptError, match="^activity_closed$"):
        submit(service, uuid4())
    assert rows.rows == []


def test_a_new_submission_on_a_closed_question_is_refused_without_any_write():
    service, rows, execution = make_service()
    close_question(execution)
    with pytest.raises(ActivityAttemptError, match="^activity_closed$"):
        submit(service, uuid4())
    assert rows.rows == [] and rows.insert_calls == 0


def test_a_stored_answer_is_still_its_receipt_after_the_question_closed():
    # Stored -> response lost -> question closed -> the same key and payload resend.
    service, rows, execution = make_service()
    key = uuid4()
    first = submit(service, key)
    close_question(execution)
    service.attempts.create_or_reconcile_attempt = lambda data: pytest.fail("a closed question is never written")
    again = submit(service, key, {"selected_option": 0})
    assert again.attempt == first.attempt
    assert again.metadata["created"] is False and len(rows.rows) == 1 and rows.insert_calls == 1


def test_a_different_answer_under_a_stored_key_on_a_closed_question_conflicts():
    service, rows, execution = make_service()
    key = uuid4()
    submit(service, key)
    original = rows.rows[0].model_dump(mode="json")
    close_question(execution)
    with pytest.raises(ActivityAttemptError, match="^submission_conflict$"):
        submit(service, key, {"selected_option": 1})
    assert len(rows.rows) == 1 and rows.rows[0].model_dump(mode="json") == original


def test_the_closed_question_reconcile_never_crosses_learners():
    service, rows, execution = make_service()
    key = uuid4()
    submit(service, key)
    close_question(execution)
    with pytest.raises(ActivityAttemptError, match="^activity_not_found$"):
        submit(service, key, user=USER_B)
    assert getattr(rows, "lookups", 0) == 0 and len(rows.rows) == 1


def test_another_learner_never_learns_that_a_question_is_closed():
    service, rows, _ = make_service()
    service.attempts.create_or_reconcile_attempt = _closed_rpc
    with pytest.raises(ActivityAttemptError, match="^activity_not_found$"):
        submit(service, uuid4(), user=USER_B)
    assert rows.rows == []


def _http_post(service, body):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.assessment import get_activity_attempt_service
    old = dict(app.dependency_overrides)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier()
    app.dependency_overrides[get_activity_attempt_service] = lambda: service
    try:
        return TestClient(app).post(f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/attempts",
                                    headers={"Authorization": "Bearer a.b.c"}, json=body)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)


@pytest.mark.parametrize("closed_at", ["execution", "rpc"])
def test_http_closed_question_is_409_activity_closed(closed_at):
    service, rows, execution = make_service()
    if closed_at == "execution":
        close_question(execution)
    else:
        service.attempts.create_or_reconcile_attempt = _closed_rpc
    response = _http_post(service, {"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}})
    assert response.status_code == 409 and response.json() == {"detail": "activity_closed"}
    assert rows.rows == []


def test_http_resend_of_a_stored_answer_on_a_closed_question_returns_the_same_attempt():
    service, rows, execution = make_service()
    body = {"submission_id": str(uuid4()), "raw_response": {"selected_option": 0}}
    stored = _http_post(service, body)
    close_question(execution)
    resent = _http_post(service, body)
    assert stored.status_code == resent.status_code == 200
    assert resent.json()["attempt"] == stored.json()["attempt"] and len(rows.rows) == 1
    conflict = _http_post(service, {**body, "raw_response": {"selected_option": 1}})
    assert conflict.status_code == 409 and conflict.json() == {"detail": "submission_conflict"}


def test_an_attempt_left_on_a_closed_question_is_never_assessed():
    from tests.assessment.test_application_transaction import create_attempt, make_hardened_service
    from app.modules.assessment.application.evidence_application import MasteryUpdateError
    from app.modules.assessment.api.routes import _assess_attempt_status_code
    service, parts = make_hardened_service()
    attempt = create_attempt(service)
    service.activities.row = service.activities.row.model_copy(update={"status": "skipped"})
    with pytest.raises(MasteryUpdateError, match="^activity_closed$"):
        service.assess_attempt(current_user(), attempt.id)
    assert not parts["assessments"].rows
    assert parts["review_events"].events == [] and parts["applications"].rows == {}
    assert _assess_attempt_status_code("activity_closed") == 409
    with pytest.raises(MasteryUpdateError, match="not found"):
        service.assess_attempt(current_user(USER_B), attempt.id)



def test_the_repository_key_lookup_is_an_owner_scoped_read():
    calls = []
    class Query:
        def select(self, cols): calls.append(("select", cols)); return self
        def eq(self, col, value): calls.append(("eq", col, value)); return self
        def limit(self, n): return self
        def execute(self): return type("R", (), {"data": []})()
    class Client:
        def schema(self, schema): return self
        def table(self, name): assert name == "attempts"; return Query()
        def rpc(self, *args): raise AssertionError("no RPC for a lookup")
    key = uuid4()
    assert AttemptRepository(Client()).get_by_submission_for_user(user_id=USER_A, submission_id=key) is None
    assert ("eq", "user_id", str(USER_A)) in calls and ("eq", "submission_id", str(key)) in calls

def test_a25_migration_checks_the_locked_status_only_for_a_new_attempt():
    sql = A25_MIGRATION.read_text(encoding="utf-8")
    body = sql[sql.index("create or replace function v3.create_or_reconcile_attempt("):sql.index("$$;")]
    lock = body.index("for update of a")
    owner = body.index("message = 'activity_not_found'")
    key = body.index("where user_id = p_user_id and submission_id = p_submission_id")
    closed = body.index("message = 'activity_closed'")
    insert = body.index("insert into v3.attempts")
    # Ownership under the row lock, then an existing key reconciles, and only a new Attempt needs `active`.
    assert lock < owner < key < closed < insert
    assert "where a.id = p_activity_id and s.user_id = p_user_id" in body
    assert "if v_status is distinct from 'active'::v3.activity_status then" in body
    assert body.count("message = 'activity_closed'") == 1 and "errcode = '55000'" in body
    assert "on conflict (user_id, submission_id) do nothing" in body
    assert "message = 'submission_conflict'" in body
    assert "security invoker" in body and "set search_path = ''" in body
    signature = "v3.create_or_reconcile_attempt(uuid, uuid, uuid, jsonb, timestamptz, timestamptz, integer, jsonb)"
    assert f"revoke all on function {signature}\n  from public, anon, authenticated;" in sql
    assert f"grant execute on function {signature}\n  to service_role;" in sql
    lowered = sql.lower()
    assert "update v3.attempts" not in lowered and "do update" not in lowered
    assert "update v3.session_activities" not in lowered and "review_states" not in lowered
    assert "to authenticated" not in lowered and "to anon" not in lowered

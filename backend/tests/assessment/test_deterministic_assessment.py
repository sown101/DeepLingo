from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.assessment import get_mastery_evidence_service
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Assessment, Attempt
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.content.domain.catalog import TranscriptSegment
from app.modules.assessment.application.deterministic import (
    DeterministicAssessmentError,
    DeterministicAssessmentService,
)
from app.modules.assessment.application.evidence_application import MasteryUpdateError
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_A = UUID("33333333-3333-3333-3333-333333333333")
SESSION_B = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
ATTEMPT_ID = UUID("66666666-6666-6666-6666-666666666666")
ASSESSMENT_ID = UUID("77777777-7777-7777-7777-777777777777")
CONCEPT_ID = UUID("88888888-8888-8888-8888-888888888888")
LEARNING_OBJECT_ID = UUID("99999999-9999-9999-9999-999999999999")
SEGMENT_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
TRANSCRIPT_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def make_activity(activity_type=ActivityType.MCQ, *, session_id=SESSION_A, expected=None):
    expected_payload = expected
    if expected_payload is None and activity_type == ActivityType.MCQ:
        expected_payload = {"correct_option": 1}
    if expected_payload is None and activity_type == ActivityType.CLOZE:
        expected_payload = {"answer": "Put it off"}
    if expected_payload is None and activity_type == ActivityType.DICTATION:
        expected_payload = {"text": "I kept putting it off."}
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=session_id,
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=activity_type,
        position=1,
        prompt_payload={"activity_kind": activity_type.value},
        expected_response_payload=expected_payload,
        status="active",
    )


def make_attempt(response=None, *, user_id=USER_A):
    return Attempt(
        id=ATTEMPT_ID,
        activity_id=ACTIVITY_ID,
        user_id=user_id,
        attempt_number=1,
        response_payload=response or {"selected_option": 1},
    )


class FakeAttempts:
    def __init__(self, row=None):
        self.row = row or make_attempt()
        self.upserts = 0
        self.inserts = 0

    def get_for_user(self, *, attempt_id, user_id):
        if self.row and self.row.id == attempt_id and self.row.user_id == user_id:
            return self.row
        return None

    def upsert_for_user(self, data):
        self.upserts += 1
        raise AssertionError("Deterministic assessment must not mutate Attempt")

    def insert_for_user(self, data):
        self.inserts += 1
        raise AssertionError("Deterministic assessment must not create Attempt")


class FakeAssessments:
    def __init__(self, existing=None):
        self.rows = {}
        if existing is not None:
            self.rows[existing.attempt_id] = existing
        self.inserts = 0

    def get_first_for_attempt(self, attempt_id):
        return self.rows.get(attempt_id)

    def insert(self, data):
        self.inserts += 1
        row = Assessment(**data)
        self.rows[row.attempt_id] = row
        return row

    def insert_authoritative_for_attempt(self, data):
        from app.modules.assessment.application.ports import AuthoritativeAssessmentWrite

        attempt_id = UUID(str(data["attempt_id"]))
        existing = self.rows.get(attempt_id)
        if existing:
            return AuthoritativeAssessmentWrite(assessment=existing, created=False)
        return AuthoritativeAssessmentWrite(assessment=self.insert(data), created=True)


class FakeSessions:
    def __init__(self):
        self.rows = {
            SESSION_A: LearningSession(id=SESSION_A, user_id=USER_A, language_code="en", type="practice"),
            SESSION_B: LearningSession(id=SESSION_B, user_id=USER_B, language_code="en", type="practice"),
        }
        self.upserts = 0

    def get_for_user(self, *, session_id, user_id):
        row = self.rows.get(session_id)
        return row if row and row.user_id == user_id else None

    def create_for_user(self, data):
        self.upserts += 1
        raise AssertionError("Deterministic assessment must not write LearningSession")


class FakeActivities:
    def __init__(self, row=None):
        self.row = row or make_activity()
        self.updates = 0

    def get_by_id(self, activity_id):
        return self.row if self.row and self.row.id == activity_id else None

    def update_materialized_payload(self, *args, **kwargs):
        self.updates += 1
        raise AssertionError("Deterministic assessment must not mutate SessionActivity")


class FakeLearningObjects:
    def __init__(self, row=None):
        self.row = row or LearningObject(
            id=LEARNING_OBJECT_ID,
            concept_id=CONCEPT_ID,
            video_id=uuid4(),
            transcript_segment_id=SEGMENT_ID,
            evidence_text="I kept putting it off.",
            start_ms=1000,
            end_ms=3000,
        )
        self.updates = 0

    def get_by_id(self, learning_object_id):
        return self.row if self.row and self.row.id == learning_object_id else None

    def update_enrichment(self, *args, **kwargs):
        self.updates += 1
        raise AssertionError("Deterministic assessment must not mutate LearningObject")


class FakeConcepts:
    def __init__(self):
        self.row = Concept(
            id=CONCEPT_ID,
            language_code="en",
            type=ConceptType.PHRASAL_VERB,
            canonical_text="put something off",
            normalized_text="put something off",
            sense_key="to delay doing something",
        )

    def get_by_id(self, concept_id):
        return self.row if self.row and self.row.id == concept_id else None


class FakeSegments:
    def __init__(self):
        self.row = TranscriptSegment(
            id=SEGMENT_ID,
            transcript_id=TRANSCRIPT_ID,
            sequence_number=1,
            start_ms=1000,
            end_ms=3000,
            text="I kept putting it off.",
        )

    def get_by_id(self, segment_id):
        return self.row if self.row and self.row.id == segment_id else None


def make_service(*, activity=None, attempt=None, existing_assessment=None):
    parts = {
        "attempts": FakeAttempts(attempt),
        "assessments": FakeAssessments(existing_assessment),
        "sessions": FakeSessions(),
        "activities": FakeActivities(activity),
        "learning_objects": FakeLearningObjects(),
        "concepts": FakeConcepts(),
        "transcript_segments": FakeSegments(),
    }
    return DeterministicAssessmentService(**parts), parts


def assess(service):
    return service.assess_attempt(current_user(USER_A), ATTEMPT_ID)


def assert_no_answer_leak(result):
    body = str(result.model_dump(mode="json", exclude_none=True))
    for forbidden in [
        "expected_answer",
        "expected_response_payload",
        "correct_option_text",
        "raw_ai_diagnostics",
        "materialization",
        "prompt_version",
        "model",
    ]:
        assert forbidden not in body


def test_mcq_correct_and_wrong_scores_are_server_derived():
    correct_service, correct_parts = make_service()
    wrong_service, wrong_parts = make_service(attempt=make_attempt({"selected_option": 0, "score": 1, "correct": True}))

    correct = assess(correct_service)
    wrong = assess(wrong_service)

    assert correct.status == "created"
    assert correct.assessment.overall_score == 1
    assert correct.assessment.feedback["assessment"]["correct"] is True
    assert wrong.assessment.overall_score == 0
    assert wrong.assessment.feedback["assessment"]["correct"] is False
    assert wrong.attempt.response_payload == {"selected_option": 0}
    assert correct_parts["assessments"].inserts == 1
    assert wrong_parts["assessments"].inserts == 1
    assert correct.mastery is None
    assert wrong.mastery is None
    assert_no_answer_leak(wrong)


def test_cloze_normalization_is_nfkc_casefold_trim_and_whitespace_only():
    activity = make_activity(ActivityType.CLOZE)
    service, _ = make_service(activity=activity, attempt=make_attempt({"text": "  ｐｕｔ   IT  off  "}))
    wrong_service, _ = make_service(activity=activity, attempt=make_attempt({"text": "postpone it"}))

    result = assess(service)
    wrong = assess(wrong_service)

    assert result.assessment.overall_score == 1
    assert result.assessment.feedback["assessment"]["metadata"]["normalization"] == (
        "NFKC + strip + casefold + whitespace collapse"
    )
    assert wrong.assessment.overall_score == 0
    assert wrong.assessment.feedback["assessment"]["correct"] is False


def test_dictation_exact_normalized_match_without_speech_or_similarity_scoring():
    activity = make_activity(ActivityType.DICTATION)
    service, _ = make_service(activity=activity, attempt=make_attempt({"text": " i  kept putting it off. "}))
    wrong_service, _ = make_service(activity=activity, attempt=make_attempt({"text": "I delayed it."}))

    result = assess(service)
    wrong = assess(wrong_service)

    assert result.assessment.overall_score == 1
    assert result.evidence[0].dimension.value == "listening"
    assert wrong.assessment.overall_score == 0
    assert "speech" not in str(result.model_dump(mode="json")).casefold()


@pytest.mark.parametrize(
    "activity_type",
    [ActivityType.WATCH, ActivityType.NOTICE, ActivityType.SPEAKING, ActivityType.SHADOWING, ActivityType.ROLEPLAY],
)
def test_no_evidence_and_unsupported_types_do_not_create_assessment(activity_type):
    activity = make_activity(activity_type, expected={})
    service, parts = make_service(activity=activity, attempt=make_attempt({}))

    result = assess(service)

    assert result.status == "no_evidence"
    assert result.assessment is None
    assert result.evidence == []
    assert result.mastery is None
    assert parts["assessments"].inserts == 0


def test_attempt_ownership_and_activity_materialization_are_required():
    service, parts = make_service(attempt=make_attempt(user_id=USER_B))
    with pytest.raises(DeterministicAssessmentError):
        assess(service)
    assert parts["assessments"].inserts == 0

    unmaterialized = make_activity().model_copy(update={"status": "planned", "prompt_payload": {}})
    service, parts = make_service(activity=unmaterialized)
    with pytest.raises(DeterministicAssessmentError):
        assess(service)
    assert parts["assessments"].inserts == 0


def test_trusted_activity_learning_object_concept_and_segment_chain_is_verified():
    mismatched = make_activity().model_copy(update={"concept_id": uuid4()})
    service, _ = make_service(activity=mismatched)
    with pytest.raises(DeterministicAssessmentError):
        assess(service)

    service, parts = make_service()
    parts["learning_objects"].row = None
    with pytest.raises(DeterministicAssessmentError):
        assess(service)

    service, parts = make_service()
    parts["transcript_segments"].row = None
    with pytest.raises(DeterministicAssessmentError):
        assess(service)


def test_existing_assessment_is_reused_without_second_write_or_mastery_update():
    existing = Assessment(
        id=ASSESSMENT_ID,
        attempt_id=ATTEMPT_ID,
        assessor_type="deterministic",
        overall_score=1,
        feedback={"evidence": []},
    )
    service, parts = make_service(existing_assessment=existing)

    result = assess(service)

    assert result.status == "reused"
    assert result.assessment.id == ASSESSMENT_ID
    assert parts["assessments"].inserts == 0
    assert result.mastery is None
    assert result.skill_states == []


def test_attempt_is_immutable_during_assessment():
    attempt = make_attempt({"selected_option": 1})
    before = deepcopy(attempt)
    service, parts = make_service(attempt=attempt)

    result = assess(service)

    assert result.status == "created"
    assert parts["attempts"].row == before
    assert parts["attempts"].upserts == 0
    assert parts["attempts"].inserts == 0


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail:
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointService:
    def __init__(self, result=None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.last_user = None

    def assess_attempt(self, current_user_arg, attempt_id):
        self.last_user = current_user_arg
        if self.error:
            raise self.error
        return self.result


def test_assessment_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.post(f"/api/v1/v3/learner/me/attempts/{ATTEMPT_ID}/assess")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_assessment_endpoint_uses_jwt_identity_and_ignores_client_overrides():
    service, _ = make_service()
    result = assess(service)
    fake = FakeEndpointService(result=result)
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{ATTEMPT_ID}/assess?user_id={USER_B}&score=1&correct_option=0",
        json={"score": 1, "correct": True, "expected_answer": "hacked"},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert response.json() == {
        "status": "assessed",
        "outcome": "correct",
        "correct": True,
        "score": 1.0,
        "feedback_text": "Correct.",
    }
    assert "hacked" not in str(response.json())
    for internal in ["attempt", "assessment", "evidence", "mastery", "review_update", "review_schedule"]:
        assert internal not in response.json()
    app.dependency_overrides.clear()


def test_assessment_endpoint_returns_safe_not_found_for_cross_user_attempt():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: FakeEndpointService(
        error=MasteryUpdateError("Attempt not found for current user")
    )
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{ATTEMPT_ID}/assess",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_deterministic_assessment_source_write_path_and_legacy_audit():
    source = Path("app/modules/assessment/application/deterministic.py").read_text()
    router_source = Path("app/modules/assessment/api/routes.py").read_text()
    route_block = router_source.split("def assess_attempt(")[1]

    assert "self.assessments.insert_authoritative_for_attempt" in source
    assert "self.attempts." in source
    assert ".upsert" not in source
    assert ".update(" not in source
    assert ".delete(" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source
    assert "EvidenceSkillMapper" not in source
    assert "ActivityGenerator" not in source
    assert "ActivityValidationService" not in source
    assert ".insert(" not in route_block
    for forbidden in ["public.", ".schema(\"public\")", "legacy", "saved_words", "flashcards"]:
        assert forbidden not in source

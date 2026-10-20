from uuid import UUID, uuid4
from threading import Lock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.assessment import get_mastery_evidence_service
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.content.domain.knowledge import LearningObject
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Assessment, Attempt, AttemptCreateRequest, Evidence
from app.modules.learning.domain.session import SessionActivity
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.application.evidence_application import (
    MasteryEvidenceService,
    MasteryPersistenceError,
    MasteryUpdateError,
)
from app.main import app
from app.modules.assessment.application.ports import AssessmentApplicationConflict
from app.modules.assessment.domain.application_commit import AssessmentApplicationResult, AssessmentApplicationStatus
from app.modules.learner.domain.models import ConceptMastery, LearnerSkillState
from app.modules.review.domain.models import ReviewEvent, ReviewState


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_A = UUID("33333333-3333-3333-3333-333333333333")
SESSION_B = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
ATTEMPT_ID = UUID("66666666-6666-6666-6666-666666666666")
ASSESSMENT_ID = UUID("77777777-7777-7777-7777-777777777777")
CONCEPT_ID = UUID("88888888-8888-8888-8888-888888888888")
LEARNING_OBJECT_ID = UUID("99999999-9999-9999-9999-999999999999")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


class FakeSessions:
    def __init__(self):
        self.rows = {SESSION_A: USER_A, SESSION_B: USER_B}

    def get_for_user(self, *, session_id, user_id):
        owner = self.rows.get(session_id)
        if owner != user_id:
            return None
        from app.modules.learning.domain.session import LearningSession

        return LearningSession(id=session_id, user_id=user_id, language_code="en", type="practice")


class FakeActivities:
    def __init__(self, row=None):
        self.row = _materialized_activity(
            row
            or SessionActivity(
                id=ACTIVITY_ID,
                session_id=SESSION_A,
                concept_id=CONCEPT_ID,
                learning_object_id=LEARNING_OBJECT_ID,
                activity_type=ActivityType.MCQ,
                position=1,
                prompt_payload={"question": "Meaning?"},
                expected_response_payload={"correct_option": "delay", "mastery_dimension": "recognition"},
            )
        )

    def get_by_id(self, activity_id):
        return self.row if activity_id == self.row.id else None


def _materialized_activity(activity: SessionActivity) -> SessionActivity:
    prompt_payload = activity.prompt_payload or {"activity_kind": activity.activity_type.value}
    learning_object_id = activity.learning_object_id or LEARNING_OBJECT_ID
    return activity.model_copy(
        update={
            "prompt_payload": prompt_payload,
            "learning_object_id": learning_object_id,
            "status": "active",
        }
    )


class FakeLearningObjects:
    def __init__(self, row=None):
        self.row = row or LearningObject(
            id=LEARNING_OBJECT_ID,
            concept_id=CONCEPT_ID,
            video_id=uuid4(),
            transcript_segment_id=uuid4(),
            evidence_text="putting it off",
            start_ms=0,
            end_ms=1000,
        )

    def get_by_id(self, learning_object_id):
        return self.row if self.row and learning_object_id == self.row.id else None


class FakeAttempts:
    def __init__(self):
        self.rows = {}

    def get_for_user(self, *, attempt_id, user_id):
        row = self.rows.get(attempt_id)
        return row if row and row.user_id == user_id else None

    def upsert_for_user(self, data):
        existing = next(
            (
                row
                for row in self.rows.values()
                if row.activity_id == UUID(data["activity_id"])
                and row.user_id == UUID(data["user_id"])
                and row.attempt_number == data["attempt_number"]
            ),
            None,
        )
        row = existing or Attempt(id=uuid4(), **data)
        self.rows[row.id] = row
        return row


class FakeAssessments:
    def __init__(self):
        self.rows = {}
        self.inserts = 0
        self.lock = Lock()

    def get_first_for_attempt(self, attempt_id):
        with self.lock:
            return self.rows.get(attempt_id)

    def insert(self, data):
        with self.lock:
            self.inserts += 1
            row = Assessment(**data)
            self.rows[row.attempt_id] = row
            return row

    def insert_authoritative_for_attempt(self, data):
        from app.modules.assessment.application.ports import AuthoritativeAssessmentWrite

        attempt_id = UUID(str(data["attempt_id"]))
        with self.lock:
            existing = self.rows.get(attempt_id)
            if existing:
                return AuthoritativeAssessmentWrite(assessment=existing, created=False)
            self.inserts += 1
            row = Assessment(**data)
            self.rows[row.attempt_id] = row
            return AuthoritativeAssessmentWrite(assessment=row, created=True)


class FakeMastery:
    def __init__(self, fail=False):
        self.rows = {}
        self.fail = fail
        self.upserts = 0
        self.lock = Lock()

    def get_for_user(self, *, user_id, concept_id):
        with self.lock:
            return self.rows.get((user_id, concept_id))

    def upsert_for_user(self, data):
        from app.modules.learner.domain.models import ConceptMastery

        with self.lock:
            self.upserts += 1
            if self.fail:
                raise RuntimeError("mastery write failed")
            row = ConceptMastery(**data)
            self.rows[(row.user_id, row.concept_id)] = row
            return row


class FakeSkillStates:
    def __init__(self):
        self.rows = {}
        self.upserts = 0
        self.lock = Lock()

    def get_for_user(self, *, user_id, language_code, skill):
        with self.lock:
            return self.rows.get((user_id, language_code, skill))

    def upsert_state(self, data):
        from app.modules.learner.domain.models import LearnerSkillState

        with self.lock:
            self.upserts += 1
            row = LearnerSkillState(**data)
            self.rows[(row.user_id, row.language_code, row.skill.value)] = row
            return row


class FakeConcepts:
    def __init__(self):
        from app.modules.content.domain.knowledge import Concept, ConceptType

        self.rows = {
            CONCEPT_ID: Concept(
                id=CONCEPT_ID,
                language_code="en",
                type=ConceptType.PHRASAL_VERB,
                canonical_text="put something off",
                normalized_text="put something off",
                sense_key="to delay doing something",
            )
        }

    def get_by_id(self, concept_id):
        return self.rows.get(concept_id)


class TransactionalAssessmentApplications:
    """The one atomic application commit (RPC 031) over the in-memory stores: all effects or none."""

    def __init__(
        self,
        *,
        mastery: "FakeMastery",
        skill_states: "FakeSkillStates | None" = None,
        review_states=None,
        review_events=None,
        fail_before_commit: bool = False,
    ):
        self.mastery = mastery
        self.skill_states = skill_states
        self.review_states = review_states
        self.review_events = review_events
        self.fail_before_commit = fail_before_commit
        self.rows = {}
        self.calls = 0
        self.conflicts = 0
        self.lock = Lock()

    def apply(self, commit):
        with self.lock:
            self.calls += 1
            if commit.assessment_id in self.rows:
                return AssessmentApplicationResult(
                    status=AssessmentApplicationStatus.REUSED,
                    assessment_id=commit.assessment_id,
                    application_id=self.rows[commit.assessment_id],
                )
            if self.fail_before_commit or (commit.mastery is not None and self.mastery.fail):
                raise RuntimeError("transaction failed before commit")
            self._verify(commit)
            if commit.mastery is not None:
                target = ConceptMastery(**commit.mastery["target"])
                self.mastery.rows[(target.user_id, target.concept_id)] = target
                self.mastery.upserts += 1
            for row in commit.skill_states:
                target = LearnerSkillState(**row["target"])
                self.skill_states.rows[(target.user_id, target.language_code, target.skill.value)] = target
                self.skill_states.upserts += 1
            if commit.review_transition is not None:
                self.review_states.update_scheduling_state(
                    ReviewState.model_validate(commit.review_transition["review_state"]))
                self.review_events.append(ReviewEvent(**commit.review_transition["review_event"]))
            self.rows[commit.assessment_id] = commit.assessment_id
            return AssessmentApplicationResult(
                status=AssessmentApplicationStatus.APPLIED,
                assessment_id=commit.assessment_id,
                application_id=commit.assessment_id,
            )

    def _verify(self, commit):
        if commit.mastery is not None:
            target = commit.mastery["target"]
            current = self.mastery.rows.get((UUID(target["user_id"]), UUID(target["concept_id"])))
            expected = commit.mastery["expected_version"]
            if (current.version if current else None) != expected:
                self.conflicts += 1
                raise AssessmentApplicationConflict("assessment_application_conflict: concept_mastery")
        for row in commit.skill_states:
            target = row["target"]
            current = self.skill_states.rows.get((UUID(target["user_id"]), target["language_code"], target["skill"]))
            expected = row["expected_version"]
            if (current.version if current else None) != expected:
                self.conflicts += 1
                raise AssessmentApplicationConflict("assessment_application_conflict: learner_skill_state")
        if commit.review_transition is not None:
            if self.review_states is None:
                raise AssertionError("a review transition needs review stores")
            expected = commit.review_transition["expected_review_state_version"]
            target = ReviewState.model_validate(commit.review_transition["review_state"])
            current = self.review_states.get_for_user(
                user_id=target.user_id, concept_id=target.concept_id, review_mode=target.review_mode)
            initial = commit.review_transition.get("initial_review_state")
            if current is None and initial is not None and expected == 0:
                return
            if current is None or current.version != expected:
                self.conflicts += 1
                raise AssessmentApplicationConflict("assessment_application_conflict: review_state")


def make_service(*, activity=None, mastery=None, learning_object=None, with_skills=False):
    parts = {
        "attempts": FakeAttempts(),
        "assessments": FakeAssessments(),
        "mastery": mastery or FakeMastery(),
        "sessions": FakeSessions(),
        "activities": FakeActivities(activity),
        "learning_objects": FakeLearningObjects(learning_object),
    }
    if with_skills:
        parts["skill_states"] = FakeSkillStates()
        parts["concepts"] = FakeConcepts()
    parts["assessment_applications"] = TransactionalAssessmentApplications(
        mastery=parts["mastery"], skill_states=parts.get("skill_states"))
    return MasteryEvidenceService(**parts), parts


def seed_attempt(service, user, request):
    """Assessment fixtures only: no production submission compatibility writer."""
    service._get_authorized_activity(user, request.activity_id)
    data = request.model_dump()
    data["user_id"] = user.id
    data["submission_id"] = uuid4()
    row = Attempt(id=uuid4(), **data)
    service.attempts.rows[row.id] = row
    return row


def create_attempt(service, response=None):
    return seed_attempt(service,
        current_user(USER_A),
        AttemptCreateRequest(
            activity_id=ACTIVITY_ID,
            response_payload=response or {"selected_option": "delay"},
        ),
    )


def test_attempt_creation_uses_jwt_identity_and_rejects_user_id_injection():
    service, _ = make_service()

    attempt = create_attempt(service)

    assert attempt.user_id == USER_A
    with pytest.raises(ValidationError):
        AttemptCreateRequest.model_validate(
            {
                "activity_id": str(ACTIVITY_ID),
                "response_payload": {},
                "user_id": str(USER_B),
            }
        )


def test_user_a_cannot_access_user_b_activity_or_attempt():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_B,
        concept_id=CONCEPT_ID,
        activity_type=ActivityType.MCQ,
        position=1,
        expected_response_payload={"correct_option": "delay"},
    )
    service, parts = make_service(activity=activity)
    parts["attempts"].rows[ATTEMPT_ID] = Attempt(
        id=ATTEMPT_ID,
        activity_id=ACTIVITY_ID,
        user_id=USER_B,
        response_payload={"selected_option": "delay"},
    )

    with pytest.raises(MasteryUpdateError):
        seed_attempt(service, current_user(USER_A), AttemptCreateRequest(activity_id=ACTIVITY_ID))
    with pytest.raises(MasteryUpdateError):
        service.assess_attempt(current_user(USER_A), ATTEMPT_ID)


def test_deterministic_correct_answer_creates_assessment_evidence_and_mastery():
    service, parts = make_service()
    attempt = create_attempt(service)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "created"
    assert result.assessment.overall_score == 1
    assert result.assessment.feedback["evidence"][0]["assessment_id"] == str(result.assessment.id)
    assert result.evidence[0].dimension == MasteryDimension.RECOGNITION
    assert result.evidence[0].assessment_id == result.assessment.id
    assert result.evidence[0].concept_id == CONCEPT_ID
    assert result.evidence[0].provenance == "deterministic_mcq"
    assert result.mastery.recognition == 0.5
    assert result.mastery.sample_count == 1
    assert parts["mastery"].upserts == 1


def test_deterministic_incorrect_answer_updates_only_target_dimension():
    service, _ = make_service()
    attempt = create_attempt(service, {"selected_option": "wrong"})

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.assessment.overall_score == 0
    assert result.mastery.recognition == 0
    assert result.mastery.recall == 0
    assert result.mastery.sample_count == 1


def test_cloze_exact_normalized_match_updates_recall():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        activity_type=ActivityType.CLOZE,
        position=1,
        expected_response_payload={"answer": "Put it off"},
    )
    service, _ = make_service(activity=activity)
    attempt = create_attempt(service, {"answer": " put  IT off "})

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.assessment.overall_score == 1
    assert result.evidence[0].dimension == MasteryDimension.RECALL
    assert result.mastery.recall == 0.5
    assert result.mastery.recognition == 0


def test_watch_and_unsupported_activity_types_do_not_fabricate_evidence():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        activity_type=ActivityType.WATCH,
        position=1,
        expected_response_payload={},
    )
    service, parts = make_service(activity=activity)
    attempt = create_attempt(service, {})

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "no_evidence"
    assert result.assessment is None
    assert result.evidence == []
    assert parts["mastery"].rows == {}


def test_invalid_scores_weights_and_dimensions_are_rejected():
    with pytest.raises(ValidationError):
        Assessment(attempt_id=ATTEMPT_ID, assessor_type="deterministic", overall_score=1.5)
    with pytest.raises(ValidationError):
        Evidence(
            user_id=USER_A,
            concept_id=CONCEPT_ID,
            attempt_id=ATTEMPT_ID,
            activity_id=ACTIVITY_ID,
            dimension="recognition",
            score=0.5,
            weight=-1,
        )
    with pytest.raises(ValidationError):
        Evidence(
            user_id=USER_A,
            concept_id=CONCEPT_ID,
            attempt_id=ATTEMPT_ID,
            activity_id=ACTIVITY_ID,
            dimension="broken",
            score=0.5,
        )


def test_activity_payload_dimension_override_does_not_control_evidence():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        activity_type=ActivityType.MCQ,
        position=1,
        expected_response_payload={"correct_option": "delay", "mastery_dimension": "pronunciation"},
    )
    service, parts = make_service(activity=activity)
    attempt = create_attempt(service)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.evidence[0].dimension == MasteryDimension.RECOGNITION
    assert result.assessment.feedback["policy"]["evidence_dimensions"] == ["recognition"]
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1


def test_invalid_concept_assignment_is_rejected_by_grounding():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=uuid4(),
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=ActivityType.MCQ,
        position=1,
        expected_response_payload={"correct_option": "delay"},
    )
    service, _ = make_service(activity=activity)
    attempt = create_attempt(service)

    with pytest.raises(MasteryUpdateError):
        service.assess_attempt(current_user(USER_A), attempt.id)


def test_repeated_evidence_updates_deterministically_and_keeps_bounds():
    service, parts = make_service()
    first = create_attempt(service)
    first_result = service.assess_attempt(current_user(USER_A), first.id)

    second = seed_attempt(service,
        current_user(USER_A),
        AttemptCreateRequest(activity_id=ACTIVITY_ID, attempt_number=2, response_payload={"selected_option": "wrong"}),
    )
    second_result = service.assess_attempt(current_user(USER_A), second.id)

    assert first_result.mastery.recognition == 0.5
    assert second_result.mastery.recognition == 0.25
    assert 0 <= second_result.mastery.confidence <= 1
    assert second_result.mastery.sample_count == 2
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].overall <= 1


def test_same_assessment_is_not_double_counted_by_application_guard():
    service, parts = make_service(with_skills=True)
    attempt = create_attempt(service)

    first = service.assess_attempt(current_user(USER_A), attempt.id)
    second = service.assess_attempt(current_user(USER_A), attempt.id)

    assert first.status == "created"
    assert second.status == "reused"
    assert second.messages == ["Assessment application reused by 5G-10G-1."]
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert parts["mastery"].upserts == 1
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].confidence == first.mastery.confidence
    assert parts["skill_states"].upserts == len(first.skill_contributions)


def test_get_mastery_read_does_not_change_sample_count():
    service, _ = make_service()
    attempt = create_attempt(service)
    service.assess_attempt(current_user(USER_A), attempt.id)

    before = service.mastery.rows[(USER_A, CONCEPT_ID)].sample_count
    result = service.mastery.get_for_user(user_id=USER_A, concept_id=CONCEPT_ID)
    after = service.mastery.rows[(USER_A, CONCEPT_ID)].sample_count

    assert result.sample_count == before
    assert after == before


def test_mastery_persistence_failure_does_not_leave_partial_mastery_update():
    mastery = FakeMastery(fail=True)
    service, parts = make_service(mastery=mastery)
    attempt = create_attempt(service)

    with pytest.raises(MasteryPersistenceError) as exc_info:
        service.assess_attempt(current_user(USER_A), attempt.id)

    assert "failed before commit" in str(exc_info.value)
    assert attempt.id in parts["assessments"].rows
    assert parts["mastery"].rows == {} and parts["assessment_applications"].rows == {}


def test_dimension_isolation_from_existing_mastery_state():
    from app.modules.learner.domain.models import ConceptMastery

    mastery = FakeMastery()
    mastery.rows[(USER_A, CONCEPT_ID)] = ConceptMastery(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        recognition=0.5,
        comprehension=0,
        listening=0.4,
        recall=0.2,
        production=0,
        speaking=0,
        overall=0.183,
        confidence=0.5,
        state="familiar",
        sample_count=3,
    )
    service, parts = make_service(mastery=mastery)
    attempt = create_attempt(service)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.mastery.recognition != 0.5
    assert result.mastery.recall == 0.2
    assert result.mastery.listening == 0.4
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 4


def test_assessment_flow_updates_skill_state_from_evidence_not_mastery():
    service, parts = make_service(with_skills=True)
    attempt = create_attempt(service)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert [item.skill.value for item in result.skill_contributions] == ["vocabulary", "reading"]
    assert {state.skill.value for state in result.skill_states} == {"vocabulary", "reading"}
    assert parts["skill_states"].rows[(USER_A, "en", "vocabulary")].score == 0.5
    assert parts["skill_states"].rows[(USER_A, "en", "reading")].score == 0.5


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointService:
    def __init__(self, *, fail_mastery=False):
        self.service, _ = make_service(mastery=FakeMastery(fail=fail_mastery))

    def create_attempt(self, current_user, request):
        return seed_attempt(self.service, current_user, request)

    def assess_attempt(self, current_user, attempt_id):
        return self.service.assess_attempt(current_user, attempt_id)


def test_retired_attempt_endpoint_is_absent_without_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.post("/api/v1/v3/learner/me/attempts", json={"activity_id": str(ACTIVITY_ID)})

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_retired_attempt_endpoint_cannot_be_reached_with_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.post(
        "/api/v1/v3/learner/me/attempts",
        json={"activity_id": str(ACTIVITY_ID)},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_client_user_id_cannot_override_jwt_identity_in_endpoint():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: FakeEndpointService()
    client = TestClient(app)

    response = client.post(
        "/api/v1/v3/learner/me/attempts",
        json={
            "activity_id": str(ACTIVITY_ID),
            "response_payload": {"selected_option": "delay"},
            "user_id": str(USER_B),
        },
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_assess_endpoint_creates_assessment_and_mastery_for_current_user():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: fake
    client = TestClient(app)

    attempt = create_attempt(fake.service)
    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{attempt.id}/assess",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "assessed"
    assert response.json()["correct"] is True
    assert response.json()["score"] == 1.0
    assert "mastery" not in response.json()
    app.dependency_overrides.clear()


def test_user_a_cannot_assess_user_b_attempt_from_endpoint():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    fake.service.attempts.rows[ATTEMPT_ID] = Attempt(
        id=ATTEMPT_ID,
        activity_id=ACTIVITY_ID,
        user_id=USER_B,
        response_payload={"selected_option": "delay"},
    )
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{ATTEMPT_ID}/assess",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_assess_endpoint_exposes_mastery_persistence_failure():
    app.dependency_overrides.clear()
    fake = FakeEndpointService(fail_mastery=True)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: fake
    client = TestClient(app)

    attempt = create_attempt(fake.service)
    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{attempt.id}/assess",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    assert "failed before commit" in response.json()["detail"]
    app.dependency_overrides.clear()

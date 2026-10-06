from tests.assessment.test_evidence_application import (
    seed_attempt,
    ACTIVITY_ID,
    CONCEPT_ID,
    SESSION_A,
    USER_A,
    FakeActivities,
    FakeAssessments,
    FakeAttempts,
    FakeConcepts,
    FakeLearningObjects,
    FakeMastery,
    FakeSessions,
    FakeSkillStates,
    AuthVerifier,
    current_user,
)
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.assessment import get_mastery_evidence_service
from app.modules.assessment.domain.application_commit import (
    AssessmentApplicationResult,
    AssessmentApplicationStatus,
)
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Assessment, AttemptCreateRequest
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.learner.domain.models import ConceptMastery, LearnerSkillState
from app.modules.review.domain.models import (
    ReviewEvent,
    ReviewGrade,
    ReviewMode,
    ReviewState,
    initial_review_state,
)
from app.modules.assessment.application.deterministic import DeterministicAssessmentService
from app.modules.assessment.application.evidence_application import (
    MasteryEvidenceService,
    MasteryPersistenceError,
)
from app.modules.review.application.scheduler import ReviewScheduler
from app.main import app
from app.modules.assessment.application.ports import AssessmentApplicationConflict
from tests.review.test_update_policy import FakeReviewEvents, FakeReviewStates


REVIEW_STATE_ID = UUID("91919191-9191-9191-9191-919191919191")


class TransactionalAssessmentApplications:
    def __init__(
        self,
        *,
        mastery: FakeMastery,
        skill_states: FakeSkillStates,
        review_states: FakeReviewStates,
        review_events: FakeReviewEvents,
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
            if self.fail_before_commit:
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
                target_state = ReviewState.model_validate(commit.review_transition["review_state"])
                self.review_states.state = target_state
                self.review_states.updates.append(target_state)
                event = ReviewEvent(**commit.review_transition["review_event"])
                self.review_events.events.append(event)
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
            expected = commit.review_transition["expected_review_state_version"]
            current = self.review_states.state
            initial = commit.review_transition.get("initial_review_state")
            if current is None and initial is not None and expected == 0:
                return
            if current is None or current.version != expected:
                self.conflicts += 1
                raise AssessmentApplicationConflict("assessment_application_conflict: review_state")


def make_hardened_service(*, fail_before_commit=False, activity=None, review_mode=ReviewMode.CONCEPT_TO_MEANING):
    attempts = FakeAttempts()
    assessments = FakeAssessments()
    mastery = FakeMastery()
    skill_states = FakeSkillStates()
    review_states = FakeReviewStates(
        initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID, review_mode=review_mode).model_copy(
            update={"id": REVIEW_STATE_ID}
        )
    )
    review_events = FakeReviewEvents()
    applications = TransactionalAssessmentApplications(
        mastery=mastery,
        skill_states=skill_states,
        review_states=review_states,
        review_events=review_events,
        fail_before_commit=fail_before_commit,
    )
    service = MasteryEvidenceService(
        attempts=attempts,
        assessments=assessments,
        mastery=mastery,
        sessions=FakeSessions(),
        activities=FakeActivities(activity),
        learning_objects=FakeLearningObjects(),
        skill_states=skill_states,
        concepts=FakeConcepts(),
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events, adapter=FSRSAdapter()),
        assessment_applications=applications,
    )
    return service, {
        "attempts": attempts,
        "assessments": assessments,
        "mastery": mastery,
        "skill_states": skill_states,
        "review_states": review_states,
        "review_events": review_events,
        "applications": applications,
    }


def create_attempt(service, *, attempt_number=1, response=None):
    return seed_attempt(service,
        current_user(USER_A),
        AttemptCreateRequest(
            activity_id=ACTIVITY_ID,
            attempt_number=attempt_number,
            response_payload=response or {"selected_option": "delay"},
        ),
    )


def review_dictation_activity() -> SessionActivity:
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        learning_object_id=None,
        activity_type=ActivityType.DICTATION,
        position=1,
        review_origin=True,
        review_mode=ReviewMode.AUDIO_TO_TEXT.value,
        review_state_id=REVIEW_STATE_ID,
        source_review_state_version=0,
        review_provenance_version="review-provenance-v2",
        prompt_payload={"activity_kind": "dictation"},
        expected_response_payload={"text": "I kept putting it off."},
        status="active",
    )


def test_existing_assessment_with_absent_application_is_applied_on_retry():
    service, parts = make_hardened_service()
    attempt = create_attempt(service)
    deterministic = DeterministicAssessmentService(
        attempts=parts["attempts"],
        assessments=parts["assessments"],
        sessions=service.sessions,
        activities=service.activities,
        learning_objects=service.learning_objects,
        concepts=service.concepts,
    )
    assessment_only = deterministic.assess_attempt(current_user(USER_A), attempt.id)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert assessment_only.status == "created"
    assert result.status == "created"
    assert result.messages == ["Assessment application applied by 5G-10G-1."]
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert len(parts["review_events"].events) == 1
    assert assessment_only.assessment.id in parts["applications"].rows


def test_application_already_committed_retry_is_noop_for_learner_state():
    service, parts = make_hardened_service()
    attempt = create_attempt(service)

    first = service.assess_attempt(current_user(USER_A), attempt.id)
    second = service.assess_attempt(current_user(USER_A), attempt.id)

    assert first.status == "created"
    assert second.status == "reused"
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert parts["skill_states"].upserts == 2
    assert len(parts["review_states"].updates) == 1
    assert len(parts["review_events"].events) == 1


def test_video_first_assessment_initializes_only_its_mode_and_is_idempotent():
    class VideoSessions(FakeSessions):
        def get_for_user(self, *, session_id, user_id):
            session = super().get_for_user(session_id=session_id, user_id=user_id)
            return session.model_copy(update={"goal": {"origin": "video_learning"}}) if session else None

    service, parts = make_hardened_service()
    service.sessions = VideoSessions()
    parts["review_states"].state = None
    attempt = create_attempt(service)

    first = service.assess_attempt(current_user(USER_A), attempt.id)
    second = service.assess_attempt(current_user(USER_A), attempt.id)

    state = parts["review_states"].state
    assert first.status == "created" and second.status == "reused"
    assert state.review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert state.reps == 1 and state.version == 1
    assert len(parts["review_events"].events) == 1
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert parts["applications"].calls == 2
    assert len(parts["applications"].rows) == 1


def test_failure_before_transaction_commit_leaves_no_partial_learner_state():
    service, parts = make_hardened_service(fail_before_commit=True)
    attempt = create_attempt(service)

    with pytest.raises(MasteryPersistenceError, match="before commit"):
        service.assess_attempt(current_user(USER_A), attempt.id)

    assert parts["mastery"].rows == {}
    assert parts["skill_states"].rows == {}
    assert parts["review_states"].updates == []
    assert parts["review_events"].events == []
    assert parts["applications"].rows == {}


def test_concurrent_same_assessment_commits_one_application():
    service, parts = make_hardened_service()
    attempt = create_attempt(service)

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: service.assess_attempt(current_user(USER_A), attempt.id), range(8)))

    assert sum(result.status == "created" for result in results) == 1
    assert sum(result.status == "reused" for result in results) == 7
    assert parts["assessments"].inserts == 1
    assert len(parts["applications"].rows) == 1
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert len(parts["review_events"].events) == 1


@pytest.mark.parametrize(
    ("response", "score", "grade"),
    [
        ({"text": "I kept putting it off."}, 1.0, ReviewGrade.GOOD),
        ({"text": "I kept forgetting it."}, 0.0, ReviewGrade.AGAIN),
    ],
)
def test_audio_to_text_dictation_flows_through_atomic_application(response, score, grade):
    service, parts = make_hardened_service(
        activity=review_dictation_activity(),
        review_mode=ReviewMode.AUDIO_TO_TEXT,
    )
    attempt = create_attempt(service, response=response)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "created"
    assert result.assessment.overall_score == score
    assert result.evidence[0].dimension.value == "listening"
    assert result.evidence[0].score == score
    assert result.mastery.listening == score / 2
    assert [state.skill.value for state in result.skill_states] == ["listening"]
    assert result.review_update["review_mode"] == ReviewMode.AUDIO_TO_TEXT.value
    assert result.review_update["grade"] == grade.value
    assert len(parts["review_states"].updates) == 1
    assert parts["review_states"].updates[0].review_mode == ReviewMode.AUDIO_TO_TEXT
    assert len(parts["review_events"].events) == 1
    assert parts["review_events"].events[0].review_mode == ReviewMode.AUDIO_TO_TEXT
    assert parts["review_events"].events[0].rating == grade
    assert parts["applications"].calls == 1


def test_audio_to_text_dictation_assessment_application_is_idempotent():
    service, parts = make_hardened_service(
        activity=review_dictation_activity(),
        review_mode=ReviewMode.AUDIO_TO_TEXT,
    )
    attempt = create_attempt(service, response={"text": "I kept putting it off."})

    first = service.assess_attempt(current_user(USER_A), attempt.id)
    second = service.assess_attempt(current_user(USER_A), attempt.id)

    assert first.status == "created"
    assert second.status == "reused"
    assert parts["assessments"].inserts == 1
    assert len(parts["applications"].rows) == 1
    assert len(parts["review_events"].events) == 1
    assert len(parts["review_states"].updates) == 1
    assert parts["review_states"].state.review_mode == ReviewMode.AUDIO_TO_TEXT


def test_concurrent_distinct_assessments_serialize_shared_mastery_skill_and_review_state():
    service, parts = make_hardened_service()
    first_attempt = create_attempt(service, attempt_number=1, response={"selected_option": "delay"})
    second_attempt = create_attempt(service, attempt_number=2, response={"selected_option": "wrong"})

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda attempt_id: service.assess_attempt(current_user(USER_A), attempt_id),
                [first_attempt.id, second_attempt.id],
            )
        )

    assert {result.status for result in results} == {"created"}
    assert len(parts["applications"].rows) == 2
    assert parts["applications"].conflicts >= 0
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 2
    assert parts["skill_states"].rows[(USER_A, "en", "vocabulary")].sample_count == 2
    assert parts["skill_states"].rows[(USER_A, "en", "reading")].sample_count == 2
    assert parts["review_states"].state.reps == 2
    assert parts["review_states"].state.version == 2
    assert len(parts["review_events"].events) == 2


def test_stale_review_materialization_provenance_applies_against_current_review_state():
    service, parts = make_hardened_service()
    parts["review_states"].state = parts["review_states"].state.model_copy(update={"version": 6})
    original_get_for_user = service.sessions.get_for_user

    def review_session(*, session_id, user_id):
        session = original_get_for_user(session_id=session_id, user_id=user_id)
        return LearningSession(
            id=session.id,
            user_id=session.user_id,
            language_code=session.language_code,
            type="review",
            goal={
                "origin": "review",
                "review_mode": "concept_to_meaning",
                "source_review_state_id": str(REVIEW_STATE_ID),
                "source_review_state_version": 5,
                "review_provenance_version": "review-provenance-v2",
            },
        )

    service.sessions.get_for_user = review_session
    attempt = create_attempt(service)

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "created"
    assert result.review_update["status"] == "update"
    assert parts["review_states"].state.version == 7
    assert len(parts["review_events"].events) == 1


def test_http_mastery_provider_wires_review_scheduler_and_application_repository(monkeypatch):
    from app.bootstrap.wiring import assessment as wiring
    from app.modules.assessment.infrastructure.assessment_applications import AssessmentApplicationRepository
    from app.modules.review.application.scheduler import ReviewScheduler
    from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
    from app.modules.review.infrastructure.review_events import ReviewEventRepository
    from app.modules.review.infrastructure.review_states import ReviewStateRepository

    client = object()
    monkeypatch.setattr(wiring, "service_client", lambda: client)
    service = wiring.get_mastery_evidence_service()

    assert isinstance(service.assessment_applications, AssessmentApplicationRepository)
    assert service.assessment_applications.client is client
    scheduler = service.review_scheduler
    assert isinstance(scheduler, ReviewScheduler)
    assert isinstance(scheduler.review_states, ReviewStateRepository)
    assert isinstance(scheduler.review_events, ReviewEventRepository)
    assert scheduler.review_states.client is client and scheduler.review_events.client is client
    assert isinstance(scheduler.adapter, FSRSAdapter)


def test_http_assessment_route_applies_review_schedule_but_returns_safe_feedback():
    service, _ = make_hardened_service()
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_mastery_evidence_service] = lambda: service
    client = TestClient(app)

    attempt = create_attempt(service)
    response = client.post(
        f"/api/v1/v3/learner/me/attempts/{attempt.id}/assess",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "assessed",
        "outcome": "correct",
        "correct": True,
        "score": 1.0,
        "feedback_text": "Correct.",
    }
    app.dependency_overrides.clear()


def test_static_migration_adds_application_identity_versions_and_rpc_security():
    sql = Path("supabase/migrations/031_assessment_application_transaction.sql").read_text()

    assert "create table if not exists v3.assessment_applications" in sql
    assert "assessment_applications_assessment_unique unique (assessment_id)" in sql
    assert "add column if not exists version integer not null default 0" in sql
    assert "create or replace function v3.apply_assessment_application(p_payload jsonb)" in sql
    assert "security invoker" in sql
    assert "grant execute on function v3.apply_assessment_application(jsonb) to service_role" in sql
    assert "assessment_application_conflict: review_state" in sql

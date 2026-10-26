from datetime import UTC, datetime
from threading import Lock
from uuid import UUID, uuid4

import pytest

from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.assessment.domain.models import Assessment, Attempt
from app.modules.learner.domain.models import MasteryDimension
from app.modules.review.domain.models import (
    FSRSState,
    NoReviewUpdateReason,
    ReviewGrade,
    ReviewMode,
    ReviewState,
    ReviewUpdateStatus,
    initial_review_state,
)
from app.modules.assessment.application.attempts import ActivityAttemptError, ActivityAttemptService
from app.modules.assessment.application.evidence_application import MasteryEvidenceService
from app.modules.review.application.scheduler import ReviewScheduler
from tests.assessment.test_evidence_application import FakeMastery, FakeSkillStates, TransactionalAssessmentApplications
from tests.review.test_activity_materialization import (
    ACTIVITY_ID,
    CONCEPT_ID,
    SESSION_ID,
    USER_A,
    USER_B,
    current_user,
    make_materialization_service,
)


RECOGNITION_REVIEW_STATE_ID = UUID("10101010-1010-1010-1010-101010101010")
RECALL_REVIEW_STATE_ID = UUID("20202020-2020-2020-2020-202020202020")


class ClosedLoopAttempts:
    def __init__(self):
        self.rows = {}
        self.lock = Lock()

    def create_or_reconcile_attempt(self, data):
        from app.modules.assessment.application.ports import AttemptReconciliationConflict
        with self.lock:
            for row in self.rows.values():
                if str(row.user_id) == data["user_id"] and str(row.submission_id) == data["submission_id"]:
                    if str(row.activity_id) != data["activity_id"] or row.response_payload != data["response_payload"]:
                        raise AttemptReconciliationConflict("submission_conflict")
                    return row, False
            numbers = [row.attempt_number for row in self.rows.values() if str(row.user_id) == data["user_id"] and str(row.activity_id) == data["activity_id"]]
            row = Attempt(id=uuid4(), **data, attempt_number=max(numbers, default=0) + 1)
            self.rows[row.id] = row
            return row, True

    def get_for_user(self, *, attempt_id, user_id):
        with self.lock:
            row = self.rows.get(attempt_id)
            return row if row and row.user_id == user_id else None

    def get_latest_for_activity_user(self, *, activity_id, user_id):
        with self.lock:
            matches = [
                row for row in self.rows.values() if row.activity_id == activity_id and row.user_id == user_id
            ]
            if not matches:
                return None
            return max(matches, key=lambda row: row.attempt_number)

    def insert_for_user(self, data):
        with self.lock:
            row = Attempt(id=uuid4(), **data)
            self.rows[row.id] = row
            return row


class ClosedLoopAssessments:
    def __init__(self):
        self.rows = {}
        self.inserts = 0
        self.lock = Lock()

    def get_first_for_attempt(self, attempt_id):
        with self.lock:
            return self.rows.get(attempt_id)

    def insert_authoritative_for_attempt(self, data):
        from app.modules.assessment.application.ports import AuthoritativeAssessmentWrite

        attempt_id = UUID(str(data["attempt_id"]))
        with self.lock:
            existing = self.rows.get(attempt_id)
            if existing is not None:
                return AuthoritativeAssessmentWrite(assessment=existing, created=False)
            self.inserts += 1
            row = Assessment(**data)
            self.rows[row.attempt_id] = row
            return AuthoritativeAssessmentWrite(assessment=row, created=True)


class ClosedLoopReviewStates:
    def __init__(self):
        due_at = datetime(2026, 9, 7, 8, 0, 0, tzinfo=UTC)
        self.rows = {
            ReviewMode.CONCEPT_TO_MEANING: initial_review_state(
                user_id=USER_A,
                concept_id=CONCEPT_ID,
                review_mode=ReviewMode.CONCEPT_TO_MEANING,
                due_at=due_at,
            ).model_copy(update={"id": RECOGNITION_REVIEW_STATE_ID}),
            ReviewMode.MEANING_TO_CONCEPT: initial_review_state(
                user_id=USER_A,
                concept_id=CONCEPT_ID,
                review_mode=ReviewMode.MEANING_TO_CONCEPT,
                due_at=due_at,
            ).model_copy(update={"id": RECALL_REVIEW_STATE_ID}),
        }
        self.updates: list[ReviewState] = []
        self.lock = Lock()

    def get_for_user(self, *, user_id, concept_id, review_mode):
        with self.lock:
            row = self.rows.get(review_mode)
            if row and row.user_id == user_id and row.concept_id == concept_id:
                return row
            return None

    def update_scheduling_state(self, review_state):
        with self.lock:
            self.rows[review_state.review_mode] = review_state
            self.updates.append(review_state)
            return review_state


class ClosedLoopReviewEvents:
    def __init__(self):
        self.events = []
        self.lock = Lock()

    def get_for_assessment(self, *, assessment_id):
        with self.lock:
            return next((event for event in self.events if event.assessment_id == assessment_id), None)

    def append(self, event):
        with self.lock:
            if any(row.assessment_id == event.assessment_id for row in self.events):
                raise RuntimeError("duplicate review event")
            self.events.append(event)
            return event


def run_review_loop(*, review_mode: ReviewMode, response: dict):
    materializer, parts = make_materialization_service(review_mode=review_mode)
    execution = materializer.materialize_for_identity(
        current_user(USER_A),
        concept_id=CONCEPT_ID,
        review_mode=review_mode,
    )
    attempts = ClosedLoopAttempts()
    assessments = ClosedLoopAssessments()
    mastery = FakeMastery()
    skill_states = FakeSkillStates()
    review_states = ClosedLoopReviewStates()
    review_events = ClosedLoopReviewEvents()

    attempt_result = ActivityAttemptService(
        execution_service=parts["execution"],
        attempts=attempts,
    ).submit_attempt(
        current_user(USER_A),
        ACTIVITY_ID,
        AttemptSubmission(submission_id=uuid4(), raw_response=response),
    )
    result = MasteryEvidenceService(
        attempts=attempts,
        assessments=assessments,
        mastery=mastery,
        sessions=parts["sessions"],
        activities=parts["activities"],
        learning_objects=parts["generation"].learning_objects,
        skill_states=skill_states,
        concepts=parts["generation"].concepts,
        transcript_segments=parts["generation"].transcript_segments,
        transcripts=parts["generation"].transcripts,
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events, adapter=FSRSAdapter()),
        assessment_applications=TransactionalAssessmentApplications(
            mastery=mastery, skill_states=skill_states, review_states=review_states, review_events=review_events),
    ).assess_attempt(current_user(USER_A), attempt_result.attempt.attempt_id)
    return {
        "execution": execution,
        "parts": parts,
        "attempt_result": attempt_result,
        "assessment_result": result,
        "attempts": attempts,
        "assessments": assessments,
        "mastery": mastery,
        "skill_states": skill_states,
        "review_states": review_states,
        "review_events": review_events,
    }


def test_mcq_review_origin_correct_updates_explicit_concept_to_meaning_state_good():
    outcome = run_review_loop(review_mode=ReviewMode.CONCEPT_TO_MEANING, response={"selected_option": 0})
    result = outcome["assessment_result"]

    assert result.status == "created"
    assert result.evidence[0].dimension == MasteryDimension.RECOGNITION
    assert result.review_update["status"] == ReviewUpdateStatus.UPDATE.value
    assert result.review_update["review_mode"] == ReviewMode.CONCEPT_TO_MEANING.value
    assert result.review_update["grade"] == ReviewGrade.GOOD.value
    assert "explicit_review_provenance" in result.review_update["provenance"]
    assert len(outcome["review_states"].updates) == 1
    assert outcome["review_states"].updates[0].id == RECOGNITION_REVIEW_STATE_ID
    assert outcome["review_states"].updates[0].state in {FSRSState.LEARNING, FSRSState.REVIEW, FSRSState.RELEARNING}
    assert outcome["review_events"].events[0].review_state_id == RECOGNITION_REVIEW_STATE_ID
    assert outcome["review_events"].events[0].rating == ReviewGrade.GOOD


def test_cloze_review_origin_correct_updates_explicit_meaning_to_concept_state_good_only():
    outcome = run_review_loop(review_mode=ReviewMode.MEANING_TO_CONCEPT, response={"text": "putting"})
    result = outcome["assessment_result"]

    assert result.status == "created"
    assert result.evidence[0].dimension == MasteryDimension.RECALL
    assert result.review_update["status"] == ReviewUpdateStatus.UPDATE.value
    assert result.review_update["review_mode"] == ReviewMode.MEANING_TO_CONCEPT.value
    assert result.review_update["grade"] == ReviewGrade.GOOD.value
    assert len(outcome["review_states"].updates) == 1
    assert outcome["review_states"].updates[0].id == RECALL_REVIEW_STATE_ID
    assert outcome["review_states"].rows[ReviewMode.CONCEPT_TO_MEANING].reps == 0
    assert outcome["review_events"].events[0].review_state_id == RECALL_REVIEW_STATE_ID


@pytest.mark.parametrize(
    ("review_mode", "response", "expected_state_id"),
    [
        (ReviewMode.CONCEPT_TO_MEANING, {"selected_option": 1}, RECOGNITION_REVIEW_STATE_ID),
        (ReviewMode.MEANING_TO_CONCEPT, {"text": "wrong"}, RECALL_REVIEW_STATE_ID),
    ],
)
def test_review_origin_incorrect_answer_updates_intended_state_again(review_mode, response, expected_state_id):
    outcome = run_review_loop(review_mode=review_mode, response=response)
    result = outcome["assessment_result"]

    assert result.review_update["status"] == ReviewUpdateStatus.UPDATE.value
    assert result.review_update["grade"] == ReviewGrade.AGAIN.value
    assert len(outcome["review_states"].updates) == 1
    assert outcome["review_states"].updates[0].id == expected_state_id
    assert outcome["review_states"].updates[0].lapses == 1
    assert outcome["review_events"].events[0].rating == ReviewGrade.AGAIN


def test_review_origin_missing_provenance_does_not_fallback_or_write_review_event():
    materializer, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    materializer.materialize_for_identity(current_user(USER_A), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    parts["sessions"].rows[SESSION_ID] = parts["sessions"].rows[SESSION_ID].model_copy(update={"goal": {"origin": "review"}})
    parts["activities"].rows[ACTIVITY_ID] = parts["activities"].rows[ACTIVITY_ID].model_copy(
        update={
            "review_origin": True,
            "review_mode": None,
            "review_state_id": None,
            "source_review_state_version": None,
            "review_provenance_version": None,
        }
    )

    attempts = ClosedLoopAttempts()
    attempt_result = ActivityAttemptService(execution_service=parts["execution"], attempts=attempts).submit_attempt(
        current_user(USER_A),
        ACTIVITY_ID,
        AttemptSubmission(submission_id=uuid4(), raw_response={"selected_option": 0}),
    )
    review_states = ClosedLoopReviewStates()
    review_events = ClosedLoopReviewEvents()
    result = MasteryEvidenceService(
        attempts=attempts,
        assessments=ClosedLoopAssessments(),
        mastery=(mastery := FakeMastery()),
        sessions=parts["sessions"],
        activities=parts["activities"],
        learning_objects=parts["generation"].learning_objects,
        skill_states=(skill_states := FakeSkillStates()),
        concepts=parts["generation"].concepts,
        transcript_segments=parts["generation"].transcript_segments,
        transcripts=parts["generation"].transcripts,
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events, adapter=FSRSAdapter()),
        assessment_applications=TransactionalAssessmentApplications(
            mastery=mastery, skill_states=skill_states, review_states=review_states, review_events=review_events),
    ).assess_attempt(current_user(USER_A), attempt_result.attempt.attempt_id)

    assert result.review_update["status"] == ReviewUpdateStatus.NO_UPDATE.value
    assert result.review_update["reason"] == NoReviewUpdateReason.INVALID_REVIEW_MODE.value
    assert result.review_schedule is None
    assert review_states.updates == []
    assert review_events.events == []


def test_reused_authoritative_assessment_does_not_reapply_review_transition():
    materializer, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    materializer.materialize_for_identity(current_user(USER_A), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    attempts = ClosedLoopAttempts()
    attempt_result = ActivityAttemptService(execution_service=parts["execution"], attempts=attempts).submit_attempt(
        current_user(USER_A),
        ACTIVITY_ID,
        AttemptSubmission(submission_id=uuid4(), raw_response={"selected_option": 0}),
    )
    review_states = ClosedLoopReviewStates()
    review_events = ClosedLoopReviewEvents()
    service = MasteryEvidenceService(
        attempts=attempts,
        assessments=ClosedLoopAssessments(),
        mastery=(mastery := FakeMastery()),
        sessions=parts["sessions"],
        activities=parts["activities"],
        learning_objects=parts["generation"].learning_objects,
        skill_states=(skill_states := FakeSkillStates()),
        concepts=parts["generation"].concepts,
        transcript_segments=parts["generation"].transcript_segments,
        transcripts=parts["generation"].transcripts,
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events, adapter=FSRSAdapter()),
        assessment_applications=TransactionalAssessmentApplications(
            mastery=mastery, skill_states=skill_states, review_states=review_states, review_events=review_events),
    )

    first = service.assess_attempt(current_user(USER_A), attempt_result.attempt.attempt_id)
    second = service.assess_attempt(current_user(USER_A), attempt_result.attempt.attempt_id)

    assert first.status == "created"
    assert second.status == "reused"  # the reused application commits no second transition
    assert len(review_states.updates) == 1
    assert len(review_events.events) == 1


def test_cross_user_cannot_attempt_review_origin_activity():
    materializer, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    materializer.materialize_for_identity(current_user(USER_A), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    attempts = ClosedLoopAttempts()

    with pytest.raises(ActivityAttemptError):
        ActivityAttemptService(execution_service=parts["execution"], attempts=attempts).submit_attempt(
            current_user(USER_B),
            ACTIVITY_ID,
            AttemptSubmission(submission_id=uuid4(), raw_response={"selected_option": 0}),
        )

    assert attempts.rows == {}


def test_attempt_client_cannot_override_review_identity_or_rating():
    materializer, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    materializer.materialize_for_identity(current_user(USER_A), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    with pytest.raises(ActivityAttemptError):
        ActivityAttemptService(execution_service=parts["execution"], attempts=ClosedLoopAttempts()).submit_attempt(
            current_user(USER_A),
            ACTIVITY_ID,
            AttemptSubmission(
                submission_id=uuid4(), raw_response={
                    "selected_option": 0,
                    "review_mode": "meaning_to_concept",
                    "concept_id": str(uuid4()),
                    "score": 1,
                    "review_state": str(uuid4()),
                    "correct_option": 0,
                }
            ),
        )

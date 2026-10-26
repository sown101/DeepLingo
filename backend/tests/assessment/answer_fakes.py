"""In-memory twins for the one-step graded answer (B4.2): the stores, the execution check and the atomic commit."""
from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from types import SimpleNamespace
from uuid import UUID, uuid4

from app.kernel.activity_types import ActivityType
from app.modules.assessment.application.answers import ActivityAnswerService
from app.modules.assessment.application.ports import (
    ActivityAlreadyAnswered,
    AttemptActivityClosed,
    AttemptOwnershipError,
    AttemptReconciliationConflict,
    GradedAttemptConflict,
)
from app.modules.assessment.domain.models import Attempt
from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.learning.application.execution import ActivityClosedError, ActivityExecutionError, takes_no_answer
from app.modules.learning.application.views import MCQExecution
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.review.application.scheduler import ReviewScheduler
from app.modules.review.domain.models import ReviewEvent, ReviewMode, ReviewState, initial_review_state
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter

USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_A = UUID("33333333-3333-3333-3333-333333333333")
SESSION_B = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
CONCEPT_ID = UUID("88888888-8888-8888-8888-888888888888")
LEARNING_OBJECT_ID = UUID("99999999-9999-9999-9999-999999999999")
REVIEW_STATE_ID = UUID("91919191-9191-9191-9191-919191919191")


def current_user(user_id=USER_A) -> CurrentUser:
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def mcq_activity(**overrides) -> SessionActivity:
    data = dict(
        id=ACTIVITY_ID, session_id=SESSION_A, concept_id=CONCEPT_ID, learning_object_id=LEARNING_OBJECT_ID,
        activity_type=ActivityType.MCQ, position=1, prompt_payload={"question": "Meaning?"},
        expected_response_payload={"correct_option": 0}, status="active",
    )
    data.update(overrides)
    return SessionActivity(**data)


class FakeSessions:
    def __init__(self, goal=None):
        self.owners = {SESSION_A: USER_A, SESSION_B: USER_B}
        self.goal = goal or {}

    def get_for_user(self, *, session_id, user_id):
        if self.owners.get(session_id) != user_id:
            return None
        return LearningSession(id=session_id, user_id=user_id, language_code="en", type="practice", goal=dict(self.goal))


class FakeActivities:
    def __init__(self, *rows):
        self.rows = {row.id: row for row in (rows or (mcq_activity(),))}

    def get_by_id(self, activity_id):
        return self.rows.get(activity_id)

    def set_status(self, activity_id, status):
        self.rows[activity_id] = self.rows[activity_id].model_copy(update={"status": status})


class FakeLearningObjects:
    def get_by_id(self, learning_object_id):
        if learning_object_id != LEARNING_OBJECT_ID:
            return None
        return LearningObject(
            id=LEARNING_OBJECT_ID, concept_id=CONCEPT_ID, video_id=uuid4(), transcript_segment_id=uuid4(),
            evidence_text="putting it off", start_ms=0, end_ms=1000)


class FakeConcepts:
    def get_by_id(self, concept_id):
        if concept_id != CONCEPT_ID:
            return None
        return Concept(
            id=CONCEPT_ID, language_code="en", type=ConceptType.PHRASAL_VERB, canonical_text="put something off",
            normalized_text="put something off", sense_key="to delay doing something")


class FakeExecution:
    """What the execution service tells the answer service: the shown question, or why there is none."""

    def __init__(self, activities: FakeActivities, sessions: FakeSessions):
        self.activities = activities
        self.sessions = sessions

    def get_execution(self, user, session_activity_id):
        row = self.activities.get_by_id(session_activity_id)
        if row is None or self.sessions.get_for_user(session_id=row.session_id, user_id=user.id) is None:
            raise ActivityExecutionError("activity_not_found")
        if takes_no_answer(row):
            raise ActivityClosedError(row.activity_type)
        execution = (MCQExecution(question="Meaning?", options=["delay", "cancel", "wear", "Không nhớ"])
                     if row.activity_type == ActivityType.MCQ else SimpleNamespace(kind=row.activity_type.value))
        return SimpleNamespace(activity=SimpleNamespace(activity_type=row.activity_type, execution=execution))


class FakeReviewStates:
    def __init__(self, state: ReviewState | None = None):
        self.state = state
        self.updates = []
        self.lock = Lock()

    def get_for_user(self, *, user_id, concept_id, review_mode):
        state = self.state
        if state and state.user_id == user_id and state.concept_id == concept_id and state.review_mode == review_mode:
            return state
        return None

    def update_scheduling_state(self, review_state):
        with self.lock:
            self.updates.append(review_state)
            self.state = review_state


class FakeReviewEvents:
    def __init__(self):
        self.events: list[ReviewEvent] = []


class FakeGradedAttempts:
    """The twin of `submit_graded_attempt`: all effects or none, idempotent by submission_id."""

    def __init__(self, activities: FakeActivities, sessions: FakeSessions, review_states: FakeReviewStates,
                 review_events: FakeReviewEvents, *, fail_before_commit: bool = False):
        self.activities = activities
        self.sessions = sessions
        self.review_states = review_states
        self.review_events = review_events
        self.fail_before_commit = fail_before_commit
        self.conflicts_to_raise = 0
        self.attempts: dict[UUID, Attempt] = {}
        self.target_events: list[dict] = []
        self.payloads: list[dict] = []
        self.lock = Lock()

    def get_by_submission_for_user(self, *, user_id, submission_id):
        return next((row for row in self.attempts.values()
                     if row.user_id == user_id and row.submission_id == submission_id), None)

    def submit_graded(self, payload):
        with self.lock:
            self.payloads.append(payload)
            user_id, activity_id = UUID(payload["user_id"]), UUID(payload["activity_id"])
            activity = self.activities.get_by_id(activity_id)
            if activity is None or self.sessions.get_for_user(session_id=activity.session_id, user_id=user_id) is None:
                raise AttemptOwnershipError("activity_not_found")
            stored = self.get_by_submission_for_user(user_id=user_id, submission_id=UUID(payload["submission_id"]))
            if stored is not None:
                if stored.activity_id != activity_id or stored.response_payload != payload["response_payload"]:
                    raise AttemptReconciliationConflict("submission_conflict")
                return self._receipt("reused", stored)
            if any(row.activity_id == activity_id and row.graded_at for row in self.attempts.values()):
                raise ActivityAlreadyAnswered("activity_answered")
            if activity.status != "active":
                raise AttemptActivityClosed("activity_closed")
            if self.fail_before_commit:
                raise RuntimeError("transaction failed before commit")
            if self.conflicts_to_raise:
                self.conflicts_to_raise -= 1
                raise GradedAttemptConflict("graded_attempt_conflict: review_state")
            transition = payload.get("review_transition")
            if transition:
                self._apply_transition(transition)
            event = payload.get("target_event")
            if event and not any(row["event_key"] == event["event_key"] for row in self.target_events):
                self.target_events.append(event)
            row = Attempt(
                id=UUID(payload["attempt_id"]), submission_id=UUID(payload["submission_id"]), activity_id=activity_id,
                user_id=user_id, response_payload=payload["response_payload"], outcome=payload["outcome"],
                score=payload["score"], graded_at=datetime.now(UTC), effects=payload["effects"], grader=payload["grader"])
            self.attempts[row.id] = row
            return self._receipt("created", row)

    @staticmethod
    def _receipt(status, row):
        return {"status": status, "attempt_id": str(row.id), "outcome": row.outcome, "score": row.score,
                "effects": row.effects}

    def _apply_transition(self, transition):
        target = ReviewState.model_validate(transition["review_state"])
        current = self.review_states.get_for_user(
            user_id=target.user_id, concept_id=target.concept_id, review_mode=target.review_mode)
        initial = transition.get("initial_review_state")
        if not (current is None and initial is not None and transition["expected_review_state_version"] == 0):
            if current is None or current.version != transition["expected_review_state_version"]:
                raise GradedAttemptConflict("graded_attempt_conflict: review_state")
        self.review_states.update_scheduling_state(target)
        self.review_events.events.append(ReviewEvent(**transition["review_event"]))


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeRung:
    def __init__(self):
        self.calls = []

    def refresh_rung(self, user_id, concept_id):
        self.calls.append((user_id, concept_id))


def make_answer_service(*, activity=None, activities=None, goal=None, state="existing", execution=None,
                        review_mode=ReviewMode.CONCEPT_TO_MEANING, fail_before_commit=False, with_review=True):
    """``state``: "existing" (a new card's first ReviewState is already there), "none" (no state yet)."""
    activities = activities or FakeActivities(*([activity] if activity else []))
    sessions = FakeSessions(goal)
    review_states = FakeReviewStates(
        initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID, review_mode=review_mode).model_copy(
            update={"id": REVIEW_STATE_ID}) if state == "existing" else None)
    review_events = FakeReviewEvents()
    attempts = FakeGradedAttempts(activities, sessions, review_states, review_events, fail_before_commit=fail_before_commit)
    rung = FakeRung()
    service = ActivityAnswerService(
        execution_service=execution or FakeExecution(activities, sessions), attempts=attempts, sessions=sessions,
        activities=activities, learning_objects=FakeLearningObjects(), concepts=FakeConcepts(),
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events,
                                         adapter=FSRSAdapter()) if with_review else None,
        rung=rung)
    return service, SimpleNamespace(
        attempts=attempts, activities=activities, sessions=sessions, review_states=review_states,
        review_events=review_events, rung=rung)

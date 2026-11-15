"""One-step graded answer (B4.2).

An answer to a Quick review, known-check or example-practice question is checked against the stored answer
key, mapped to a review grade, and stored in ONE atomic commit (`submit_graded_attempt`): the Attempt with its
outcome, the ReviewState / ReviewEvent change and, for Quick review, the usage-ladder event. Nothing in the
request decides the outcome. The first graded answer closes the activity; the same submission_id replays the
stored result.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.kernel.activity_types import ActivityType
from app.modules.activity.contracts import log_activity
from app.modules.assessment.application.ports import (
    ActivityAlreadyAnswered,
    ActivityExecutionPort,
    AttemptActivityClosed,
    AttemptOwnershipError,
    AttemptReconciliationConflict,
    ConceptReader,
    GradedAttemptConflict,
    GradedAttemptStore,
    LearningObjectReader,
    LearningSessionReader,
    ReviewSchedulingPort,
    RungRefresher,
    SessionActivityReader,
)
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.assessment.domain.evidence_policy import evaluate_activity_attempt, resolve_activity_policy
from app.modules.assessment.domain.models import Attempt, GradedAnswer
from app.modules.assessment.domain.quick_review import (
    QUICK_REVIEW_ORIGIN,
    is_quick_review,
    review_opportunity_open,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.contracts import (
    ActivityClosedError,
    ActivityExecutionError,
    LearningSession,
    MCQExecution,
    SessionActivity,
)
from app.modules.review.contracts import (
    ReviewUpdateContext,
    ReviewUpdatePolicy,
    initial_review_state,
    scheduling_snapshot,
    serialize_review_event_for_insert,
    ReviewEvent,
)

logger = logging.getLogger(__name__)

MAX_ANSWER_RETRIES = 3
GRADABLE_ACTIVITY_TYPES = {ActivityType.MCQ, ActivityType.CLOZE, ActivityType.DICTATION}
FIRST_STATE_ORIGINS = {"known_check", "example_practice", QUICK_REVIEW_ORIGIN}
FORBIDDEN_CLIENT_FIELDS = {
    "user_id", "session_id", "session_activity_id", "activity_id", "concept_id", "learning_object_id",
    "transcript_segment_id", "language", "language_code", "response_language", "activity_type", "relevance",
    "priority_score", "difficulty", "score", "correct", "correctness", "assessment", "evidence", "mastery",
    "skill", "skill_state", "review_state", "review_state_id", "review_mode", "review_rating", "rating",
    "is_correct", "fsrs", "expected_answer", "expected_response", "correct_option", "semantic_target",
    "expected_meaning", "confidence", "concept",
}


class AnswerError(ValueError):
    pass


class ActivityAnswerService:
    def __init__(
        self,
        *,
        execution_service: ActivityExecutionPort,
        attempts: GradedAttemptStore,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader | None = None,
        review_scheduler: ReviewSchedulingPort | None = None,
        rung: RungRefresher | None = None,
        learning_log=None,
    ):
        self.learning_log = learning_log  # the learning log (activity module); None = not recording
        self.execution_service = execution_service
        self.attempts = attempts
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.review_scheduler = review_scheduler
        self.rung = rung

    def answer(self, current_user: CurrentUser, session_activity_id: UUID, submission: AttemptSubmission) -> GradedAnswer:
        try:
            execution_result = self.execution_service.get_execution(current_user, session_activity_id)
        except ActivityClosedError:
            return self._replay_on_closed_activity(current_user, session_activity_id, submission)
        except ActivityExecutionError as exc:
            raise AnswerError(str(exc)) from exc
        shown = execution_result.activity
        if shown is None:
            raise AnswerError("activity_not_executable")
        if shown.activity_type not in GRADABLE_ACTIVITY_TYPES:
            raise AnswerError("unsupported_activity_type")
        _reject_client_fields(submission.client_metadata)
        _validate_raw_response(shown.activity_type, shown.execution, submission.raw_response)

        activity, session = self._authorized_activity(current_user, session_activity_id)
        concept_id, learning_object_id = self._ground(activity)
        attempt = Attempt(
            id=uuid4(), activity_id=activity.id, user_id=current_user.id, response_payload=submission.raw_response)
        policy = resolve_activity_policy(activity.activity_type)
        graded = evaluate_activity_attempt(policy, activity, attempt)
        if graded.status != "assessed" or graded.score is None:
            raise AnswerError("activity_not_gradable")

        last_conflict: Exception | None = None
        for _ in range(MAX_ANSWER_RETRIES):
            try:
                answer = self._commit(
                    current_user, submission, activity, session, attempt, graded.score, graded.evaluator_type,
                    concept_id, learning_object_id)
            except GradedAttemptConflict as exc:
                last_conflict = exc
                continue
            except AttemptReconciliationConflict as exc:
                raise AnswerError("submission_conflict") from exc
            except ActivityAlreadyAnswered as exc:
                raise AnswerError("activity_answered") from exc
            except AttemptActivityClosed as exc:
                raise AnswerError("activity_closed") from exc
            except AttemptOwnershipError as exc:
                raise AnswerError("activity_not_found") from exc
            except Exception as exc:
                raise AnswerError("attempt_persistence_unavailable") from exc
            if answer.status == "created" and is_quick_review(session) and self.rung is not None:
                self.rung.refresh_rung(current_user.id, concept_id)
            self._log(current_user, submission, activity, session, concept_id, answer)
            return answer
        raise AnswerError("attempt_persistence_unavailable") from last_conflict

    def _log(self, current_user: CurrentUser, submission: AttemptSubmission, activity: SessionActivity,
             session: LearningSession, concept_id: UUID, answer: GradedAnswer) -> None:
        """One log row per answered activity; the same submission_id (a retry, a replay) never adds a second."""
        if self.learning_log is None or self.concepts is None:
            return
        kind = {ActivityType.MCQ: "choice", ActivityType.CLOZE: "cloze"}.get(activity.activity_type, "dictation")
        try:
            concept = self.concepts.get_by_id(concept_id)
        except Exception:
            return
        if concept is None:
            return
        log_activity(self.learning_log, user_id=current_user.id, language_code=concept.language_code,
                     client_event_id=f"answer:{submission.submission_id}", kind=kind,
                     outcome="correct" if answer.outcome == "correct" else "incorrect", item_type="concept",
                     item_id=str(concept_id), score=round(answer.score * 100, 1),
                     source_type="review_deck" if is_quick_review(session) else None,
                     source_id=str(session.id) if is_quick_review(session) else None)

    def _commit(
        self,
        current_user: CurrentUser,
        submission: AttemptSubmission,
        activity: SessionActivity,
        session: LearningSession,
        attempt: Attempt,
        score: float,
        grader: str | None,
        concept_id: UUID,
        learning_object_id: UUID | None,
    ) -> GradedAnswer:
        outcome = "correct" if score >= 1 else "incorrect"
        quick_review = is_quick_review(session)
        if quick_review and self.review_scheduler is None:
            raise AnswerError("attempt_persistence_unavailable")
        review_transition = None
        if self.review_scheduler is not None:
            decision = ReviewUpdatePolicy().decide(ReviewUpdateContext(
                current_user_id=current_user.id,
                activity=activity,
                attempt=attempt,
                learning_session=_session_with_activity_review_provenance(session, activity),
                score=score,
                concept_id=concept_id,
                learning_object_id=learning_object_id,
            ))
            if decision.status.value == "update":
                review_transition = self._review_transition_payload(
                    decision,
                    allow_initial=session.type == "practice" and isinstance(session.goal, dict)
                    and session.goal.get("origin") in FIRST_STATE_ORIGINS,
                    opportunity=activity if quick_review else None,
                )
        payload: dict[str, Any] = {
            "user_id": str(current_user.id),
            "activity_id": str(activity.id),
            "submission_id": str(submission.submission_id),
            "attempt_id": str(attempt.id),
            "response_payload": submission.raw_response,
            "started_at": submission.started_at.isoformat() if submission.started_at else None,
            "submitted_at": (submission.submitted_at or datetime.now(UTC)).isoformat(),
            "duration_ms": submission.duration_ms,
            "client_metadata": submission.client_metadata,
            "outcome": outcome,
            "score": score,
            "effects": "review_state" if review_transition else ("practice_only" if quick_review else "none"),
            "grader": grader,
        }
        if review_transition:
            payload["review_transition"] = review_transition
        if quick_review:
            # Choice is recognition; filling the blank is recall. Store evidence with the answer.
            payload["target_event"] = {
                "concept_id": str(concept_id),
                "kind": "recall" if activity.activity_type == ActivityType.CLOZE else "recognition",
                "outcome": outcome,
                "event_key": f"quick_review:{attempt.id}",
            }
        stored = self.attempts.submit_graded(payload)
        return GradedAnswer(
            status=stored["status"], attempt_id=UUID(str(stored["attempt_id"])), outcome=stored["outcome"],
            score=float(stored["score"]), effects=stored["effects"])

    def _review_transition_payload(self, decision, *, allow_initial: bool, opportunity=None) -> dict | None:
        """``opportunity``: the Quick review activity; its answer applies only to the exact review
        opportunity it was issued for (re-checked on every CAS retry, which reloads the state)."""
        state = self.review_scheduler.review_states.get_for_user(
            user_id=decision.user_id, concept_id=decision.concept_id, review_mode=decision.review_mode)
        if opportunity is not None and not review_opportunity_open(opportunity, state):
            return None
        create_initial = state is None and allow_initial
        if create_initial:
            state = initial_review_state(
                user_id=decision.user_id, concept_id=decision.concept_id, review_mode=decision.review_mode,
            ).model_copy(update={"id": uuid4()})
        if state is None or state.id is None:
            raise AnswerError("attempt_persistence_unavailable")
        transition = self.review_scheduler.adapter.apply(review_state=state, grade=decision.grade)
        event = ReviewEvent(
            review_state_id=state.id,
            attempt_id=decision.attempt_id,
            review_mode=decision.review_mode,
            rating=decision.grade,
            previous_scheduling_state=scheduling_snapshot(transition.previous_state),
            resulting_scheduling_state=scheduling_snapshot(transition.review_state),
            reviewed_at=transition.reviewed_at,
            provenance=decision.provenance,
        )
        payload = {
            "expected_review_state_version": state.version,
            "review_state": transition.review_state.model_dump(mode="json", by_alias=True),
            "review_event": serialize_review_event_for_insert(event),
        }
        if create_initial:
            payload["initial_review_state"] = state.model_dump(mode="json", by_alias=True)
        return payload

    def _replay_on_closed_activity(
        self, current_user: CurrentUser, session_activity_id: UUID, submission: AttemptSubmission,
    ) -> GradedAnswer:
        """A closed question takes no new answer, but an answer stored earlier under the same key (receipt
        lost, question closed since) is still its receipt. Read-only: nothing is written here."""
        try:
            stored = self.attempts.get_by_submission_for_user(
                user_id=current_user.id, submission_id=submission.submission_id)
        except Exception as exc:
            raise AnswerError("attempt_persistence_unavailable") from exc
        if stored is None or stored.graded_at is None:
            raise AnswerError("activity_closed")
        if stored.activity_id != session_activity_id or _canonical(stored.response_payload) != _canonical(
                submission.raw_response):
            raise AnswerError("submission_conflict")
        return GradedAnswer(
            status="reused", attempt_id=stored.id, outcome=stored.outcome, score=stored.score, effects=stored.effects)

    def _authorized_activity(self, current_user: CurrentUser, activity_id: UUID) -> tuple[SessionActivity, LearningSession]:
        activity = self.activities.get_by_id(activity_id)
        if activity is None:
            raise AnswerError("activity_not_found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise AnswerError("activity_not_found")
        if activity.status != "active" or not activity.prompt_payload:
            raise AnswerError("Activity is not materialized for assessment")
        return activity, session

    def _ground(self, activity: SessionActivity) -> tuple[UUID, UUID | None]:
        """The Concept (and occurrence, if any) the answer is about, rechecked from stored rows."""
        if activity.learning_object_id is None and (activity.example_sentence_id is not None or _is_meaning_form(activity)):
            # M1 S7d: a Quick review meaning question or an example practice is
            # grounded to a Concept (and an ExampleSentence), with no LearningObject.
            if activity.concept_id is None:
                raise AnswerError("Activity is not grounded to a Concept")
            if self.concepts is not None and self.concepts.get_by_id(activity.concept_id) is None:
                raise AnswerError("Concept not found for activity")
            return activity.concept_id, None
        if activity.learning_object_id is None:
            raise AnswerError("Activity is not grounded to a LearningObject")
        learning_object = self.learning_objects.get_by_id(activity.learning_object_id)
        if learning_object is None:
            raise AnswerError("LearningObject not found for activity")
        concept_id = activity.concept_id or learning_object.concept_id
        if concept_id is None:
            raise AnswerError("Activity is not grounded to a Concept")
        if activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise AnswerError("Activity concept does not match LearningObject concept")
        if self.concepts is not None and self.concepts.get_by_id(concept_id) is None:
            raise AnswerError("Concept not found for activity")
        return concept_id, learning_object.id


def _validate_raw_response(activity_type: ActivityType, execution: Any, raw_response: dict[str, Any]) -> None:
    if activity_type == ActivityType.MCQ:
        if not isinstance(execution, MCQExecution):
            raise AnswerError("invalid_activity_execution")
        selected_option = raw_response.get("selected_option")
        if not isinstance(selected_option, int) or isinstance(selected_option, bool):
            raise AnswerError("malformed_raw_response")
        if selected_option < 0 or selected_option >= len(execution.options):
            raise AnswerError("malformed_raw_response")
    else:  # cloze, dictation
        text = raw_response.get("text")
        if not isinstance(text, str) or not text.strip():
            raise AnswerError("malformed_raw_response")
    _reject_client_fields(raw_response)


def _reject_client_fields(payload: dict[str, Any]) -> None:
    if FORBIDDEN_CLIENT_FIELDS.intersection(payload):
        raise AnswerError("malformed_raw_response")


def _canonical(payload: Any) -> str:
    """Same answer = same JSON value; key order is irrelevant, as in the RPC's JSONB comparison."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _is_meaning_form(activity: SessionActivity) -> bool:
    """The stored Quick review form without a sentence (its provenance names no source sentence)."""
    provenance = ((activity.prompt_payload or {}).get("_materialization") or {}).get("provenance")
    return (isinstance(provenance, dict) and provenance.get("question_form") == "meaning"
            and provenance.get("source_concept_id") == str(activity.concept_id)
            and not provenance.get("source_example_sentence_id") and not provenance.get("source_learning_object_id"))


def _session_with_activity_review_provenance(session: LearningSession, activity: SessionActivity) -> LearningSession:
    session_copy = session.model_copy(deep=True)
    object.__setattr__(session_copy, "_review_activity", activity)
    return session_copy

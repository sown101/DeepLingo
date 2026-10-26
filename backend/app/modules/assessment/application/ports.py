"""Ports the assessment module consumes (ADR-015).

Each Protocol lists only the methods assessment calls. bootstrap/wiring/assessment.py
passes the concrete repositories/services, which satisfy them structurally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.modules.assessment.domain.models import Attempt
from app.modules.content.contracts import Concept, LearningObject
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.contracts import ActivityExecutionResult, LearningSession, SessionActivity
from app.modules.review.contracts import ReviewGrade, ReviewMode, ReviewState


# --- Assessment-owned persistence ----------------------------------------------

class AttemptReconciliationConflict(ValueError):
    pass


class AttemptOwnershipError(ValueError):
    pass


class AttemptActivityClosed(ValueError):
    """The owned activity no longer takes new answers (e.g. a skipped Quick review question)."""


class ActivityAlreadyAnswered(ValueError):
    """The first graded answer closes the activity (B4.2, D4)."""


class GradedAttemptConflict(ValueError):
    """A review-state compare-and-swap lost a race; the caller recomputes the transition and retries."""


class AttemptActivityReader(Protocol):
    """Submission timestamps of one learner's own Attempts (practice calendar)."""

    def list_submitted_at_since(self, *, user_id: UUID, since: datetime) -> list[datetime]: ...


class GradedAttemptStore(Protocol):
    def submit_graded(self, payload: dict) -> dict:
        """The one atomic `submit_graded_attempt` commit; returns its status, attempt_id, outcome, score, effects."""

    def get_by_submission_for_user(self, *, user_id: UUID, submission_id: UUID) -> Attempt | None: ...


# --- Learning reads -----------------------------------------------------------

class SessionActivityReader(Protocol):
    def get_by_id(self, activity_id: UUID) -> SessionActivity | None: ...


class LearningSessionReader(Protocol):
    def get_for_user(self, *, session_id: UUID, user_id: UUID) -> LearningSession | None: ...


class ActivityExecutionPort(Protocol):
    def get_execution(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityExecutionResult: ...


# --- Content reads ------------------------------------------------------------

class ConceptReader(Protocol):
    def get_by_id(self, concept_id) -> Concept | None: ...


class LearningObjectReader(Protocol):
    def get_by_id(self, learning_object_id: UUID) -> LearningObject | None: ...


# --- Usage ladder (L1a) -------------------------------------------------------

class RungRefresher(Protocol):
    """The ladder event of a graded Quick review answer is stored inside the atomic commit; the Concept's
    stored rung is only a projection of its events and is refreshed after it. Never raises."""

    def refresh_rung(self, user_id: UUID, concept_id: UUID) -> None: ...


# --- Review scheduling --------------------------------------------------------

class _ReviewStateLookup(Protocol):
    def get_for_user(self, *, user_id: UUID, concept_id: UUID, review_mode: ReviewMode = ...) -> ReviewState | None: ...


class _ReviewTransition(Protocol):
    previous_state: ReviewState
    review_state: ReviewState
    reviewed_at: object


class _SchedulingAlgorithm(Protocol):
    def apply(self, *, review_state: ReviewState, grade: ReviewGrade) -> _ReviewTransition: ...


class ReviewSchedulingPort(Protocol):
    """Review's ReviewState lookup and FSRS adapter; the atomic commit stores the transition."""

    review_states: _ReviewStateLookup
    adapter: _SchedulingAlgorithm

"""Ports the assessment module consumes (ADR-015).

Each Protocol lists only the methods assessment calls. bootstrap/wiring/assessment.py
passes the concrete repositories/services, which satisfy them structurally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel

from app.modules.assessment.domain.application_commit import AssessmentApplicationCommit, AssessmentApplicationResult
from app.modules.assessment.domain.models import Assessment, Attempt
from app.modules.content.contracts import Concept, LearningObject, TranscriptSegment, VideoTranscript
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.contracts import ConceptMastery, LearnerSkillState
from app.modules.learning.contracts import ActivityExecutionResult, LearningSession, SessionActivity
from app.modules.review.contracts import ReviewGrade, ReviewMode, ReviewState


# --- Assessment-owned persistence ----------------------------------------------

class AttemptReconciliationConflict(ValueError):
    pass


class AttemptOwnershipError(ValueError):
    pass


class AttemptActivityClosed(ValueError):
    """The owned activity no longer takes new answers (e.g. a skipped Quick review question)."""


class AssessmentApplicationConflict(ValueError):
    pass


class AuthoritativeAssessmentWrite(BaseModel):
    assessment: Assessment
    created: bool


class AttemptActivityReader(Protocol):
    """Submission timestamps of one learner's own Attempts (practice calendar)."""

    def list_submitted_at_since(self, *, user_id: UUID, since: datetime) -> list[datetime]: ...


class AttemptStore(Protocol):
    def get_for_user(self, *, attempt_id: UUID, user_id: UUID) -> Attempt | None: ...

    def create_or_reconcile_attempt(self, data: dict) -> tuple[Attempt, bool]: ...

    def get_by_submission_for_user(self, *, user_id: UUID, submission_id: UUID) -> Attempt | None: ...


class AssessmentStore(Protocol):
    def get_first_for_attempt(self, attempt_id: UUID) -> Assessment | None: ...

    def insert_authoritative_for_attempt(self, data: dict) -> AuthoritativeAssessmentWrite: ...


class AssessmentApplicationStore(Protocol):
    """Atomic RPC commit of Assessment effects (mastery, skills, review, application)."""

    def apply(self, commit: AssessmentApplicationCommit) -> AssessmentApplicationResult: ...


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


class TranscriptSegmentReader(Protocol):
    def get_by_id(self, segment_id: UUID) -> TranscriptSegment | None: ...


class VideoTranscriptReader(Protocol):
    def get_by_id(self, transcript_id: UUID) -> VideoTranscript | None: ...


# --- Learner state (read to compute the targets of the atomic application) ------

class ConceptMasteryStore(Protocol):
    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None: ...


class SkillStateStore(Protocol):
    def get_for_user(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState | None: ...


# --- Usage ladder (L1a) -------------------------------------------------------

class RecognitionRecorder(Protocol):
    """Learner's target events: a graded Quick review answer is one `recognition` event. It is stored
    after the atomic application, never raises, and is idempotent per attempt."""

    def record_recognition(self, user_id: UUID, concept_id: UUID, *, correct: bool, attempt_id: UUID) -> None: ...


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
    """Review's ReviewState lookup and FSRS adapter; the atomic application commits the transition."""

    review_states: _ReviewStateLookup
    adapter: _SchedulingAlgorithm

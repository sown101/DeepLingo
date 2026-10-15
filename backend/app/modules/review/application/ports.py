"""Ports the review module consumes (ADR-015).

Each Protocol lists only the methods review calls. bootstrap/wiring/review.py
passes the concrete repositories/services, which satisfy them structurally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.modules.assessment.contracts import Assessment, AssessmentApplicationResult, Attempt
from app.modules.content.contracts import (
    Concept,
    LearningObject,
    SegmentRomanization,
    SegmentTranslation,
    TranscriptSegment,
    Video,
    VideoTranscript,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.contracts import ConceptMastery, LearnerSkillState, UserLanguagePreference
from app.modules.learning.contracts import (
    ActivityExecutionResult,
    ActivityGenerationRequest,
    ActivityGenerationResult,
    ActivityPersistenceResult,
    ActivityValidationResult,
    GeneratedActivity,
    LearningSession,
    PersistActivityRequest,
    SessionActivity,
)
from app.modules.review.domain.materialization import ReviewMaterializationReservation
from app.modules.review.domain.models import ReviewEvent, ReviewGrade, ReviewMode, ReviewState
from app.modules.review.domain.scheduling import FSRSTransition


# --- Review-owned persistence -------------------------------------------------

class ReviewStateStore(Protocol):
    def get_for_user(
        self,
        *,
        user_id: UUID,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> ReviewState | None: ...

    def list_available_for_user(self, *, user_id: UUID, due_at: datetime, limit: int = 50) -> list[ReviewState]: ...

    def create_initial_for_user(
        self,
        *,
        user_id: UUID,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
        due_at: datetime | None = None,
    ) -> ReviewState: ...

    def update_scheduling_state(self, review_state: ReviewState) -> ReviewState: ...


class ReviewScheduleReader(Protocol):
    """Due dates and modes of one learner's ReviewStates due before ``until``."""

    def list_due_schedule_for_user(self, *, user_id: UUID, until: datetime) -> list[tuple[datetime, ReviewMode]]: ...


class ReviewEventStore(Protocol):
    def get_for_assessment(self, *, assessment_id: UUID) -> ReviewEvent | None: ...

    def append(self, event: ReviewEvent) -> ReviewEvent: ...


class ReviewMaterializationStore(Protocol):
    def reserve(self, payload: dict[str, Any]) -> ReviewMaterializationReservation: ...

    def mark_active(
        self, *, materialization_id: UUID, user_id: UUID, session_activity_id: UUID,
    ) -> ReviewMaterializationReservation: ...

    def mark_failed(
        self, *, materialization_id: UUID, user_id: UUID, session_activity_id: UUID, reason: str,
    ) -> ReviewMaterializationReservation: ...

    def get_for_session_activity(
        self, *, user_id: UUID, session_activity_id: UUID,
    ) -> ReviewMaterializationReservation | None: ...

    def list_for_session(
        self, *, user_id: UUID, learning_session_id: UUID,
    ) -> list[ReviewMaterializationReservation]: ...


class SchedulingAlgorithm(Protocol):
    """FSRS math lives only in the infrastructure FSRSAdapter (ADR-007)."""

    def apply(self, *, review_state: ReviewState, grade: ReviewGrade) -> FSRSTransition: ...


# --- Content reads ------------------------------------------------------------

class ConceptReader(Protocol):
    def get_by_id(self, concept_id) -> Concept | None: ...


class LearningObjectReader(Protocol):
    def list_for_concept(self, concept_id: UUID) -> list[LearningObject]: ...


class TranscriptSegmentReader(Protocol):
    def get_by_id(self, segment_id: UUID) -> TranscriptSegment | None: ...


class VideoTranscriptReader(Protocol):
    def get_by_id(self, transcript_id: UUID) -> VideoTranscript | None: ...


class VideoReader(Protocol):
    def get_by_id(self, video_id: UUID) -> Video | None: ...


class SegmentTranslationReader(Protocol):
    def get_by_segment_language(self, transcript_segment_id, language_code: str) -> SegmentTranslation | None: ...


class SegmentRomanizationReader(Protocol):
    def list_for_segment(self, transcript_segment_id) -> list[SegmentRomanization]: ...


# --- Learner reads ------------------------------------------------------------

class ConceptMasteryReader(Protocol):
    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None: ...


class LearnerSkillStateReader(Protocol):
    def get_for_user(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState | None: ...


class LanguagePreferenceReader(Protocol):
    def list_for_user(self, user_id: UUID) -> list[UserLanguagePreference]: ...


# --- Learning sessions and activity pipeline ------------------------------------

class LearningSessionStore(Protocol):
    def get_for_user(self, *, session_id: UUID, user_id: UUID) -> LearningSession | None: ...

    def start_or_resume_review_session(
        self, *, user_id: UUID, language_code: str, goal: dict, max_items: int,
    ) -> tuple[LearningSession, bool]: ...

    def update_status_for_user(self, *, session_id: UUID, user_id: UUID, status: str) -> LearningSession | None: ...


class SessionActivityReader(Protocol):
    def list_for_session(self, session_id: UUID) -> list[SessionActivity]: ...


class ActivityGenerationPort(Protocol):
    def build_request(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityGenerationRequest: ...

    def generate(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityGenerationResult: ...


class ActivityValidationPort(Protocol):
    def validate(
        self, current_user: CurrentUser, session_activity_id: UUID, generated_activity: GeneratedActivity,
    ) -> ActivityValidationResult: ...


class ActivityPersistencePort(Protocol):
    def persist(
        self, current_user: CurrentUser, session_activity_id: UUID, request: PersistActivityRequest,
    ) -> ActivityPersistenceResult: ...


class ActivityExecutionPort(Protocol):
    def get_execution(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityExecutionResult: ...


# --- Assessment completion reads ------------------------------------------------

class AttemptReader(Protocol):
    def list_for_activity_user(self, *, activity_id: UUID, user_id: UUID) -> list[Attempt]: ...


class AssessmentReader(Protocol):
    def get_first_for_attempt(self, attempt_id: UUID) -> Assessment | None: ...


class AssessmentApplicationReader(Protocol):
    def get_for_assessment(self, *, assessment_id: UUID, user_id: UUID) -> AssessmentApplicationResult | None: ...

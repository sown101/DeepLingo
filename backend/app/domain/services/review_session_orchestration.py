from __future__ import annotations

from uuid import UUID

from app.domain.models.activity_execution import ActivityExecutionResult
from app.modules.identity.contracts import CurrentUser
from app.domain.models.review import (
    ReviewCandidateStatus,
    ReviewSelectionRequest,
    SelectedReviewCandidate,
)
from app.domain.models.review_materialization import ReviewMaterializationStatus
from app.domain.models.review_session import (
    ReviewQueuePreview,
    ReviewQueuePreviewItem,
    ReviewSessionActivitySummary,
    ReviewSessionNextResult,
    ReviewSessionProgress,
    ReviewSessionStartRequest,
    ReviewSessionStartResult,
    ReviewSessionState,
    ReviewSessionStatus,
)
from app.domain.services.activity_execution import ActivityExecutionError, ExecutionDeliveryService
from app.domain.services.review_activity_materialization import (
    ReviewActivityMaterializationError,
    ReviewActivityMaterializationService,
)
from app.domain.services.review_selection import ReviewSelectionError, ReviewSelectionService
from app.repositories.v3.assessment_applications import AssessmentApplicationRepository
from app.repositories.v3.assessments import AssessmentRepository
from app.repositories.v3.attempts import AttemptRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.review_materializations import ReviewMaterializationRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository


REVIEW_SESSION_ORCHESTRATION_VERSION = "5h1-review-session-orchestration"
MAX_START_RETRIES = 2


class ReviewSessionOrchestrationError(ValueError):
    pass


class ReviewSessionOrchestrationService:
    def __init__(
        self,
        *,
        selection: ReviewSelectionService,
        materialization: ReviewActivityMaterializationService,
        execution: ExecutionDeliveryService,
        sessions: LearningSessionRepository,
        activities: SessionActivityRepository,
        materializations: ReviewMaterializationRepository,
        attempts: AttemptRepository,
        assessments: AssessmentRepository,
        assessment_applications: AssessmentApplicationRepository,
        language_preferences: UserLanguagePreferenceRepository,
    ):
        self.selection = selection
        self.materialization = materialization
        self.execution = execution
        self.sessions = sessions
        self.activities = activities
        self.materializations = materializations
        self.attempts = attempts
        self.assessments = assessments
        self.assessment_applications = assessment_applications
        self.language_preferences = language_preferences

    def preview_queue(self, current_user: CurrentUser, request: ReviewSessionStartRequest) -> ReviewQueuePreview:
        language_code = self._target_language_code(current_user, request)
        selected = self._selected_candidates(current_user, request.max_items)
        language_scoped = [item for item in selected if item.candidate_status and self._candidate_language(item) == language_code]
        counts = _counts(language_scoped)
        return ReviewQueuePreview(
            available_count=len(language_scoped),
            due_count=counts[ReviewCandidateStatus.DUE],
            overdue_count=counts[ReviewCandidateStatus.OVERDUE],
            new_count=counts[ReviewCandidateStatus.NEW],
            preview=[
                ReviewQueuePreviewItem(
                    concept_id=item.concept_id,
                    review_mode=item.review_mode,
                    status=item.candidate_status,
                    language_code=language_code,
                )
                for item in language_scoped[: min(5, len(language_scoped))]
                if item.candidate_status is not None
            ],
            metadata={
                "round": "5H-1",
                "queue": "ephemeral",
                "authoritative_for_start": False,
                "selection_recomputed_on_start": True,
                "internal_ranking_values_exposed": False,
            },
        )

    def start_or_resume(
        self,
        current_user: CurrentUser,
        request: ReviewSessionStartRequest,
    ) -> ReviewSessionStartResult:
        language_code = self._target_language_code(current_user, request)
        for _attempt in range(1, MAX_START_RETRIES + 2):
            existing_state = self._resume_existing_incomplete_session(current_user, language_code)
            if existing_state is not None:
                return ReviewSessionStartResult(**existing_state.model_dump(), created=False)

            selected = self._selected_candidates(current_user, request.max_items)
            selected = [item for item in selected if self._candidate_language(item) == language_code]
            if not selected:
                return _empty_start_result()

            session, created = self.sessions.start_or_resume_review_session(
                user_id=current_user.id,
                language_code=language_code,
                goal={
                    "origin": "review",
                    "session_policy_version": REVIEW_SESSION_ORCHESTRATION_VERSION,
                    "max_items": request.max_items,
                    "target_language_code": language_code,
                    "materialization": "hybrid_lazy",
                },
                max_items=request.max_items,
            )
            existing = self.activities.list_for_session(session.id)
            if existing:
                state = self.next_activity(current_user, session.id)
                if state.status == ReviewSessionStatus.COMPLETED:
                    continue
                return ReviewSessionStartResult(**state.model_dump(), created=False)

            reserved_count = self._reserve_selected_with_retry(current_user, session.id, selected, request, language_code)
            if reserved_count == 0:
                self.sessions.update_status_for_user(session_id=session.id, user_id=current_user.id, status="completed")
                return _empty_start_result()

            state = self.next_activity(current_user, session.id)
            return ReviewSessionStartResult(**state.model_dump(), created=created)

        raise ReviewSessionOrchestrationError("Unable to start review session after completion reconciliation")

    def get_state(self, current_user: CurrentUser, session_id: UUID) -> ReviewSessionState:
        session = self._get_review_session(current_user, session_id)
        activities = self.activities.list_for_session(session.id)
        materializations = {
            item.session_activity_id: item
            for item in self.materializations.list_for_session(user_id=current_user.id, learning_session_id=session.id)
        }
        summaries = [
            self._activity_summary(current_user, activity, materializations.get(activity.id))
            for activity in activities
        ]
        progress = _progress(summaries)
        status = ReviewSessionStatus.COMPLETED if progress.total > 0 and progress.remaining == 0 else ReviewSessionStatus.ACTIVE
        if status == ReviewSessionStatus.COMPLETED and session.status != "completed":
            updated = self.sessions.update_status_for_user(session_id=session.id, user_id=current_user.id, status="completed")
            session = updated or session.model_copy(update={"status": "completed"})
        return ReviewSessionState(
            status=status,
            session=session,
            progress=progress,
            activities=summaries,
            metadata={
                "round": "5H-1",
                "completion": "derived_from_assessment_applications",
                "expected_answers_exposed": False,
            },
        )

    def next_activity(self, current_user: CurrentUser, session_id: UUID) -> ReviewSessionNextResult:
        state = self.get_state(current_user, session_id)
        if state.status == ReviewSessionStatus.COMPLETED:
            return ReviewSessionNextResult(**state.model_dump())

        next_summary = next((item for item in state.activities if not item.completed and not item.failed), None)
        if next_summary is None:
            return ReviewSessionNextResult(**state.model_dump())
        try:
            if next_summary.ready:
                execution = self.execution.get_execution(current_user, next_summary.session_activity_id)
            else:
                execution = self.materialization.materialize_reserved_activity(
                    current_user,
                    next_summary.session_activity_id,
                )
        except (ActivityExecutionError, ReviewActivityMaterializationError) as exc:
            failed_state = state.model_dump()
            failed_state["status"] = ReviewSessionStatus.MATERIALIZATION_FAILED
            failed_state["messages"] = [str(exc)]
            return ReviewSessionNextResult(**failed_state)
        refreshed = self.get_state(current_user, session_id)
        return ReviewSessionNextResult(
            **refreshed.model_dump(exclude={"current_activity"}),
            current_activity=_client_safe_execution(execution),
        )

    def _resume_existing_incomplete_session(
        self,
        current_user: CurrentUser,
        language_code: str,
    ) -> ReviewSessionNextResult | None:
        for session in self.sessions.list_active_5h_review_for_user_language(
            user_id=current_user.id,
            language_code=language_code,
            policy_version=REVIEW_SESSION_ORCHESTRATION_VERSION,
        ):
            state = self.next_activity(current_user, session.id)
            if state.status != ReviewSessionStatus.COMPLETED:
                return state
        return None

    def _reserve_selected_with_retry(
        self,
        current_user: CurrentUser,
        session_id: UUID,
        selected: list[SelectedReviewCandidate],
        request: ReviewSessionStartRequest,
        language_code: str,
    ) -> int:
        reserved_count = 0
        for attempt in range(1, MAX_START_RETRIES + 1):
            reserved_count = self._reserve_batch(current_user, session_id, selected)
            if reserved_count:
                break
            if attempt < MAX_START_RETRIES:
                selected = [
                    item
                    for item in self._selected_candidates(current_user, request.max_items)
                    if self._candidate_language(item) == language_code
                ]
        return reserved_count

    def _reserve_batch(
        self,
        current_user: CurrentUser,
        session_id: UUID,
        selected: list[SelectedReviewCandidate],
    ) -> int:
        reserved_count = 0
        for selected_candidate in selected:
            try:
                reservation = self.materialization.reserve_for_selected(
                    current_user,
                    selected_candidate,
                    learning_session_id=session_id,
                    position=reserved_count + 1,
                )
            except ReviewActivityMaterializationError:
                continue
            if reservation.learning_session_id != session_id:
                continue
            reserved_count += 1
        return reserved_count

    def _selected_candidates(self, current_user: CurrentUser, max_items: int) -> list[SelectedReviewCandidate]:
        try:
            result = self.selection.select_for_user(current_user, ReviewSelectionRequest(max_candidates=max_items))
        except ReviewSelectionError as exc:
            raise ReviewSessionOrchestrationError(str(exc)) from exc
        return result.selected

    def _target_language_code(self, current_user: CurrentUser, request: ReviewSessionStartRequest) -> str:
        preferences = self.language_preferences.list_for_user(current_user.id)
        if request.target_language_code is not None:
            if not any(item.language_code == request.target_language_code for item in preferences):
                raise ReviewSessionOrchestrationError("Current user has no language preference for requested language")
            return request.target_language_code
        primary = next((item for item in preferences if item.is_primary), None)
        if primary is not None:
            return primary.language_code
        if preferences:
            return preferences[0].language_code
        raise ReviewSessionOrchestrationError("Current user has no language preferences")

    def _candidate_language(self, selected: SelectedReviewCandidate) -> str:
        return str(getattr(selected, "language_code", "") or "").strip().casefold() or "en"

    def _get_review_session(self, current_user: CurrentUser, session_id: UUID):
        session = self.sessions.get_for_user(session_id=session_id, user_id=current_user.id)
        if session is None or session.type != "review":
            raise ReviewSessionOrchestrationError("Review session not found for current user")
        return session

    def _activity_summary(self, current_user: CurrentUser, activity, materialization) -> ReviewSessionActivitySummary:
        completed = self._has_committed_assessment_application(current_user, activity.id)
        failed = activity.status == "skipped"
        if materialization is not None and materialization.status == ReviewMaterializationStatus.FAILED:
            failed = False
        review_mode = None
        if activity.review_origin and activity.review_mode:
            review_mode = activity.review_mode
        elif materialization is not None:
            review_mode = materialization.review_mode
        return ReviewSessionActivitySummary(
            session_activity_id=activity.id,
            position=activity.position,
            status=activity.status,
            activity_type=activity.activity_type,
            review_mode=review_mode,
            concept_id=activity.concept_id,
            learning_object_id=activity.learning_object_id,
            ready=activity.status == "active" and bool(activity.prompt_payload),
            completed=completed,
            failed=failed,
        )

    def _has_committed_assessment_application(self, current_user: CurrentUser, activity_id: UUID) -> bool:
        attempts = self.attempts.list_for_activity_user(activity_id=activity_id, user_id=current_user.id)
        for attempt in attempts:
            if attempt.id is None:
                continue
            assessment = self.assessments.get_first_for_attempt(attempt.id)
            if assessment is not None and assessment.id is not None:
                if self.assessment_applications.get_for_assessment(
                    assessment_id=assessment.id,
                    user_id=current_user.id,
                ):
                    return True
        return False


def _counts(items: list[SelectedReviewCandidate]) -> dict[ReviewCandidateStatus, int]:
    return {status: sum(1 for item in items if item.candidate_status == status) for status in ReviewCandidateStatus}


def _progress(summaries: list[ReviewSessionActivitySummary]) -> ReviewSessionProgress:
    completed = sum(1 for item in summaries if item.completed)
    failed = sum(1 for item in summaries if item.failed)
    ready = sum(1 for item in summaries if item.ready and not item.completed)
    total = len(summaries)
    remaining = max(total - completed - failed, 0)
    current = next((item.position for item in summaries if not item.completed and not item.failed), None)
    return ReviewSessionProgress(
        total=total,
        completed=completed,
        pending=sum(1 for item in summaries if not item.ready and not item.completed and not item.failed),
        ready=ready,
        failed=failed,
        remaining=remaining,
        current_position=current,
    )


def _empty_start_result() -> ReviewSessionStartResult:
    return ReviewSessionStartResult(
        status=ReviewSessionStatus.NOTHING_DUE,
        session=None,
        progress=ReviewSessionProgress(total=0, completed=0, pending=0, ready=0, failed=0, remaining=0),
        metadata={
            "round": "5H-1",
            "queue": "empty",
            "session_created": False,
        },
    )


def _client_safe_execution(result: ActivityExecutionResult) -> ActivityExecutionResult:
    forbidden = {
        "review_materialization_id",
        "review_state_id",
        "source_review_state_id",
        "source_review_state_version",
        "review_provenance_version",
        "candidate_score",
        "score",
        "fsrs",
        "validator",
        "validation",
        "llm",
        "model",
        "expected_response_payload",
        "expected_answer",
        "correct_answer",
        "correct_option",
    }
    metadata = {
        key: value
        for key, value in result.metadata.items()
        if key not in forbidden and "provenance" not in key.casefold()
    }
    return result.model_copy(update={"metadata": metadata})

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.modules.learning.contracts import (
    ActivityPersistenceStatus,
    PersistActivityRequest,
    ActivityValidationStatus,
    ActivityExecutionError,
    ActivityGenerationError,
    ActivityPersistenceError,
    validate_canonical_materialization,
    ActivityValidationError,
)
from app.kernel.activity_types import ActivityType
from app.modules.identity.contracts import CurrentUser
from app.modules.review.domain.models import (
    ReviewActivityPlan,
    ReviewActivityPlanReason,
    ReviewActivityPlanStatus,
    ReviewContext,
    ReviewContextResolutionStatus,
    ReviewMode,
    SelectedReviewCandidate,
)
from app.modules.review.domain.materialization import (
    ReviewMaterializationReservation,
    ReviewMaterializationStatus,
)
from app.modules.review.application.activity_mapping import (
    ReviewActivityMapper,
    ReviewActivityMappingError,
)
from app.modules.review.application.context import ReviewContextResolutionError
from app.modules.review.application.ports import (
    ActivityExecutionPort,
    ActivityGenerationPort,
    ActivityPersistencePort,
    ActivityValidationPort,
    LearningSessionStore,
    ReviewMaterializationStore,
    ReviewStateStore,
    SessionActivityReader,
)


REVIEW_ACTIVITY_MATERIALIZATION_VERSION = "review-activity-materialization-v2"
REVIEW_PROVENANCE_VERSION = "review-provenance-v2"
EXECUTABLE_REVIEW_MAPPINGS = {
    ReviewMode.CONCEPT_TO_MEANING: ActivityType.MCQ,
    ReviewMode.MEANING_TO_CONCEPT: ActivityType.CLOZE,
    ReviewMode.AUDIO_TO_TEXT: ActivityType.DICTATION,
    ReviewMode.TEXT_TO_MEANING: ActivityType.TRANSLATION,
    ReviewMode.PRODUCTION_PROMPT: ActivityType.SENTENCE_BUILD,
}


class ReviewActivityMaterializationError(ValueError):
    pass


class ReviewActivityMaterializationService:
    def __init__(
        self,
        *,
        mapper: ReviewActivityMapper,
        sessions: LearningSessionStore,
        activities: SessionActivityReader,
        review_states: ReviewStateStore,
        materializations: ReviewMaterializationStore,
        generation_service: ActivityGenerationPort,
        validation_service: ActivityValidationPort,
        persistence_service: ActivityPersistencePort,
        execution_service: ActivityExecutionPort,
    ):
        self.mapper = mapper
        self.sessions = sessions
        self.activities = activities
        self.review_states = review_states
        self.materializations = materializations
        self.generation_service = generation_service
        self.validation_service = validation_service
        self.persistence_service = persistence_service
        self.execution_service = execution_service

    def materialize_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
    ):
        reservation = self.reserve_for_identity(
            current_user=current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        return self._materialize_reservation(current_user, reservation)

    def reserve_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
        learning_session_id: UUID | None = None,
        position: int | None = None,
    ) -> ReviewMaterializationReservation:
        context, plan, selected = self._resolve_supported_plan(
            current_user=current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        return self._reserve_review_materialization(
            current_user=current_user,
            context=context,
            plan=plan,
            selected=selected,
            learning_session_id=learning_session_id,
            position=position,
        )

    def reserve_for_selected(
        self,
        current_user: CurrentUser,
        selected: SelectedReviewCandidate,
        *,
        learning_session_id: UUID,
        position: int,
    ) -> ReviewMaterializationReservation:
        context_result = self.mapper.context_resolver.resolve_selected(current_user, selected)
        if context_result.status != ReviewContextResolutionStatus.RESOLVED or context_result.context is None:
            reason = context_result.reason.value if context_result.reason else "context_unresolved"
            raise ReviewActivityMaterializationError(f"Review context is not materializable: {reason}")
        try:
            plan = self.mapper.plan(current_user, selected, context_result)
        except ReviewActivityMappingError as exc:
            raise ReviewActivityMaterializationError(str(exc)) from exc
        if plan.status != ReviewActivityPlanStatus.SUPPORTED:
            reason = plan.reason.value if plan.reason else ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE.value
            raise ReviewActivityMaterializationError(f"Review activity plan is not materializable: {reason}")
        expected_activity_type = EXECUTABLE_REVIEW_MAPPINGS.get(plan.review_mode)
        if expected_activity_type is None or plan.activity_type != expected_activity_type:
            raise ReviewActivityMaterializationError("Review activity mapping is not executable")
        return self._reserve_review_materialization(
            current_user=current_user,
            context=context_result.context,
            plan=plan,
            selected=selected,
            learning_session_id=learning_session_id,
            position=position,
        )

    def materialize_reserved_activity(self, current_user: CurrentUser, session_activity_id: UUID):
        reservation = self.materializations.get_for_session_activity(
            user_id=current_user.id,
            session_activity_id=session_activity_id,
        )
        if reservation is None:
            raise ReviewActivityMaterializationError("Review materialization not found for SessionActivity")
        return self._materialize_reservation(current_user, reservation)

    def _materialize_reservation(self, current_user: CurrentUser, reservation: ReviewMaterializationReservation):
        if reservation.status == ReviewMaterializationStatus.ACTIVE:
            return self._execution_result(current_user, reservation, persisted_status="reused")

        try:
            reused = self._reuse_committed(current_user, reservation)
            if reused is not None:
                return reused
            generated = self.generation_service.generate(current_user, reservation.session_activity_id)
            if generated.status != "generated" or generated.generated_activity is None:
                raise ReviewActivityMaterializationError("Review activity generation failed closed")
            validation = self.validation_service.validate(
                current_user,
                reservation.session_activity_id,
                generated.generated_activity,
            )
            if validation.status != ActivityValidationStatus.VALID or validation.validated_activity is None:
                raise ReviewActivityMaterializationError("Generated review activity failed validation")
            persisted = self.persistence_service.persist(
                current_user,
                reservation.session_activity_id,
                PersistActivityRequest(validated_activity=validation.validated_activity),
            )
            if persisted.status not in {ActivityPersistenceStatus.PERSISTED, ActivityPersistenceStatus.REUSED}:
                raise ReviewActivityMaterializationError("Validated review activity could not be persisted")
            active_reservation = self.materializations.mark_active(
                materialization_id=reservation.materialization_id,
                user_id=current_user.id,
                session_activity_id=reservation.session_activity_id,
            )
        except (
            ActivityGenerationError,
            ActivityPersistenceError,
            ActivityValidationError,
            ReviewActivityMaterializationError,
            Exception,
        ) as exc:
            # Another request may have committed while this generator failed,
            # or our own commit may have succeeded with a lost receipt.
            try:
                reused = self._reuse_committed(current_user, reservation)
                if reused is not None:
                    return reused
            except Exception:
                pass  # Do not replace the original failure with reconciliation failure.
            self._mark_failed(reservation=reservation, current_user=current_user, exc=exc)
            if isinstance(exc, ReviewActivityMaterializationError):
                message = str(exc)
            else:
                message = f"Review activity materialization failed: {exc}"
            raise ReviewActivityMaterializationError(f"{message}. Reservation retained for retry.") from exc

        return self._execution_result(
            current_user,
            active_reservation,
            persisted_status=persisted.status.value,
        )

    def _reuse_committed(self, current_user, reservation):
        request = self.generation_service.build_request(current_user, reservation.session_activity_id)
        activity = request.context.session_activity
        if not activity.prompt_payload and activity.expected_response_payload is None:
            return None
        validate_canonical_materialization(activity, request)
        # Validate delivery before promoting a reservation; no new provider call.
        self.execution_service.get_execution(current_user, reservation.session_activity_id)
        active = self.materializations.mark_active(
            materialization_id=reservation.materialization_id, user_id=current_user.id,
            session_activity_id=reservation.session_activity_id,
        )
        return self._execution_result(current_user, active, persisted_status="reused")

    def _execution_result(
        self,
        current_user: CurrentUser,
        reservation: ReviewMaterializationReservation,
        *,
        persisted_status: str,
    ):
        try:
            execution = self.execution_service.get_execution(current_user, reservation.session_activity_id)
        except (ActivityExecutionError, Exception) as exc:
            raise ReviewActivityMaterializationError(
                "Review activity materialized but execution delivery failed; reservation remains active."
            ) from exc
        return execution.model_copy(
            update={
                "metadata": {
                    **execution.metadata,
                    "round": "5G-10G-2B",
                    "materialization_version": REVIEW_ACTIVITY_MATERIALIZATION_VERSION,
                    "review_materialization_id": str(reservation.materialization_id),
                    "review_mode": reservation.review_mode.value,
                    "review_activity_type": reservation.activity_type.value,
                    "review_session_id": str(reservation.learning_session_id),
                    "session_activity_id": str(reservation.session_activity_id),
                    "source_review_state_id": str(reservation.review_state_id),
                    "source_review_state_version": reservation.source_review_state_version,
                    "persistence_status": persisted_status,
                    "reservation_status": reservation.status.value,
                    "reservation_created": reservation.created,
                    "source_grounding": "preserved_from_review_context",
                    "transaction": "reservation_rpc_before_generation",
                    "atomicity": "reservation_session_activity_atomic",
                    "idempotency": "review_state_version_opportunity",
                }
            }
        )

    def _resolve_supported_plan(
        self,
        *,
        current_user: CurrentUser,
        concept_id: UUID,
        review_mode: ReviewMode,
    ) -> tuple[ReviewContext, ReviewActivityPlan, SelectedReviewCandidate]:
        try:
            context_result = self.mapper.context_resolver.resolve_for_identity(
                current_user,
                concept_id=concept_id,
                review_mode=review_mode,
            )
        except ReviewContextResolutionError as exc:
            raise ReviewActivityMaterializationError(str(exc)) from exc
        if context_result.status != ReviewContextResolutionStatus.RESOLVED or context_result.context is None:
            reason = context_result.reason.value if context_result.reason else "context_unresolved"
            raise ReviewActivityMaterializationError(f"Review context is not materializable: {reason}")
        if context_result.selected_candidate is None:
            raise ReviewActivityMaterializationError("Review candidate is not materializable")
        try:
            plan = self.mapper.plan(current_user, context_result.selected_candidate, context_result)
        except ReviewActivityMappingError as exc:
            raise ReviewActivityMaterializationError(str(exc)) from exc
        if plan.status != ReviewActivityPlanStatus.SUPPORTED:
            reason = plan.reason.value if plan.reason else ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE.value
            raise ReviewActivityMaterializationError(f"Review activity plan is not materializable: {reason}")
        expected_activity_type = EXECUTABLE_REVIEW_MAPPINGS.get(review_mode)
        if expected_activity_type is None or plan.activity_type != expected_activity_type:
            raise ReviewActivityMaterializationError("Review activity mapping is not executable")
        if plan.concept_id != context_result.context.concept_id:
            raise ReviewActivityMaterializationError("Review activity plan concept does not match trusted context")
        if plan.learning_object_id != context_result.context.learning_object_id:
            raise ReviewActivityMaterializationError("Review activity plan LearningObject does not match trusted context")
        return context_result.context, plan, context_result.selected_candidate

    def _reserve_review_materialization(
        self,
        *,
        current_user: CurrentUser,
        context: ReviewContext,
        plan: ReviewActivityPlan,
        selected: SelectedReviewCandidate,
        learning_session_id: UUID | None = None,
        position: int | None = None,
    ) -> ReviewMaterializationReservation:
        state = self.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=context.concept_id,
            review_mode=plan.review_mode,
        )
        if state is None or state.id is None:
            raise ReviewActivityMaterializationError("ReviewState not found for materializable review opportunity")
        if state.id != selected.review_state_id:
            raise ReviewActivityMaterializationError("Selected review opportunity no longer matches trusted ReviewState")
        if selected.source_review_state_version is not None and state.version != selected.source_review_state_version:
            raise ReviewActivityMaterializationError("Selected review opportunity version is no longer current")
        if plan.activity_type is None or plan.learning_object_id is None or plan.transcript_segment_id is None:
            raise ReviewActivityMaterializationError("Review activity plan is missing trusted reservation identity")
        goal = {
            "origin": "review",
            "review_mode": plan.review_mode.value,
            "activity_type": plan.activity_type.value,
            "concept_id": str(context.concept_id),
            "learning_object_id": str(context.learning_object_id),
            "transcript_segment_id": str(context.transcript_segment_id),
            "source_review_state_id": str(state.id),
            "source_review_state_version": state.version,
            "materialization_version": REVIEW_ACTIVITY_MATERIALIZATION_VERSION,
            "review_provenance_version": REVIEW_PROVENANCE_VERSION,
            "mapping_policy_version": plan.mapping_policy_version,
            "semantic_note": _semantic_note(plan.review_mode),
        }
        return self.materializations.reserve(
            reserve_review_materialization_payload(
                user_id=current_user.id,
                language_code=context.language_code,
                concept_id=context.concept_id,
                review_mode=plan.review_mode,
                review_state_id=state.id,
                source_review_state_version=state.version,
                activity_type=plan.activity_type.value,
                learning_object_id=plan.learning_object_id,
                transcript_segment_id=plan.transcript_segment_id,
                goal=goal,
                learning_session_id=learning_session_id,
                position=position,
            )
        )
    def _mark_failed(
        self,
        *,
        reservation: ReviewMaterializationReservation,
        current_user: CurrentUser,
        exc: Exception,
    ) -> None:
        try:
            self.materializations.mark_failed(
                materialization_id=reservation.materialization_id,
                user_id=current_user.id,
                session_activity_id=reservation.session_activity_id,
                reason=str(exc),
            )
        except Exception:
            pass


def _semantic_note(review_mode: ReviewMode) -> str:
    if review_mode == ReviewMode.TEXT_TO_MEANING:
        return "text_to_meaning_v1_is_target_focused_contextual_translation"
    if review_mode == ReviewMode.MEANING_TO_CONCEPT:
        return "meaning_to_concept_v1_is_source_grounded_contextual_recall"
    if review_mode == ReviewMode.PRODUCTION_PROMPT:
        return "production_prompt_v1_is_independent_concept_production"
    return "not_applicable"


def reserve_review_materialization_payload(
    *,
    user_id: UUID,
    language_code: str,
    concept_id: UUID,
    review_mode: ReviewMode,
    review_state_id: UUID,
    source_review_state_version: int,
    activity_type: str,
    learning_object_id: UUID,
    transcript_segment_id: UUID,
    goal: dict[str, Any],
    learning_session_id: UUID | None = None,
    position: int | None = None,
) -> dict[str, Any]:
    payload = {
        "user_id": str(user_id),
        "language_code": language_code,
        "concept_id": str(concept_id),
        "review_mode": review_mode.value,
        "review_state_id": str(review_state_id),
        "source_review_state_version": source_review_state_version,
        "activity_type": activity_type,
        "learning_object_id": str(learning_object_id),
        "transcript_segment_id": str(transcript_segment_id),
        "goal": goal,
    }
    if learning_session_id is not None:
        payload["learning_session_id"] = str(learning_session_id)
    if position is not None:
        payload["position"] = position
    return payload

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_authenticated_user
# Transitional compatibility: dependency factories live in the composition root.
# These are the SAME function objects (never wrappers), so existing
# app.dependency_overrides keys keep working. New code imports app.bootstrap directly.
from app.bootstrap.api_dependencies import (
    get_activity_attempt_service,
    get_activity_execution_service,
)
from app.modules.identity.contracts import CurrentUser
from app.domain.models.activity_attempt import AttemptSubmission, AttemptSubmissionResult
from app.domain.models.activity_execution import ActivityExecutionResult
from app.domain.services.activity_attempt import ActivityAttemptError, ActivityAttemptService
from app.domain.services.activity_execution import ActivityExecutionError, ExecutionDeliveryService

router = APIRouter()


@router.get("/learner/me/session-activities/{session_activity_id}/execute", response_model=ActivityExecutionResult)
async def get_activity_execution(
    session_activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityExecutionResult:
    try:
        return service.get_execution(current_user, session_activity_id)
    except ActivityExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post(
    "/learner/me/session-activities/{session_activity_id}/attempts",
    response_model=AttemptSubmissionResult,
)
async def submit_activity_attempt(
    session_activity_id: UUID,
    request: AttemptSubmission,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityAttemptService = Depends(get_activity_attempt_service),
) -> AttemptSubmissionResult:
    try:
        return service.submit_attempt(current_user, session_activity_id, request)
    except ActivityAttemptError as exc:
        raise HTTPException(status_code=_activity_attempt_status_code(str(exc)), detail=str(exc)) from exc


def _activity_attempt_status_code(detail: str) -> int:
    if detail == "attempt_persistence_unavailable":
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if detail == "submission_conflict":
        return status.HTTP_409_CONFLICT
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized or detail == "activity_not_found":
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY

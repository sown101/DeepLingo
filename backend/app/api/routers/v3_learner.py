from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_authenticated_user
# Transitional compatibility: dependency factories live in the composition root.
# These are the SAME function objects (never wrappers), so existing
# app.dependency_overrides keys keep working. New code imports app.bootstrap directly.
from app.bootstrap.api_dependencies import get_activity_execution_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.activity_execution import ActivityExecutionResult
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

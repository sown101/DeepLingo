from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.bootstrap.wiring.review import get_review_session_orchestration_service, get_review_state_service
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.session_orchestration import (
    ReviewSessionOrchestrationError,
    ReviewSessionOrchestrationService,
)
from app.modules.review.application.state import ReviewStateError, ReviewStateService
from app.modules.review.application.views import (
    ReviewQueuePreview,
    ReviewSessionNextResult,
    ReviewSessionStartRequest,
    ReviewSessionStartResult,
    ReviewSessionState,
)
from app.modules.review.domain.models import REVIEW_SELECTION_MAX_CANDIDATES, ReviewMode, ReviewStateRead

router = APIRouter()


@router.get("/learner/me/review-states/{concept_id}", response_model=ReviewStateRead)
async def get_learner_review_state(
    concept_id: UUID,
    review_mode: ReviewMode = Query(default=ReviewMode.CONCEPT_TO_MEANING),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewStateService = Depends(get_review_state_service),
) -> ReviewStateRead:
    try:
        return service.get_for_concept(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewStateError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-queue", response_model=ReviewQueuePreview)
async def get_learner_review_queue(
    max_items: int = Query(default=10, ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES),
    target_language_code: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewQueuePreview:
    try:
        return service.preview_queue(
            current_user,
            ReviewSessionStartRequest(max_items=max_items, target_language_code=target_language_code),
        )
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/review-sessions", response_model=ReviewSessionStartResult)
async def start_or_resume_learner_review_session(
    request: ReviewSessionStartRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionStartResult:
    try:
        return service.start_or_resume(current_user, request)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/review-sessions/{session_id}", response_model=ReviewSessionState)
async def get_learner_review_session(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionState:
    try:
        return service.get_state(current_user, session_id)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-sessions/{session_id}/next", response_model=ReviewSessionNextResult)
async def get_next_learner_review_activity(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionNextResult:
    try:
        return service.next_activity(current_user, session_id)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

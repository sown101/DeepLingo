from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict

from app.bootstrap.wiring.review import (
    get_flashcard_rating_service,
    get_review_forecast_service,
)
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.flashcard_rating import FlashcardRatingError, FlashcardRatingService
from app.modules.review.application.forecast import (
    MAX_FORECAST_DAYS,
    MAX_UTC_OFFSET_MINUTES,
    ReviewForecastError,
    ReviewForecastService,
    ReviewForecastView,
)

router = APIRouter()


class MemoryRatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: Literal["not_yet", "unsure", "remembered"]
    client_event_id: UUID | None = None  # a retry of the same rating is logged once


@router.post("/learner/me/words/{concept_id}/memory-rating")
def rate_word_memory(
    concept_id: UUID,
    request: MemoryRatingRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: FlashcardRatingService = Depends(get_flashcard_rating_service),
) -> dict:
    """The learner's own memory rating from a flashcard; it moves the review date only."""
    try:
        return {"next_review_at": service.rate(current_user.id, concept_id, request.rating,
                                                         request.client_event_id)}
    except FlashcardRatingError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc)}) from exc


@router.get("/learner/me/review-forecast", response_model=ReviewForecastView)
def get_learner_review_forecast(
    days: int = Query(default=7, ge=1, le=MAX_FORECAST_DAYS),
    utc_offset_minutes: int = Query(default=0, ge=-MAX_UTC_OFFSET_MINUTES, le=MAX_UTC_OFFSET_MINUTES),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewForecastService = Depends(get_review_forecast_service),
) -> ReviewForecastView:
    """Scheduled due counts for the signed-in learner; display bucketing only."""
    try:
        return service.forecast(current_user, days=days, utc_offset_minutes=utc_offset_minutes)
    except ReviewForecastError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


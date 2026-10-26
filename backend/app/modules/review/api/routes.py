from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.bootstrap.wiring.review import (
    get_review_forecast_service,
)
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.review.application.forecast import (
    MAX_FORECAST_DAYS,
    MAX_UTC_OFFSET_MINUTES,
    ReviewForecastError,
    ReviewForecastService,
    ReviewForecastView,
)

router = APIRouter()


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


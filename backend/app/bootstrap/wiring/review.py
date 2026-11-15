"""Review module object graph and FastAPI dependency providers."""
from app.bootstrap.wiring.clients import service_client
from app.modules.review.infrastructure.review_states import ReviewStateRepository


def get_review_forecast_service():
    """Read-only due-date forecast over the learner's own ReviewStates."""
    from app.modules.review.application.forecast import ReviewForecastService
    return ReviewForecastService(review_states=ReviewStateRepository(service_client()))

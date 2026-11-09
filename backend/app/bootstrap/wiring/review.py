"""Review module object graph and FastAPI dependency providers."""
from app.bootstrap.wiring.clients import service_client
from app.modules.review.application.scheduler import ReviewScheduler
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.review.infrastructure.review_events import ReviewEventRepository
from app.modules.review.infrastructure.review_states import ReviewStateRepository


def get_flashcard_rating_service():
    from app.modules.review.application.flashcard_rating import FlashcardRatingService
    from app.modules.review.infrastructure.flashcard_reviews import FlashcardReviewRepository
    return FlashcardRatingService(store=FlashcardReviewRepository(service_client()), adapter=FSRSAdapter())


def build_review_scheduler(client) -> ReviewScheduler:
    return ReviewScheduler(
        review_states=ReviewStateRepository(client),
        review_events=ReviewEventRepository(client),
        adapter=FSRSAdapter(),
    )


def get_review_forecast_service():
    """Read-only due-date forecast over the learner's own ReviewStates."""
    from app.modules.review.application.forecast import ReviewForecastService
    return ReviewForecastService(review_states=ReviewStateRepository(service_client()))

"""Review module object graph and FastAPI dependency providers."""
from app.bootstrap.wiring.activity import build_activity_service
from app.bootstrap.wiring.clients import service_client
from app.modules.review.application.scheduler import ReviewScheduler
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.review.infrastructure.review_states import ReviewStateRepository


def get_flashcard_rating_service():
    from app.modules.review.application.flashcard_rating import FlashcardRatingService
    from app.modules.review.infrastructure.flashcard_reviews import FlashcardReviewRepository
    from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
    client = service_client()
    concepts = ConceptRepository(client)

    def concept_language(concept_id):
        concept = concepts.get_by_id(concept_id)
        return concept.language_code if concept else None

    return FlashcardRatingService(store=FlashcardReviewRepository(client), adapter=FSRSAdapter(),
                                  learning_log=build_activity_service(client), concept_language=concept_language)


def build_review_scheduler(client) -> ReviewScheduler:
    return ReviewScheduler(
        review_states=ReviewStateRepository(client),
        adapter=FSRSAdapter(),
    )


def get_review_forecast_service():
    """Read-only due-date forecast over the learner's own ReviewStates."""
    from app.modules.review.application.forecast import ReviewForecastService
    return ReviewForecastService(review_states=ReviewStateRepository(service_client()))

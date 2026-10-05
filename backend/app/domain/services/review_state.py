from datetime import datetime
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.domain.models.review import ReviewMode, ReviewRating, ReviewState, ReviewStateRead, ReviewTransitionPreview
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.review_events import ReviewEventRepository
from app.repositories.v3.review_states import ReviewStateRepository


class ReviewStateError(ValueError):
    pass


class ReviewStateService:
    def __init__(
        self,
        *,
        review_states: ReviewStateRepository,
        review_events: ReviewEventRepository | None = None,
        concepts: ConceptRepository | None = None,
    ):
        self.review_states = review_states
        self.review_events = review_events
        self.concepts = concepts

    def get_for_concept(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> ReviewStateRead:
        self._require_concept(concept_id)
        state = self.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        return ReviewStateRead(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
            status="present" if state else "absent",
            review_state=state,
        )

    def initialize_for_concept(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
        due_at: datetime | None = None,
    ) -> ReviewState:
        self._require_concept(concept_id)
        existing = self.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        if existing is not None:
            return existing
        return self.review_states.create_initial_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
            due_at=due_at,
        )

    def preview_transition(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        rating: ReviewRating,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> ReviewTransitionPreview:
        state = self.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        if state is None:
            raise ReviewStateError("ReviewState not found for current user")
        _ = rating
        raise ReviewStateError("FSRS preview transitions are not implemented")

    def _require_concept(self, concept_id: UUID) -> None:
        if self.concepts is None:
            return
        if self.concepts.get_by_id(concept_id) is None:
            raise ReviewStateError("Concept not found")

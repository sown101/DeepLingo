from app.domain.models.review import (
    ReviewEvent,
    ReviewSchedulingResult,
    ReviewUpdateDecision,
    ReviewUpdateStatus,
    scheduling_snapshot,
)
from app.domain.services.fsrs_adapter import FSRSAdapter
from app.repositories.v3.review_events import ReviewEventRepository
from app.repositories.v3.review_states import ReviewStateRepository


class ReviewSchedulingError(ValueError):
    pass


class ReviewScheduler:
    def __init__(
        self,
        *,
        review_states: ReviewStateRepository,
        review_events: ReviewEventRepository,
        adapter: FSRSAdapter | None = None,
    ):
        self.review_states = review_states
        self.review_events = review_events
        self.adapter = adapter or FSRSAdapter()

    def apply(self, decision: ReviewUpdateDecision) -> ReviewSchedulingResult | None:
        if decision.status == ReviewUpdateStatus.NO_UPDATE:
            return None
        if (
            decision.concept_id is None
            or decision.review_mode is None
            or decision.grade is None
            or decision.assessment_id is None
        ):
            raise ReviewSchedulingError("Accepted ReviewUpdateDecision is missing scheduling identity")
        state = self.review_states.get_for_user(
            user_id=decision.user_id,
            concept_id=decision.concept_id,
            review_mode=decision.review_mode,
        )
        if state is None:
            raise ReviewSchedulingError("ReviewState not found for accepted review update")
        if state.id is None:
            raise ReviewSchedulingError("ReviewState is missing persistent identity")
        existing_event = self.review_events.get_for_assessment(assessment_id=decision.assessment_id)
        if existing_event is not None:
            if existing_event.review_state_id != state.id:
                raise ReviewSchedulingError("Existing ReviewEvent does not match trusted ReviewState identity")
            return ReviewSchedulingResult(
                decision=decision,
                previous_state=state,
                review_state=state,
                review_event=existing_event,
                status="reused",
            )

        transition = self.adapter.apply(review_state=state, grade=decision.grade)
        try:
            persisted = self.review_states.update_scheduling_state(transition.review_state)
        except Exception as exc:
            raise ReviewSchedulingError("ReviewState persistence failed during FSRS transition") from exc
        event = ReviewEvent(
            review_state_id=state.id,
            assessment_id=decision.assessment_id,
            attempt_id=decision.attempt_id,
            review_mode=decision.review_mode,
            rating=decision.grade,
            previous_scheduling_state=scheduling_snapshot(transition.previous_state),
            resulting_scheduling_state=scheduling_snapshot(persisted),
            reviewed_at=transition.reviewed_at,
            provenance=decision.provenance,
        )
        try:
            persisted_event = self.review_events.append(event)
        except Exception as exc:
            existing_event = self.review_events.get_for_assessment(assessment_id=decision.assessment_id)
            if existing_event is not None:
                return ReviewSchedulingResult(
                    decision=decision,
                    previous_state=transition.previous_state,
                    review_state=persisted,
                    review_event=existing_event,
                    status="reused",
                )
            raise ReviewSchedulingError("ReviewEvent append failed after ReviewState transition") from exc
        return ReviewSchedulingResult(
            decision=decision,
            previous_state=transition.previous_state,
            review_state=persisted,
            review_event=persisted_event,
        )

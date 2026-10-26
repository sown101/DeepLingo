from app.modules.review.application.ports import (
    ReviewEventStore,
    ReviewStateStore,
    SchedulingAlgorithm,
)


class ReviewScheduler:
    """The ReviewState store and FSRS adapter an Assessment application computes its transition with.

    It writes nothing: the transition and its ReviewEvent are committed by the one atomic assessment
    application (`apply_assessment_application`), never state first and event after.
    """

    def __init__(
        self,
        *,
        review_states: ReviewStateStore,
        review_events: ReviewEventStore,
        adapter: SchedulingAlgorithm,
    ):
        self.review_states = review_states
        self.review_events = review_events
        self.adapter = adapter

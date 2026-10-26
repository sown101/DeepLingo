from app.modules.review.application.ports import (
    ReviewEventStore,
    ReviewStateStore,
    SchedulingAlgorithm,
)


class ReviewScheduler:
    """The ReviewState store and FSRS adapter a graded answer computes its transition with.

    It writes nothing: the transition and its ReviewEvent are committed by the one atomic graded-attempt
    commit (`submit_graded_attempt`), never state first and event after.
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

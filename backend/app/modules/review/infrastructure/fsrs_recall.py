"""Recall predictions for recorded reviews, through the one FSRS boundary (`FSRSAdapter`)."""
from __future__ import annotations

from app.modules.review.domain.calibration import RecallObservation
from app.modules.review.domain.models import REVIEW_RATING_TO_FSRS_VALUE, ReviewEvent, ReviewRating
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter


def predicted_recall(event: ReviewEvent, adapter: FSRSAdapter | None = None) -> float | None:
    return (adapter or FSRSAdapter()).recall_before(event)


def observations_from_events(events: list[ReviewEvent]) -> list[RecallObservation]:
    """One observation per review that had a prediction; Again counts as forgotten."""
    adapter = FSRSAdapter()
    forgotten = REVIEW_RATING_TO_FSRS_VALUE[ReviewRating.AGAIN]
    result: list[RecallObservation] = []
    for event in events:
        predicted = adapter.recall_before(event)
        if predicted is not None:
            result.append(RecallObservation(predicted=predicted,
                                            recalled=REVIEW_RATING_TO_FSRS_VALUE[event.rating] > forgotten))
    return result

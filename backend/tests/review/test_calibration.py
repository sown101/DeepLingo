from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.modules.review.domain.calibration import MIN_REVIEWS, RecallObservation, calibration_report
from app.modules.review.domain.models import ReviewEvent, ReviewMode, ReviewRating
from app.modules.review.infrastructure.fsrs_recall import observations_from_events, predicted_recall

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def _observations(predicted: float, recalled: int, forgotten: int) -> list[RecallObservation]:
    return [RecallObservation(predicted, True)] * recalled + [RecallObservation(predicted, False)] * forgotten


def test_well_calibrated_predictions_have_no_calibration_error():
    report = calibration_report(_observations(0.9, 9, 1))
    assert report.reviews == 10
    assert report.ece == 0.0
    assert report.brier == pytest.approx(0.09)
    assert len(report.bins) == 1 and report.bins[0].observed_rate == 0.9


def test_overconfident_predictions_show_up_as_calibration_error():
    report = calibration_report(_observations(0.9, 5, 5))
    assert report.ece == pytest.approx(0.4)


def test_two_bins_weight_each_by_its_share():
    report = calibration_report(_observations(0.95, 10, 0) + _observations(0.35, 0, 10))
    assert [item.count for item in report.bins] == [10, 10]
    assert report.ece == pytest.approx(0.5 * 0.05 + 0.5 * 0.35)


def test_a_prediction_of_exactly_one_falls_in_the_last_bin():
    report = calibration_report([RecallObservation(1.0, True)])
    assert report.bins[0].high == 1.0 and report.ece == 0.0


def test_no_usable_observation_gives_an_empty_report():
    report = calibration_report([RecallObservation(1.4, True), RecallObservation(-0.1, False)])
    assert (report.reviews, report.brier, report.ece, report.bins, report.enough_data) == (0, None, None, (), False)


def test_few_reviews_are_flagged_as_not_enough_data():
    assert calibration_report(_observations(0.9, MIN_REVIEWS - 1, 0)).enough_data is False
    assert calibration_report(_observations(0.9, MIN_REVIEWS, 0)).enough_data is True


def test_zero_bins_is_rejected():
    with pytest.raises(ValueError):
        calibration_report([], bins=0)


def _event(rating: ReviewRating, *, stability: float, state: str = "review", days_later: float = 10,
           difficulty: float = 5.0) -> ReviewEvent:
    before = {"fsrs_state": state, "stability": stability, "difficulty": difficulty,
              "due_at": (T0 + timedelta(days=stability)).isoformat(), "last_reviewed_at": T0.isoformat()}
    return ReviewEvent(review_state_id=uuid4(), review_mode=ReviewMode.CONCEPT_TO_MEANING, rating=rating,
                       previous_scheduling_state=before, resulting_scheduling_state={"fsrs_state": "review"},
                       reviewed_at=T0 + timedelta(days=days_later))


def test_recall_is_ninety_percent_when_a_card_is_reviewed_exactly_one_stability_later():
    value = predicted_recall(_event(ReviewRating.GOOD, stability=10, days_later=10))
    assert value == pytest.approx(0.9, abs=0.01)


def test_recall_falls_as_more_time_passes():
    soon = predicted_recall(_event(ReviewRating.GOOD, stability=10, days_later=2))
    late = predicted_recall(_event(ReviewRating.GOOD, stability=10, days_later=40))
    assert soon > 0.9 > late


def test_the_first_review_of_a_card_has_no_prediction():
    assert predicted_recall(_event(ReviewRating.GOOD, stability=0, state="learning")) is None
    unscheduled = _event(ReviewRating.GOOD, stability=5)
    unscheduled.previous_scheduling_state["last_reviewed_at"] = None
    assert predicted_recall(unscheduled) is None


def test_a_review_dated_before_the_previous_one_has_no_prediction():
    assert predicted_recall(_event(ReviewRating.GOOD, stability=10, days_later=-1)) is None


def test_again_counts_as_forgotten_and_the_first_review_is_skipped():
    events = [_event(ReviewRating.AGAIN, stability=10), _event(ReviewRating.HARD, stability=10),
              _event(ReviewRating.EASY, stability=10), _event(ReviewRating.GOOD, stability=0, state="learning")]
    observed = observations_from_events(events)
    assert [item.recalled for item in observed] == [False, True, True]

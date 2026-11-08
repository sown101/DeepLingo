"""How well the scheduler's predicted recall matches what the learner actually did.

A prediction is the recall probability the scheduler expected just before a review; the outcome is whether
the learner recalled it (a rating above Again). Two standard measures summarise the match:

    brier  mean squared gap between prediction and outcome (lower is better)
    ece    expected calibration error: the weighted gap between the mean prediction and the observed rate
           inside equal-width probability bins (lower is better)

Both are descriptive; this module decides nothing and writes nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_BINS = 10
# Below this many reviews the numbers are only a hint, never a verdict.
MIN_REVIEWS = 30


@dataclass(frozen=True)
class RecallObservation:
    predicted: float
    recalled: bool


@dataclass(frozen=True)
class CalibrationBin:
    low: float
    high: float
    count: int
    mean_predicted: float
    observed_rate: float


@dataclass(frozen=True)
class CalibrationReport:
    reviews: int
    brier: float | None
    ece: float | None
    bins: tuple[CalibrationBin, ...]
    enough_data: bool


def calibration_report(observations: list[RecallObservation], *, bins: int = DEFAULT_BINS) -> CalibrationReport:
    if bins < 1:
        raise ValueError("bins must be at least 1")
    usable = [item for item in observations if 0.0 <= item.predicted <= 1.0]
    if not usable:
        return CalibrationReport(reviews=0, brier=None, ece=None, bins=(), enough_data=False)
    total = len(usable)
    brier = sum((item.predicted - (1.0 if item.recalled else 0.0)) ** 2 for item in usable) / total
    grouped: list[list[RecallObservation]] = [[] for _ in range(bins)]
    for item in usable:
        # A prediction of exactly 1.0 belongs to the last bin.
        grouped[min(int(item.predicted * bins), bins - 1)].append(item)
    result: list[CalibrationBin] = []
    ece = 0.0
    for index, members in enumerate(grouped):
        if not members:
            continue
        mean_predicted = sum(item.predicted for item in members) / len(members)
        observed = sum(1 for item in members if item.recalled) / len(members)
        ece += len(members) / total * abs(mean_predicted - observed)
        result.append(CalibrationBin(low=index / bins, high=(index + 1) / bins, count=len(members),
                                     mean_predicted=round(mean_predicted, 4), observed_rate=round(observed, 4)))
    return CalibrationReport(reviews=total, brier=round(brier, 4), ece=round(ece, 4), bins=tuple(result),
                             enough_data=total >= MIN_REVIEWS)

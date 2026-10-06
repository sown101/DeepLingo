from collections import Counter

from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.planner import (
    CandidateScoringEvaluation,
    CandidateSelectionEvaluation,
    CandidateSequencingEvaluation,
    OrderedCandidate,
    PlannerRequest,
    ScoredCandidate,
    SelectedCandidate,
)


SELECTION_VERSION = "v1"
SEQUENCING_VERSION = "v1"
SAME_ACTIVITY_TYPE_LIMIT = 1
SAME_CONCEPT_PENALTY = 0.05

ACTIVITY_SEQUENCE_ORDER = {
    ActivityType.WATCH: 10,
    ActivityType.NOTICE: 20,
    ActivityType.MCQ: 30,
    ActivityType.CLOZE: 40,
    ActivityType.DICTATION: 50,
}


class CandidateSelectionError(ValueError):
    pass


class CandidateSequencingError(ValueError):
    pass


class DiversitySelector:
    def select(
        self,
        *,
        scoring: CandidateScoringEvaluation,
        request: PlannerRequest,
        max_per_concept: int | None = None,
    ) -> CandidateSelectionEvaluation:
        budget = request.constraints.max_activities or len(scoring.scored_candidates)
        selected: list[SelectedCandidate] = []
        unselected: list[ScoredCandidate] = []
        remaining = list(scoring.scored_candidates)
        selected_activity_counts: Counter[ActivityType] = Counter()
        selected_concept_counts = Counter()

        while remaining and len(selected) < budget:
            choice = _best_candidate(
                remaining=remaining,
                selected_activity_counts=selected_activity_counts,
                selected_concept_counts=selected_concept_counts,
                max_per_concept=max_per_concept,
            )
            if choice is None:
                break
            remaining.remove(choice)
            candidate = choice.candidate
            selected_activity_counts[candidate.activity_type] += 1
            selected_concept_counts[candidate.concept_id] += 1
            selected.append(
                SelectedCandidate(
                    scored_candidate=choice,
                    selection_reason=_selection_reason(choice, selected_concept_counts[candidate.concept_id]),
                    selection_metadata={
                        "selection_version": SELECTION_VERSION,
                        "base_score": choice.score.total_score,
                        "activity_type_count_after_selection": selected_activity_counts[candidate.activity_type],
                        "concept_count_after_selection": selected_concept_counts[candidate.concept_id],
                        "same_activity_type_limit": SAME_ACTIVITY_TYPE_LIMIT,
                        "same_concept_penalty": SAME_CONCEPT_PENALTY,
                    },
                )
            )
        unselected.extend(remaining)
        return CandidateSelectionEvaluation(
            user_id=scoring.user_id,
            target_language_code=scoring.target_language_code,
            selected_candidates=selected,
            unselected_candidates=unselected,
            rejected_candidates=scoring.rejected_candidates,
            metadata={
                "round": "5E",
                "selection": "evaluated",
                "selection_version": SELECTION_VERSION,
                "budget": budget,
                "input_count": len(scoring.scored_candidates),
                "selected_count": len(selected),
                "unselected_count": len(unselected),
                "strategy": "deterministic_greedy_constrained_selection",
                "primary_signal": "candidate_score",
                "diversity_dimensions": ["activity_type", "concept_id"],
                "same_activity_type_limit": SAME_ACTIVITY_TYPE_LIMIT,
                "same_concept_penalty": SAME_CONCEPT_PENALTY,
                "sorting": "not_applied",
            },
        )


class Sequencer:
    def sequence(self, *, selection: CandidateSelectionEvaluation) -> CandidateSequencingEvaluation:
        ordered_selected = sorted(
            selection.selected_candidates,
            key=lambda selected: (
                ACTIVITY_SEQUENCE_ORDER.get(selected.scored_candidate.candidate.activity_type, 999),
                -selected.scored_candidate.score.total_score,
                selected.scored_candidate.candidate.candidate_id,
            ),
        )
        ordered = [
            OrderedCandidate(
                selected_candidate=selected,
                sequence_position=index + 1,
                sequencing_reason=_sequencing_reason(selected),
                sequencing_metadata={
                    "sequencing_version": SEQUENCING_VERSION,
                    "activity_order": ACTIVITY_SEQUENCE_ORDER.get(
                        selected.scored_candidate.candidate.activity_type,
                        999,
                    ),
                    "tie_breakers": ["score_desc", "candidate_id"],
                },
            )
            for index, selected in enumerate(ordered_selected)
        ]
        if {item.selected_candidate.scored_candidate.candidate.candidate_id for item in ordered} != {
            item.scored_candidate.candidate.candidate_id for item in selection.selected_candidates
        }:
            raise CandidateSequencingError("Sequencing changed selected candidate membership")
        return CandidateSequencingEvaluation(
            user_id=selection.user_id,
            target_language_code=selection.target_language_code,
            ordered_candidates=ordered,
            unselected_candidates=selection.unselected_candidates,
            rejected_candidates=selection.rejected_candidates,
            metadata={
                "round": "5E",
                "sequencing": "evaluated",
                "sequencing_version": SEQUENCING_VERSION,
                "input_count": len(selection.selected_candidates),
                "ordered_count": len(ordered),
                "membership": "preserved",
                "strategy": "explicit_activity_order_with_deterministic_tie_breakers",
                "activity_order": {activity.value: order for activity, order in ACTIVITY_SEQUENCE_ORDER.items()},
                "session_persistence": "not_applied",
            },
        )


def _best_candidate(
    *,
    remaining: list[ScoredCandidate],
    selected_activity_counts: Counter[ActivityType],
    selected_concept_counts: Counter,
    max_per_concept: int | None = None,
) -> ScoredCandidate | None:
    best: ScoredCandidate | None = None
    best_key: tuple[float, float, str] | None = None
    for item in remaining:
        candidate = item.candidate
        if selected_activity_counts[candidate.activity_type] >= SAME_ACTIVITY_TYPE_LIMIT:
            continue
        if max_per_concept is not None and selected_concept_counts[candidate.concept_id] >= max_per_concept:
            continue
        adjusted_score = item.score.total_score - (SAME_CONCEPT_PENALTY * selected_concept_counts[candidate.concept_id])
        key = (round(adjusted_score, 3), item.score.total_score, _reverse_candidate_id(candidate.candidate_id))
        if best_key is None or key > best_key:
            best = item
            best_key = key
    return best


def _selection_reason(item: ScoredCandidate, concept_count_after_selection: int) -> str:
    if concept_count_after_selection == 1:
        return "Selected by deterministic greedy pass using candidate score with no prior same-concept penalty."
    return "Selected by deterministic greedy pass after applying supported same-concept diversity penalty."


def _sequencing_reason(selected: SelectedCandidate) -> str:
    activity = selected.scored_candidate.candidate.activity_type.value
    return f"Placed by explicit Round 5E activity sequence order for {activity}, with deterministic tie-breakers."


def _reverse_candidate_id(candidate_id: str) -> str:
    return "".join(chr(255 - ord(char)) for char in candidate_id)

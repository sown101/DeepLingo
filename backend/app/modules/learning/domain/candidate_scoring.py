from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.planner import (
    CandidateScore,
    CandidateScoreFactor,
    CandidateScoringEvaluation,
    EligibilityEvaluation,
    PlannerCandidate,
    PlannerContext,
    PlannerRequest,
    PlanningGoal,
    ScoredCandidate,
)
from app.modules.learner.contracts import LearnerRelevanceResult


SCORING_VERSION = "v1"
SCORING_WEIGHTS = {
    "learner_relevance": 0.85,
    "goal_activity_fit": 0.15,
}

GOAL_ACTIVITY_FIT: dict[PlanningGoal, dict[ActivityType, float]] = {
    PlanningGoal.LISTENING: {
        ActivityType.DICTATION: 1.0,
        ActivityType.WATCH: 0.6,
        ActivityType.NOTICE: 0.6,
        ActivityType.MCQ: 0.2,
        ActivityType.CLOZE: 0.2,
    },
    PlanningGoal.VOCABULARY: {
        ActivityType.NOTICE: 0.8,
        ActivityType.MCQ: 1.0,
        ActivityType.CLOZE: 1.0,
        ActivityType.DICTATION: 0.4,
        ActivityType.WATCH: 0.3,
    },
    PlanningGoal.REVIEW: {
        ActivityType.MCQ: 0.9,
        ActivityType.CLOZE: 0.9,
        ActivityType.DICTATION: 0.7,
        ActivityType.NOTICE: 0.4,
        ActivityType.WATCH: 0.2,
    },
    PlanningGoal.DISCOVERY: {
        ActivityType.WATCH: 1.0,
        ActivityType.NOTICE: 1.0,
        ActivityType.MCQ: 0.5,
        ActivityType.CLOZE: 0.5,
        ActivityType.DICTATION: 0.3,
    },
    PlanningGoal.PRODUCTION: {},
}


class CandidateScoringError(ValueError):
    pass


class CandidateScorer:
    def score(
        self,
        *,
        evaluation: EligibilityEvaluation,
        context: PlannerContext,
        request: PlannerRequest,
    ) -> CandidateScoringEvaluation:
        if evaluation.user_id != context.user_id:
            raise CandidateScoringError("EligibilityEvaluation user does not match PlannerContext user")
        if _normalize_language(evaluation.target_language_code) != _normalize_language(context.target_language_code):
            raise CandidateScoringError("EligibilityEvaluation language does not match PlannerContext language")
        scored = [
            ScoredCandidate(
                candidate=candidate,
                score=self.score_candidate(candidate=candidate, context=context, request=request),
            )
            for candidate in evaluation.eligible_candidates
        ]
        return CandidateScoringEvaluation(
            user_id=context.user_id,
            target_language_code=context.target_language_code,
            scored_candidates=scored,
            rejected_candidates=evaluation.rejected_candidates,
            metadata={
                "round": "5D",
                "scoring": "evaluated",
                "scoring_version": SCORING_VERSION,
                "candidate_count": len(evaluation.results),
                "eligible_count": len(evaluation.eligible_candidates),
                "scored_count": len(scored),
                "rejected_count": len(evaluation.rejected_candidates),
                "ordering": "input_order_preserved",
                "selection": "not_applied",
                "max_activities": request.constraints.max_activities,
            },
        )

    def score_candidate(
        self,
        *,
        candidate: PlannerCandidate,
        context: PlannerContext,
        request: PlannerRequest,
    ) -> CandidateScore:
        factors = {
            "learner_relevance": _learner_relevance_factor(candidate, context),
            "goal_activity_fit": _goal_activity_fit_factor(candidate, request.goal),
        }
        factors = _apply_effective_weights(factors)
        total_score = _rounded(sum(factor.weighted_score for factor in factors.values()))
        return CandidateScore(
            total_score=total_score,
            factors=factors,
            scoring_version=SCORING_VERSION,
            diagnostics={
                "formula": "weighted_available_factors",
                "missing_factor_strategy": "omit_and_renormalize",
                "ordering": "not_ranked",
                "selection": "not_applied",
            },
        )


def _learner_relevance_factor(candidate: PlannerCandidate, context: PlannerContext) -> CandidateScoreFactor:
    relevance = candidate.relevance or _context_relevance(candidate, context)
    weight = SCORING_WEIGHTS["learner_relevance"]
    if relevance is None:
        return CandidateScoreFactor(
            name="learner_relevance",
            value=None,
            configured_weight=weight,
            status="unavailable",
            source="PlannerCandidate.relevance|PlannerContext.learner_relevance",
            reason="No trusted 4D-4 LearnerRelevanceResult is available for this candidate.",
            overlaps_with_learner_relevance=True,
        )
    if not relevance.eligible:
        return CandidateScoreFactor(
            name="learner_relevance",
            value=None,
            configured_weight=weight,
            status="unavailable",
            source="LearnerRelevanceResult.priority_score",
            reason="Trusted 4D-4 LearnerRelevanceResult is ineligible.",
            overlaps_with_learner_relevance=True,
        )
    return CandidateScoreFactor(
        name="learner_relevance",
        value=relevance.priority_score,
        configured_weight=weight,
        status="available",
        source="LearnerRelevanceResult.priority_score",
        reason="Consumes 4D-4 relevance as the dominant content/learner signal; does not recompute mastery, skill, learning value, or difficulty.",
        overlaps_with_learner_relevance=True,
    )


def _goal_activity_fit_factor(candidate: PlannerCandidate, goal: PlanningGoal) -> CandidateScoreFactor:
    weight = SCORING_WEIGHTS["goal_activity_fit"]
    value = GOAL_ACTIVITY_FIT.get(goal, {}).get(candidate.activity_type)
    if value is None:
        return CandidateScoreFactor(
            name="goal_activity_fit",
            value=None,
            configured_weight=weight,
            status="unavailable",
            source="round_5d_goal_activity_policy",
            reason=f"No explicit Round 5D goal/activity fit policy is defined for {goal.value}/{candidate.activity_type.value}.",
        )
    return CandidateScoreFactor(
        name="goal_activity_fit",
        value=value,
        configured_weight=weight,
        status="available",
        source="round_5d_goal_activity_policy",
        reason="Deterministic activity fit for the requested PlanningGoal; this is not intrinsic activity value.",
    )


def _context_relevance(candidate: PlannerCandidate, context: PlannerContext) -> LearnerRelevanceResult | None:
    return next(
        (
            relevance
            for relevance in context.learner_relevance
            if relevance.learning_object_id == candidate.learning_object_id and relevance.concept_id == candidate.concept_id
        ),
        None,
    )


def _apply_effective_weights(factors: dict[str, CandidateScoreFactor]) -> dict[str, CandidateScoreFactor]:
    available_weight = sum(factor.configured_weight for factor in factors.values() if factor.value is not None)
    if available_weight <= 0:
        return factors
    return {
        name: factor.model_copy(
            update={
                "effective_weight": _rounded(factor.configured_weight / available_weight) if factor.value is not None else 0,
                "weighted_score": _rounded(factor.value * (factor.configured_weight / available_weight))
                if factor.value is not None
                else 0,
            }
        )
        for name, factor in factors.items()
    }


def _normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()


def _rounded(value: float) -> float:
    return round(value, 3)

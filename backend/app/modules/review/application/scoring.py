from datetime import UTC, datetime
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.content.contracts import Concept, ConceptType
from app.modules.learner.contracts import (
    ConceptMastery,
    LearnerSkillState,
    MasteryDimension,
    SkillType,
)
from app.modules.review.domain.models import (
    ReviewCandidate,
    ReviewCandidateEligibility,
    ReviewCandidateScore,
    ReviewCandidateScoreList,
    ReviewCandidateStatus,
    ReviewMode,
    ReviewScoreFactor,
    ReviewScoreFactorName,
    ReviewScoreFactorStatus,
    ReviewScoreFactors,
    ReviewState,
)
from app.modules.review.application.candidates import ReviewCandidateError
from app.modules.review.application.eligibility import (
    ReviewEligibilityError,
    ReviewEligibilityService,
)
from app.modules.review.application.ports import ConceptMasteryReader, LearnerSkillStateReader
from app.modules.review.application.request_reads import ConceptMasteryPreloader


REVIEW_SCORING_POLICY_VERSION = "review-scoring-v1"
REVIEW_OVERDUE_NORMALIZATION_SECONDS = 7 * 24 * 60 * 60
REVIEW_SCORING_WEIGHTS: dict[ReviewScoreFactorName, float] = {
    ReviewScoreFactorName.MASTERY_GAP: 0.30,
    ReviewScoreFactorName.SKILL_GAP: 0.15,
    ReviewScoreFactorName.RELEVANCE: 0.15,
    ReviewScoreFactorName.LEARNING_VALUE: 0.15,
    ReviewScoreFactorName.DIFFICULTY_FIT: 0.10,
    ReviewScoreFactorName.OVERDUE_SIGNAL: 0.15,
}

REVIEW_MASTERY_DIMENSIONS: dict[ReviewMode, MasteryDimension] = {
    ReviewMode.CONCEPT_TO_MEANING: MasteryDimension.RECOGNITION,
    ReviewMode.MEANING_TO_CONCEPT: MasteryDimension.RECALL,
    ReviewMode.AUDIO_TO_TEXT: MasteryDimension.LISTENING,
    ReviewMode.TEXT_TO_MEANING: MasteryDimension.COMPREHENSION,
    ReviewMode.PRODUCTION_PROMPT: MasteryDimension.PRODUCTION,
}


class ReviewScoringError(ValueError):
    pass


class ReviewScoringService:
    def __init__(
        self,
        *,
        eligibility: ReviewEligibilityService,
        concept_mastery: ConceptMasteryReader,
        learner_skill_states: LearnerSkillStateReader,
        now: datetime | None = None,
    ):
        self.eligibility = eligibility
        self.concept_mastery = concept_mastery
        self.learner_skill_states = learner_skill_states
        self.now = now

    def score_collection(
        self,
        current_user: CurrentUser,
        *,
        now: datetime | None = None,
        limit: int = 50,
    ) -> ReviewCandidateScoreList:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        candidates = self.eligibility.candidates.list_candidates(current_user, now=trusted_now, limit=limit)
        if isinstance(self.concept_mastery, ConceptMasteryPreloader):
            self.concept_mastery.preload(
                user_id=current_user.id, concept_ids=[item.concept_id for item in candidates.items],
            )
        items = [self.score_candidate(current_user, candidate, now=trusted_now) for candidate in candidates.items]
        return ReviewCandidateScoreList(
            items=items,
            generated_at=trusted_now,
            metadata={
                "round": "5G-10C",
                "candidate_source": "review_candidate_service",
                "eligibility_source": "review_eligibility_service",
                "scoring_policy_version": REVIEW_SCORING_POLICY_VERSION,
                "missing_factor_strategy": "omit_and_renormalize",
                "overdue_normalization_seconds": REVIEW_OVERDUE_NORMALIZATION_SECONDS,
                "ranking": "not_applied",
                "selection": "not_applied",
                "ordering": "preserves_candidate_neutral_order",
            },
        )

    def score_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
        now: datetime | None = None,
    ) -> ReviewCandidateScore:
        state = self.eligibility.candidates.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        if state is None:
            raise ReviewScoringError("ReviewCandidate not found for current user")
        return self.score_review_state(current_user, state, now=now)

    def score_review_state(
        self,
        current_user: CurrentUser,
        state: ReviewState,
        *,
        now: datetime | None = None,
    ) -> ReviewCandidateScore:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        if state.user_id != current_user.id:
            raise ReviewScoringError("ReviewCandidate not found for current user")
        try:
            candidate = self.eligibility.candidates.get_candidate_for_state(current_user, state, now=trusted_now)
        except ReviewCandidateError:
            eligibility = self.eligibility.evaluate_for_review_state(current_user, state, now=trusted_now)
            return _unscored_from_eligibility(eligibility, generated_at=trusted_now)
        if candidate is None:
            eligibility = self.eligibility.evaluate_for_review_state(current_user, state, now=trusted_now)
            return _unscored_from_eligibility(eligibility, generated_at=trusted_now)
        return self.score_candidate(current_user, candidate, now=trusted_now)

    def score_candidate(
        self,
        current_user: CurrentUser,
        candidate: ReviewCandidate,
        *,
        now: datetime | None = None,
    ) -> ReviewCandidateScore:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        try:
            eligibility = self.eligibility.evaluate_candidate(current_user, candidate, now=trusted_now)
        except ReviewEligibilityError as exc:
            raise ReviewScoringError(str(exc)) from exc
        if not eligibility.eligible:
            return _unscored_from_eligibility(eligibility, generated_at=trusted_now)

        concept = self.eligibility.candidates.concepts.get_by_id(candidate.concept_id)
        factors = self._score_factors(current_user, candidate, concept)
        factors = apply_effective_review_score_weights(factors)
        return ReviewCandidateScore(
            candidate_id=candidate.candidate_id,
            concept_id=candidate.concept_id,
            review_mode=candidate.review_mode,
            review_state_id=candidate.review_state_id,
            source_review_state_version=candidate.source_review_state_version,
            language_code=eligibility.language_code,
            candidate_status=candidate.status,
            eligible=True,
            score=total_review_score(factors),
            factors=factors,
            eligibility=eligibility,
            scoring_policy_version=REVIEW_SCORING_POLICY_VERSION,
            generated_at=trusted_now,
            metadata={
                "missing_factor_strategy": "omit_and_renormalize",
                "ranking": "not_applied",
                "selection": "not_applied",
                "state_mutation": "not_performed",
            },
        )

    def _score_factors(
        self,
        current_user: CurrentUser,
        candidate: ReviewCandidate,
        concept: Concept | None,
    ) -> ReviewScoreFactors:
        return ReviewScoreFactors(
            mastery_gap=self._mastery_gap_factor(current_user, candidate),
            skill_gap=self._skill_gap_factor(current_user, candidate, concept),
            relevance=_unavailable_factor(
                ReviewScoreFactorName.RELEVANCE,
                source="4D-4 LearnerRelevanceResult",
                reason="ReviewCandidate does not yet identify a trusted source LearningObject, so existing LearnerRelevance cannot be consumed without inventing a content association.",
            ),
            learning_value=_unavailable_factor(
                ReviewScoreFactorName.LEARNING_VALUE,
                source="4D-4 LearnerRelevanceResult.learning_value",
                reason="Learning value remains owned by LearnerRelevance and is unavailable for review candidates until a trusted LearningObject association exists.",
            ),
            difficulty_fit=_unavailable_factor(
                ReviewScoreFactorName.DIFFICULTY_FIT,
                source="4D-4 LearnerRelevanceResult.difficulty_fit",
                reason="Difficulty fit remains owned by LearnerRelevance and is unavailable for review candidates until a trusted LearningObject association exists.",
            ),
            overdue_signal=_overdue_signal_factor(candidate),
        )

    def _mastery_gap_factor(self, current_user: CurrentUser, candidate: ReviewCandidate) -> ReviewScoreFactor:
        dimension = REVIEW_MASTERY_DIMENSIONS.get(candidate.review_mode)
        if dimension is None:
            return _unavailable_factor(
                ReviewScoreFactorName.MASTERY_GAP,
                source="ConceptMastery",
                reason=f"No mastery dimension mapping exists for review mode {candidate.review_mode}.",
            )
        mastery = self.concept_mastery.get_for_user(user_id=current_user.id, concept_id=candidate.concept_id)
        if mastery is None:
            return _unavailable_factor(
                ReviewScoreFactorName.MASTERY_GAP,
                source="ConceptMastery",
                reason="No trusted ConceptMastery row exists for this user and concept.",
            )
        if mastery.sample_count <= 0:
            return _unavailable_factor(
                ReviewScoreFactorName.MASTERY_GAP,
                source="ConceptMastery",
                reason="ConceptMastery exists but has no trusted samples.",
            )
        value = 1 - _mastery_value(mastery, dimension)
        return _available_factor(
            ReviewScoreFactorName.MASTERY_GAP,
            value=value,
            source=f"ConceptMastery.{dimension.value}",
            reason="Uses existing mastery as an inverse gap; no mastery is recalculated.",
        )

    def _skill_gap_factor(
        self,
        current_user: CurrentUser,
        candidate: ReviewCandidate,
        concept: Concept | None,
    ) -> ReviewScoreFactor:
        skill = _skill_for_candidate(candidate, concept)
        if skill is None:
            return _unavailable_factor(
                ReviewScoreFactorName.SKILL_GAP,
                source="LearnerSkillState",
                reason=f"No deterministic skill mapping exists for review mode {candidate.review_mode}.",
            )
        if concept is None or not (language_code := (concept.language_code or "").strip().casefold()):
            return _unavailable_factor(
                ReviewScoreFactorName.SKILL_GAP,
                source="Concept.language_code",
                reason="No trusted concept language is available for LearnerSkillState lookup.",
            )
        skill_state = self.learner_skill_states.get_for_user(
            user_id=current_user.id,
            language_code=language_code,
            skill=skill.value,
        )
        if skill_state is None:
            return _unavailable_factor(
                ReviewScoreFactorName.SKILL_GAP,
                source="LearnerSkillState",
                reason="No trusted LearnerSkillState row exists for this user, language, and skill.",
            )
        if skill_state.sample_count <= 0:
            return _unavailable_factor(
                ReviewScoreFactorName.SKILL_GAP,
                source="LearnerSkillState",
                reason="LearnerSkillState exists but has no trusted samples.",
            )
        return _available_factor(
            ReviewScoreFactorName.SKILL_GAP,
            value=1 - skill_state.score,
            source=f"LearnerSkillState.{skill.value}",
            reason="Uses existing skill state as an inverse gap; no skill state is recalculated.",
        )


def apply_effective_review_score_weights(factors: ReviewScoreFactors) -> ReviewScoreFactors:
    factor_map = {
        ReviewScoreFactorName.MASTERY_GAP: factors.mastery_gap,
        ReviewScoreFactorName.SKILL_GAP: factors.skill_gap,
        ReviewScoreFactorName.RELEVANCE: factors.relevance,
        ReviewScoreFactorName.LEARNING_VALUE: factors.learning_value,
        ReviewScoreFactorName.DIFFICULTY_FIT: factors.difficulty_fit,
        ReviewScoreFactorName.OVERDUE_SIGNAL: factors.overdue_signal,
    }
    available_weight = sum(factor.configured_weight for factor in factor_map.values() if factor.value is not None)
    updates = {}
    for name, factor in factor_map.items():
        if factor.value is None or available_weight <= 0:
            updates[name.value] = factor.model_copy(update={"effective_weight": 0, "weighted_score": 0})
            continue
        effective_weight = factor.configured_weight / available_weight
        updates[name.value] = factor.model_copy(
            update={
                "effective_weight": _rounded(effective_weight),
                "weighted_score": _rounded(factor.value * effective_weight),
            }
        )
    return ReviewScoreFactors(**updates)


def total_review_score(factors: ReviewScoreFactors) -> float:
    return _rounded(
        factors.mastery_gap.weighted_score
        + factors.skill_gap.weighted_score
        + factors.relevance.weighted_score
        + factors.learning_value.weighted_score
        + factors.difficulty_fit.weighted_score
        + factors.overdue_signal.weighted_score
    )


def _unscored_from_eligibility(
    eligibility: ReviewCandidateEligibility,
    *,
    generated_at: datetime,
) -> ReviewCandidateScore:
    return ReviewCandidateScore(
        candidate_id=eligibility.candidate_id,
        concept_id=eligibility.concept_id,
        review_mode=eligibility.review_mode,
        review_state_id=eligibility.review_state_id,
        source_review_state_version=eligibility.source_review_state_version,
        language_code=eligibility.language_code,
        candidate_status=eligibility.candidate_status,
        eligible=False,
        score=None,
        factors=None,
        eligibility=eligibility,
        scoring_policy_version=REVIEW_SCORING_POLICY_VERSION,
        generated_at=generated_at,
        metadata={
            "scoring": "not_applied",
            "reason": "candidate_not_eligible",
            "ranking": "not_applied",
            "selection": "not_applied",
        },
    )


def _overdue_signal_factor(candidate: ReviewCandidate) -> ReviewScoreFactor:
    if candidate.status != ReviewCandidateStatus.OVERDUE:
        value = 0
    else:
        value = candidate.overdue_by_seconds / (
            candidate.overdue_by_seconds + REVIEW_OVERDUE_NORMALIZATION_SECONDS
        )
    return _available_factor(
        ReviewScoreFactorName.OVERDUE_SIGNAL,
        value=value,
        source="ReviewCandidate.overdue_by_seconds",
        reason="Bounded urgency signal derived from trusted ReviewState due_at; no FSRS transition is performed.",
    )


def _available_factor(
    name: ReviewScoreFactorName,
    *,
    value: float,
    source: str,
    reason: str,
) -> ReviewScoreFactor:
    return ReviewScoreFactor(
        name=name,
        value=_bounded(value),
        configured_weight=REVIEW_SCORING_WEIGHTS[name],
        status=ReviewScoreFactorStatus.AVAILABLE,
        source=source,
        reason=reason,
    )


def _unavailable_factor(name: ReviewScoreFactorName, *, source: str, reason: str) -> ReviewScoreFactor:
    return ReviewScoreFactor(
        name=name,
        value=None,
        configured_weight=REVIEW_SCORING_WEIGHTS[name],
        status=ReviewScoreFactorStatus.UNAVAILABLE,
        source=source,
        reason=reason,
    )


def _mastery_value(mastery: ConceptMastery, dimension: MasteryDimension) -> float:
    return float(getattr(mastery, dimension.value))


def _skill_for_candidate(candidate: ReviewCandidate, concept: Concept | None) -> SkillType | None:
    if candidate.review_mode in {ReviewMode.CONCEPT_TO_MEANING, ReviewMode.MEANING_TO_CONCEPT}:
        return SkillType.VOCABULARY
    if candidate.review_mode == ReviewMode.AUDIO_TO_TEXT:
        return SkillType.LISTENING
    if candidate.review_mode == ReviewMode.TEXT_TO_MEANING:
        return SkillType.READING
    if candidate.review_mode == ReviewMode.PRODUCTION_PROMPT and concept is not None and concept.type == ConceptType.GRAMMAR:
        return SkillType.GRAMMAR
    return None


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ReviewScoringError(f"{field_name} must be a datetime")
    if value.tzinfo is None:
        raise ReviewScoringError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _bounded(value: float) -> float:
    return max(0, min(1, _rounded(value)))


def _rounded(value: float) -> float:
    return round(float(value), 3)

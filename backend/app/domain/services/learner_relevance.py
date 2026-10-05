from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType, LearningObject
from app.domain.models.learner import ConceptMastery, LearnerSkillState, MasteryState, SkillType
from app.domain.models.relevance import LearnerRelevanceResult, RelevanceFactor
from app.domain.models.v3 import UserLanguagePreference
from app.repositories.v3.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository


class LearnerRelevanceError(ValueError):
    pass


FACTOR_WEIGHTS = {
    "mastery_gap": 0.40,
    "skill_gap": 0.25,
    "learning_value": 0.20,
    "difficulty_fit": 0.15,
}

ACTIVITY_SKILLS = {
    "mcq": [SkillType.VOCABULARY, SkillType.READING],
    "cloze": [SkillType.VOCABULARY, SkillType.READING],
    "dictation": [SkillType.LISTENING],
    "translation": [SkillType.READING],
    "sentence_build": [SkillType.GRAMMAR],
    "speaking": [SkillType.SPEAKING],
    "shadowing": [SkillType.LISTENING, SkillType.SPEAKING, SkillType.PRONUNCIATION],
    "roleplay": [SkillType.SPEAKING],
    "review": [SkillType.VOCABULARY, SkillType.READING],
}

CONCEPT_TYPE_SKILLS = {
    ConceptType.GRAMMAR: [SkillType.GRAMMAR],
    ConceptType.PRONUNCIATION: [SkillType.PRONUNCIATION],
    ConceptType.PRAGMATICS: [SkillType.SPEAKING],
}


class LearnerRelevanceService:
    def __init__(
        self,
        *,
        learning_objects: LearningObjectRepository,
        concepts: ConceptRepository,
        concept_mastery: ConceptMasteryRepository,
        learner_skill_states: LearnerSkillStateRepository,
        language_preferences: UserLanguagePreferenceRepository,
    ):
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.concept_mastery = concept_mastery
        self.learner_skill_states = learner_skill_states
        self.language_preferences = language_preferences

    def score_learning_object(self, current_user: CurrentUser, learning_object_id: UUID) -> LearnerRelevanceResult:
        learning_object = self.learning_objects.get_by_id(learning_object_id)
        if learning_object is None:
            raise LearnerRelevanceError("LearningObject not found")
        concept = self.concepts.get_by_id(learning_object.concept_id)
        if concept is None:
            return _ineligible_result(
                learning_object=learning_object,
                concept_id=learning_object.concept_id,
                language_code=None,
                reason="Concept not found for LearningObject",
            )

        language_code = _normalize_language(concept.language_code)
        preference = self.language_preferences.get_by_language_for_user(
            user_id=current_user.id,
            language_code=language_code,
        )
        if preference is None:
            return _ineligible_result(
                learning_object=learning_object,
                concept_id=concept.id,
                language_code=language_code,
                reason=f"User has no active language preference for {language_code}",
            )

        target_skills = infer_target_skills(learning_object, concept)
        mastery = self.concept_mastery.get_for_user(user_id=current_user.id, concept_id=concept.id)
        skill_states = [
            state
            for skill in target_skills
            if (
                state := self.learner_skill_states.get_for_user(
                    user_id=current_user.id,
                    language_code=language_code,
                    skill=skill.value,
                )
            )
            is not None
        ]
        return LearnerRelevanceScorer().score(
            learning_object=learning_object,
            concept=concept,
            language_preference=preference,
            mastery=mastery,
            skill_states=skill_states,
            target_skills=target_skills,
        )


class LearnerRelevanceScorer:
    def score(
        self,
        *,
        learning_object: LearningObject,
        concept: Concept,
        language_preference: UserLanguagePreference,
        mastery: ConceptMastery | None,
        skill_states: list[LearnerSkillState],
        target_skills: list[SkillType] | None = None,
    ) -> LearnerRelevanceResult:
        _ = language_preference
        language_code = _normalize_language(concept.language_code)
        skills = target_skills if target_skills is not None else infer_target_skills(learning_object, concept)
        factors = {
            "mastery_gap": mastery_gap_factor(mastery),
            "skill_gap": skill_gap_factor(skill_states, skills),
            "learning_value": learning_value_factor(learning_object),
            "difficulty_fit": difficulty_fit_factor(learning_object, skill_states, skills),
        }
        factors = _apply_effective_weights(factors)
        relevance_score = _bounded(sum(factor.weighted_score for factor in factors.values()))
        return LearnerRelevanceResult(
            learning_object_id=learning_object.id,
            concept_id=concept.id,
            language_code=language_code,
            eligible=True,
            eligibility_reason="language_preference_match",
            relevance_score=relevance_score,
            priority_score=relevance_score,
            target_skills=skills,
            factors=factors,
            explanation=_explain(factors, relevance_score),
            completeness=_bounded(sum(1 for factor in factors.values() if factor.value is not None) / len(FACTOR_WEIGHTS)),
            messages=["priority_score currently mirrors relevance_score; planner-specific priority is deferred."],
        )


def infer_target_skills(learning_object: LearningObject, concept: Concept) -> list[SkillType]:
    skills: list[SkillType] = []
    for activity_type in learning_object.supported_activity_types:
        for skill in ACTIVITY_SKILLS.get(str(activity_type), []):
            if skill not in skills:
                skills.append(skill)
    if not skills:
        for skill in CONCEPT_TYPE_SKILLS.get(concept.type, [SkillType.VOCABULARY]):
            if skill not in skills:
                skills.append(skill)
    return skills


def mastery_gap_factor(mastery: ConceptMastery | None) -> RelevanceFactor:
    weight = FACTOR_WEIGHTS["mastery_gap"]
    if mastery is None or mastery.state == MasteryState.UNKNOWN or mastery.sample_count == 0:
        return RelevanceFactor(
            name="mastery_gap",
            value=0.72,
            configured_weight=weight,
            status="available",
            reason="No observed mastery; treated as discovery relevance, not poor performance.",
        )
    if mastery.state == MasteryState.MASTERED:
        value = 0.12
        reason = "Concept is mastered, so learner relevance is lower."
    else:
        uncertainty_adjustment = (1 - mastery.confidence) * 0.10
        value = _bounded((1 - mastery.overall) * 0.90 + uncertainty_adjustment)
        reason = "Concept has an observed mastery gap; confidence is used only as uncertainty adjustment."
    return RelevanceFactor(
        name="mastery_gap",
        value=value,
        configured_weight=weight,
        status="available",
        reason=reason,
    )


def skill_gap_factor(skill_states: list[LearnerSkillState], target_skills: list[SkillType]) -> RelevanceFactor:
    weight = FACTOR_WEIGHTS["skill_gap"]
    if not target_skills:
        return _unavailable_factor("skill_gap", weight, "No trusted target skill could be inferred.")
    relevant = [state for state in skill_states if state.skill in target_skills]
    if not relevant:
        return _unavailable_factor("skill_gap", weight, "No learner skill state exists for inferred target skills.")
    average_score = sum(state.score for state in relevant) / len(relevant)
    return RelevanceFactor(
        name="skill_gap",
        value=_bounded(1 - average_score),
        configured_weight=weight,
        status="available",
        reason="Relevant learner skill states were found; lower skill score increases relevance.",
    )


def learning_value_factor(learning_object: LearningObject) -> RelevanceFactor:
    weight = FACTOR_WEIGHTS["learning_value"]
    if learning_object.learning_value_score is None:
        return _unavailable_factor("learning_value", weight, "LearningObject has no learning_value_score.")
    return RelevanceFactor(
        name="learning_value",
        value=_bounded(learning_object.learning_value_score),
        configured_weight=weight,
        status="available",
        reason="LearningObject learning_value_score is content-level value, not mastery.",
    )


def difficulty_fit_factor(
    learning_object: LearningObject,
    skill_states: list[LearnerSkillState],
    target_skills: list[SkillType],
) -> RelevanceFactor:
    weight = FACTOR_WEIGHTS["difficulty_fit"]
    if learning_object.difficulty_score is None:
        return _unavailable_factor("difficulty_fit", weight, "LearningObject has no difficulty_score.")
    relevant = [state for state in skill_states if state.skill in target_skills]
    if not relevant:
        return _unavailable_factor("difficulty_fit", weight, "No relevant skill state exists to estimate difficulty fit.")
    learner_level = sum(state.score for state in relevant) / len(relevant)
    ideal = min(learner_level + 0.15, 1)
    distance = abs(learning_object.difficulty_score - ideal)
    value = _bounded(1 - (distance / 0.60))
    if learning_object.difficulty_score > learner_level + 0.45:
        reason = "Difficulty appears too difficult for current demonstrated skill."
    elif learning_object.difficulty_score < learner_level - 0.25:
        reason = "Difficulty appears too easy for current demonstrated skill."
    else:
        reason = "Difficulty is near the learner's demonstrated level with a slight challenge."
    return RelevanceFactor(
        name="difficulty_fit",
        value=value,
        configured_weight=weight,
        status="available",
        reason=reason,
    )


def _apply_effective_weights(factors: dict[str, RelevanceFactor]) -> dict[str, RelevanceFactor]:
    available_weight = sum(factor.configured_weight for factor in factors.values() if factor.value is not None)
    if available_weight <= 0:
        return factors
    return {
        name: factor.model_copy(
            update={
                "effective_weight": _bounded(factor.configured_weight / available_weight) if factor.value is not None else 0,
                "weighted_score": _bounded(
                    factor.value * (factor.configured_weight / available_weight)
                )
                if factor.value is not None
                else 0,
            }
        )
        for name, factor in factors.items()
    }


def _explain(factors: dict[str, RelevanceFactor], relevance_score: float) -> str:
    available = {name: factor for name, factor in factors.items() if factor.value is not None}
    if not available:
        return "No eligible scoring factors are available."
    strongest = max(available.values(), key=lambda factor: factor.weighted_score)
    if relevance_score >= 0.70:
        band = "High"
    elif relevance_score >= 0.40:
        band = "Moderate"
    else:
        band = "Low"
    return f"{band} priority because {strongest.name.replace('_', ' ')} is the strongest available factor."


def _ineligible_result(
    *,
    learning_object: LearningObject,
    concept_id: UUID,
    language_code: str | None,
    reason: str,
) -> LearnerRelevanceResult:
    return LearnerRelevanceResult(
        learning_object_id=learning_object.id,
        concept_id=concept_id,
        language_code=language_code,
        eligible=False,
        eligibility_reason=reason,
        relevance_score=0,
        priority_score=0,
        factors={},
        explanation=f"Ineligible: {reason}.",
        completeness=0,
    )


def _unavailable_factor(name: str, weight: float, reason: str) -> RelevanceFactor:
    return RelevanceFactor(
        name=name,
        value=None,
        configured_weight=weight,
        status="unavailable",
        reason=reason,
    )


def _normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()


def _bounded(value: float) -> float:
    return round(min(max(value, 0), 1), 3)

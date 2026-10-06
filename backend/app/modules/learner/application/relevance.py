from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.content.contracts import Concept, LearningObject
from app.modules.learner.domain.relevance import (
    LearnerRelevanceResult,
    LearnerRelevanceScorer,
    infer_target_skills,
    ineligible_relevance_result,
    normalize_language_code,
)
from app.modules.learner.application.ports import (
    ConceptMasteryReader,
    ConceptReader,
    LanguagePreferenceStore,
    LearningObjectReader,
    SkillStateStore,
)


class LearnerRelevanceError(ValueError):
    pass


class LearnerRelevanceService:
    def __init__(
        self,
        *,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader,
        concept_mastery: ConceptMasteryReader,
        learner_skill_states: SkillStateStore,
        language_preferences: LanguagePreferenceStore,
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
            return ineligible_relevance_result(
                learning_object=learning_object,
                concept_id=learning_object.concept_id,
                language_code=None,
                reason="Concept not found for LearningObject",
            )

        language_code = normalize_language_code(concept.language_code)
        preference = self.language_preferences.get_by_language_for_user(
            user_id=current_user.id,
            language_code=language_code,
        )
        if preference is None:
            return ineligible_relevance_result(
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



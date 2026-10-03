from uuid import UUID

from app.domain.models.auth import CurrentUser
from app.domain.models.learner import ActivityType
from app.domain.models.knowledge import LearningObject
from app.domain.models.planner import (
    CandidateScoringEvaluation,
    CandidateSequencingEvaluation,
    EligibilityEvaluation,
    PlannerContext,
    PlannerDecision,
    PlannerRequest,
    SessionAssemblyResult,
)
from app.domain.services.activity_evidence_policy import resolve_activity_policy
from app.domain.services.candidate_generation import CandidateGenerationError, CandidateGenerator
from app.domain.services.candidate_eligibility import EligibilityEvaluator
from app.domain.services.candidate_selection import DiversitySelector, Sequencer
from app.domain.services.candidate_scoring import CandidateScorer
from app.domain.services.learner_relevance import LearnerRelevanceScorer, infer_target_skills
from app.domain.services.session_assembly import SessionAssembler
from app.repositories.v3.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository


class PlannerError(ValueError):
    pass


class PlannerNotImplementedError(PlannerError):
    pass


class PlannerService:
    def __init__(
        self,
        *,
        languages: LanguageRepository,
        language_preferences: UserLanguagePreferenceRepository,
        learner_skill_states: LearnerSkillStateRepository,
        learning_objects: LearningObjectRepository | None = None,
        concepts: ConceptRepository | None = None,
        concept_mastery: ConceptMasteryRepository | None = None,
        sessions: LearningSessionRepository | None = None,
        activities: SessionActivityRepository | None = None,
    ):
        self.languages = languages
        self.language_preferences = language_preferences
        self.learner_skill_states = learner_skill_states
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.concept_mastery = concept_mastery
        self.sessions = sessions
        self.activities = activities

    def build_context(self, current_user: CurrentUser, request: PlannerRequest) -> PlannerContext:
        target_language_code = self._target_language_code(current_user, request)
        if self.languages.get_active(target_language_code) is None:
            raise PlannerError(f"Unknown or inactive language: {target_language_code}")
        preference = self.language_preferences.get_by_language_for_user(
            user_id=current_user.id,
            language_code=target_language_code,
        )
        if preference is None:
            raise PlannerError(f"Current user has no language preference for {target_language_code}")
        skill_states = self.learner_skill_states.list_for_user(current_user.id, target_language_code)
        return PlannerContext(
            user_id=current_user.id,
            target_language_code=target_language_code,
            language_preference=preference,
            learner_skill_states=skill_states,
            activity_evidence_policies=[resolve_activity_policy(activity_type) for activity_type in ActivityType],
            metadata={
                "round": "5C",
                "candidate_generation": "available_for_single_learning_object",
                "planning": "not_implemented",
                "scoring": "not_implemented",
                "selection": "not_implemented",
                "sequencing": "not_implemented",
                "assembly": "not_implemented",
                "requested_goal": request.goal.value,
                "session_type": request.constraints.session_type.value,
                "time_budget_seconds": request.constraints.time_budget_seconds,
                "max_activities": request.constraints.max_activities,
            },
        )

    def plan(self, current_user: CurrentUser, request: PlannerRequest) -> PlannerDecision:
        context = self.build_context(current_user, request)
        _ = context
        raise PlannerNotImplementedError(
            "Adaptive planning is not implemented in Round 5B; only trusted context and single-object candidate generation are available."
        )

    def generate_candidates_for_learning_object(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_object_id,
    ) -> PlannerContext:
        if self.learning_objects is None or self.concepts is None:
            raise PlannerError("Planner candidate repositories are not configured")
        context = self.build_context(current_user, request)
        learning_object = self.learning_objects.get_by_id(learning_object_id)
        if learning_object is None:
            raise PlannerError("LearningObject not found")
        concept = self.concepts.get_by_id(learning_object.concept_id)
        if concept is None:
            raise PlannerError("Concept not found for LearningObject")
        try:
            candidates = CandidateGenerator().generate(
                learning_object=learning_object,
                concept=concept,
                target_language_code=context.target_language_code,
            )
        except CandidateGenerationError as exc:
            raise PlannerError(str(exc)) from exc
        return context.model_copy(
            update={
                "relevant_learning_objects": [learning_object],
                "candidates": candidates,
                "metadata": {
                    **context.metadata,
                    "candidate_generation": "generated_for_single_learning_object",
                    "learning_object_id": str(learning_object.id),
                    "candidate_count": len(candidates),
                },
            }
        )

    def evaluate_eligibility_for_learning_object(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_object_id,
    ) -> EligibilityEvaluation:
        context = self.generate_candidates_for_learning_object(current_user, request, learning_object_id)
        return EligibilityEvaluator().filter(candidates=context.candidates, context=context, request=request)

    def score_candidates_for_learning_object(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_object_id,
    ) -> CandidateScoringEvaluation:
        context = self.generate_candidates_for_learning_object(current_user, request, learning_object_id)
        context = self._attach_learner_relevance(context)
        evaluation = EligibilityEvaluator().filter(candidates=context.candidates, context=context, request=request)
        return CandidateScorer().score(evaluation=evaluation, context=context, request=request)

    def order_candidates_for_learning_object(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_object_id,
    ) -> CandidateSequencingEvaluation:
        scoring = self.score_candidates_for_learning_object(current_user, request, learning_object_id)
        selection = DiversitySelector().select(scoring=scoring, request=request)
        return Sequencer().sequence(selection=selection)

    def assemble_session_for_learning_object(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_object_id,
    ) -> SessionAssemblyResult:
        if self.sessions is None or self.activities is None:
            raise PlannerError("Planner session repositories are not configured")
        ordering = self.order_candidates_for_learning_object(current_user, request, learning_object_id)
        try:
            return SessionAssembler(sessions=self.sessions, activities=self.activities).assemble(
                current_user=current_user,
                request=request,
                ordering=ordering,
            )
        except Exception as exc:
            raise PlannerError(str(exc)) from exc

    def order_candidates_for_learning_objects(
        self,
        current_user: CurrentUser,
        request: PlannerRequest,
        learning_objects: list[LearningObject],
        *,
        allowed_activity_types: set[ActivityType],
        max_per_concept: int = 1,
        trusted_concepts: dict | None = None,
        executable_activity_types_by_object: dict[UUID, set[ActivityType]] | None = None,
    ) -> CandidateSequencingEvaluation:
        """Run the existing planner stages over a trusted, server-scoped pool."""
        if self.concepts is None or self.concept_mastery is None:
            raise PlannerError("Planner candidate repositories are not configured")
        context = self.build_context(current_user, request)
        concepts_by_id = trusted_concepts or {
            item.id: item for item in self.concepts.list_by_ids(
                list({row.concept_id for row in learning_objects}),
            )
        }
        mastery_by_concept = {
            item.concept_id: item
            for item in self.concept_mastery.list_for_user_concepts(
                user_id=current_user.id, concept_ids=list(concepts_by_id),
            )
        }
        candidates = []
        relevance_by_object = {}
        for learning_object in learning_objects:
            concept = concepts_by_id.get(learning_object.concept_id)
            if concept is None or concept.language_code != context.target_language_code:
                continue
            try:
                generated = CandidateGenerator().generate(
                    learning_object=learning_object,
                    concept=concept,
                    target_language_code=context.target_language_code,
                )
            except CandidateGenerationError:
                continue
            target_skills = infer_target_skills(learning_object, concept)
            skill_states = [state for state in context.learner_skill_states if state.skill in target_skills]
            relevance = LearnerRelevanceScorer().score(
                learning_object=learning_object, concept=concept,
                language_preference=context.language_preference,
                mastery=mastery_by_concept.get(concept.id), skill_states=skill_states,
                target_skills=target_skills,
            )
            relevance_by_object[learning_object.id] = relevance
            candidates.extend(
                item.model_copy(update={"relevance": relevance})
                for item in generated
                if item.activity_type in allowed_activity_types
                and (executable_activity_types_by_object is None
                     or item.activity_type in executable_activity_types_by_object.get(learning_object.id, set()))
            )
        if not candidates:
            raise PlannerError("No suitable practice activities are available for this video")
        context = context.model_copy(update={
            "relevant_learning_objects": learning_objects,
            "concept_mastery": list(mastery_by_concept.values()),
            "learner_relevance": list(relevance_by_object.values()),
            "candidates": candidates,
        })
        evaluation = EligibilityEvaluator().filter(candidates=context.candidates, context=context, request=request)
        scoring = CandidateScorer().score(evaluation=evaluation, context=context, request=request)
        selection = DiversitySelector().select(
            scoring=scoring, request=request, max_per_concept=max_per_concept,
        )
        return Sequencer().sequence(selection=selection)

    def _attach_learner_relevance(self, context: PlannerContext) -> PlannerContext:
        if not context.relevant_learning_objects or self.concepts is None:
            return context
        relevance_by_object = {}
        mastery_by_concept = {}
        for learning_object in context.relevant_learning_objects:
            concept = self.concepts.get_by_id(learning_object.concept_id)
            if concept is None:
                continue
            if concept.id not in mastery_by_concept:
                mastery_by_concept[concept.id] = (
                    self.concept_mastery.get_for_user(user_id=context.user_id, concept_id=concept.id)
                    if self.concept_mastery is not None else None
                )
            target_skills = infer_target_skills(learning_object, concept)
            skill_states = [state for state in context.learner_skill_states if state.skill in target_skills]
            relevance_by_object[learning_object.id] = LearnerRelevanceScorer().score(
                learning_object=learning_object,
                concept=concept,
                language_preference=context.language_preference,
                mastery=mastery_by_concept[concept.id],
                skill_states=skill_states,
                target_skills=target_skills,
            )
        candidates = [candidate.model_copy(update={"relevance": relevance_by_object.get(candidate.learning_object_id)})
                      for candidate in context.candidates]
        return context.model_copy(
            update={
                "concept_mastery": [item for item in mastery_by_concept.values() if item is not None],
                "learner_relevance": list(relevance_by_object.values()),
                "candidates": candidates,
                "metadata": {
                    **context.metadata,
                    "round": "5D",
                    "relevance_source": "4d4_learner_relevance_scorer",
                    "scoring": "available_for_single_learning_object",
                },
            }
        )

    def _target_language_code(self, current_user: CurrentUser, request: PlannerRequest) -> str:
        requested = request.constraints.target_language_code
        if requested:
            return requested
        preferences = self.language_preferences.list_for_user(current_user.id)
        if not preferences:
            raise PlannerError("Current user has no language preferences")
        primary = next((preference for preference in preferences if preference.is_primary), None)
        return (primary or preferences[0]).language_code.strip().casefold()

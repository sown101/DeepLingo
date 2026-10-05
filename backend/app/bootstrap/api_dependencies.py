"""FastAPI dependency factories for the learner API.

Routers import these factories; they must not construct object graphs or import
factories from another router. Tests override these exact function objects via
``app.dependency_overrides``, so routers must reference them, never wrap them.
"""
from fastapi import Depends, HTTPException, status

from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.domain.services.learner_model import LearnerModelService
from app.domain.services.activity_attempt import ActivityAttemptService
from app.domain.services.activity_generation import (
    AIActivityGenerator,
    ActivityGenerationService,
    CompositeActivityGenerator,
    DeterministicActivityGenerator,
)
from app.domain.services.activity_execution import ExecutionDeliveryService
from app.domain.services.activity_persistence import ActivityPersistenceService
from app.domain.services.activity_validation import ActivityValidationService
from app.domain.services.planner import PlannerService
from app.domain.services.review_state import ReviewStateService
from app.domain.services.review_candidates import ReviewCandidateService
from app.domain.services.review_eligibility import ReviewEligibilityService
from app.domain.services.review_scoring import ReviewScoringService
from app.domain.services.review_selection import ReviewSelectionService
from app.domain.services.review_context import ReviewContextResolver
from app.domain.services.review_activity_mapping import ReviewActivityMapper
from app.domain.services.review_activity_materialization import ReviewActivityMaterializationService
from app.domain.services.review_session_orchestration import ReviewSessionOrchestrationService
from app.repositories.v3.attempts import AttemptRepository
from app.repositories.v3.assessment_applications import AssessmentApplicationRepository
from app.repositories.v3.assessments import AssessmentRepository
from app.repositories.v3.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.profiles import ProfileRepository
from app.repositories.v3.review_events import ReviewEventRepository
from app.repositories.v3.review_materializations import ReviewMaterializationRepository
from app.repositories.v3.review_states import ReviewStateRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.segment_romanizations import SegmentRomanizationRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository
from app.repositories.v3.videos import VideoRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider


def get_learner_model_service() -> LearnerModelService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return LearnerModelService(
        profiles=ProfileRepository(supabase_service),
        languages=LanguageRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
        concept_mastery=ConceptMasteryRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
    )


def get_planner_service() -> PlannerService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return PlannerService(
        languages=LanguageRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        concept_mastery=ConceptMasteryRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
    )


def get_activity_generation_service() -> ActivityGenerationService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ActivityGenerationService(
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        videos=VideoRepository(supabase_service),
        translations=SegmentTranslationRepository(supabase_service),
        romanizations=SegmentRomanizationRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        generator=CompositeActivityGenerator(
            deterministic=DeterministicActivityGenerator(),
            ai=AIActivityGenerator(
                provider=OpenAICompatibleLLMProvider(
                    model_name=settings.AI_ACTIVITY_GENERATION_MODEL or None,
                ),
            ),
        ),
    )


def get_activity_validation_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ActivityValidationService:
    return ActivityValidationService(generation_service=generation_service)


def get_activity_persistence_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ActivityPersistenceService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ActivityPersistenceService(
        generation_service=generation_service,
        activities=SessionActivityRepository(supabase_service),
    )


def get_activity_execution_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ExecutionDeliveryService:
    return ExecutionDeliveryService(generation_service=generation_service)


def get_activity_attempt_service(
    execution_service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityAttemptService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ActivityAttemptService(
        execution_service=execution_service,
        attempts=AttemptRepository(supabase_service),
    )


def get_review_state_service() -> ReviewStateService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewStateService(
        review_states=ReviewStateRepository(supabase_service),
        review_events=ReviewEventRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
    )


def get_review_candidate_service() -> ReviewCandidateService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewCandidateService(
        review_states=ReviewStateRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
    )


def get_review_eligibility_service(
    candidate_service: ReviewCandidateService = Depends(get_review_candidate_service),
) -> ReviewEligibilityService:
    return ReviewEligibilityService(candidates=candidate_service)


def get_review_scoring_service(
    eligibility_service: ReviewEligibilityService = Depends(get_review_eligibility_service),
) -> ReviewScoringService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewScoringService(
        eligibility=eligibility_service,
        concept_mastery=ConceptMasteryRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
    )


def get_review_selection_service(
    scoring_service: ReviewScoringService = Depends(get_review_scoring_service),
) -> ReviewSelectionService:
    return ReviewSelectionService(scoring=scoring_service)


def get_review_context_resolver(
    selection_service: ReviewSelectionService = Depends(get_review_selection_service),
) -> ReviewContextResolver:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewContextResolver(
        selection=selection_service,
        concepts=ConceptRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        videos=VideoRepository(supabase_service),
        translations=SegmentTranslationRepository(supabase_service),
        romanizations=SegmentRomanizationRepository(supabase_service),
    )


def get_review_activity_mapper(
    context_resolver: ReviewContextResolver = Depends(get_review_context_resolver),
) -> ReviewActivityMapper:
    return ReviewActivityMapper(context_resolver=context_resolver)


def get_review_activity_materialization_service(
    mapper: ReviewActivityMapper = Depends(get_review_activity_mapper),
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
    validation_service: ActivityValidationService = Depends(get_activity_validation_service),
    persistence_service: ActivityPersistenceService = Depends(get_activity_persistence_service),
    execution_service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ReviewActivityMaterializationService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewActivityMaterializationService(
        mapper=mapper,
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        review_states=ReviewStateRepository(supabase_service),
        materializations=ReviewMaterializationRepository(supabase_service),
        generation_service=generation_service,
        validation_service=validation_service,
        persistence_service=persistence_service,
        execution_service=execution_service,
    )


def get_review_session_orchestration_service(
    selection_service: ReviewSelectionService = Depends(get_review_selection_service),
    materialization_service: ReviewActivityMaterializationService = Depends(get_review_activity_materialization_service),
    execution_service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ReviewSessionOrchestrationService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ReviewSessionOrchestrationService(
        selection=selection_service,
        materialization=materialization_service,
        execution=execution_service,
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        materializations=ReviewMaterializationRepository(supabase_service),
        attempts=AttemptRepository(supabase_service),
        assessments=AssessmentRepository(supabase_service),
        assessment_applications=AssessmentApplicationRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
    )

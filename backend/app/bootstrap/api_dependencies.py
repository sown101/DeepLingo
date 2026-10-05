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

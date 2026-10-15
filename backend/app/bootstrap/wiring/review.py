"""Review module object graph and FastAPI dependency providers."""
from fastapi import Depends


from app.bootstrap.wiring.learning import (
    get_activity_execution_service,
    get_activity_generation_service,
    get_activity_persistence_service,
    get_activity_validation_service,
)
from app.bootstrap.wiring.clients import service_client
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.application.generation import ActivityGenerationService
from app.modules.learning.application.persistence import ActivityPersistenceService
from app.modules.learning.application.validation import ActivityValidationService
from app.modules.review.application.activity_mapping import ReviewActivityMapper
from app.modules.review.application.candidates import ReviewCandidateService
from app.modules.review.application.context import ReviewContextResolver
from app.modules.review.application.eligibility import ReviewEligibilityService
from app.modules.review.application.materialization import ReviewActivityMaterializationService
from app.modules.review.application.request_reads import (
    CachedConceptMasteryReader,
    CachedConceptReader,
    CachedLearnerSkillStateReader,
)
from app.modules.review.application.scheduler import ReviewScheduler
from app.modules.review.application.scoring import ReviewScoringService
from app.modules.review.application.selection import ReviewSelectionService
from app.modules.review.application.session_orchestration import ReviewSessionOrchestrationService
from app.modules.review.application.state import ReviewStateService
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.review.infrastructure.review_events import ReviewEventRepository
from app.modules.review.infrastructure.review_materializations import ReviewMaterializationRepository
from app.modules.review.infrastructure.review_states import ReviewStateRepository
from app.modules.assessment.infrastructure.assessment_applications import (
    AssessmentApplicationRepository,
)
from app.modules.assessment.infrastructure.assessments import AssessmentRepository
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository
from app.modules.content.infrastructure.repositories.learning_objects import (
    LearningObjectRepository,
)
from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
from app.modules.content.infrastructure.repositories.segment_romanizations import (
    SegmentRomanizationRepository,
)
from app.modules.content.infrastructure.repositories.segment_translations import (
    SegmentTranslationRepository,
)
from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
from app.modules.content.infrastructure.repositories.transcript_segments import (
    TranscriptSegmentRepository,
)
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.modules.content.infrastructure.repositories.video_transcripts import (
    VideoTranscriptRepository,
)
from app.modules.content.infrastructure.repositories.videos import VideoRepository


def build_review_scheduler(client) -> ReviewScheduler:
    return ReviewScheduler(
        review_states=ReviewStateRepository(client),
        review_events=ReviewEventRepository(client),
        adapter=FSRSAdapter(),
    )


def get_review_state_service() -> ReviewStateService:
    supabase_service = service_client()
    return ReviewStateService(
        review_states=ReviewStateRepository(supabase_service),
        review_events=ReviewEventRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
    )


def get_review_candidate_service() -> ReviewCandidateService:
    supabase_service = service_client()
    return ReviewCandidateService(
        review_states=ReviewStateRepository(supabase_service),
        # Request-scoped: one batch read, then memoized for eligibility/scoring.
        concepts=CachedConceptReader(ConceptRepository(supabase_service)),
    )


def get_review_eligibility_service(
    candidate_service: ReviewCandidateService = Depends(get_review_candidate_service),
) -> ReviewEligibilityService:
    return ReviewEligibilityService(candidates=candidate_service)


def get_review_scoring_service(
    eligibility_service: ReviewEligibilityService = Depends(get_review_eligibility_service),
) -> ReviewScoringService:
    supabase_service = service_client()
    return ReviewScoringService(
        eligibility=eligibility_service,
        concept_mastery=CachedConceptMasteryReader(ConceptMasteryRepository(supabase_service)),
        learner_skill_states=CachedLearnerSkillStateReader(LearnerSkillStateRepository(supabase_service)),
    )


def get_review_selection_service(
    scoring_service: ReviewScoringService = Depends(get_review_scoring_service),
) -> ReviewSelectionService:
    return ReviewSelectionService(scoring=scoring_service)


def get_review_context_resolver(
    selection_service: ReviewSelectionService = Depends(get_review_selection_service),
) -> ReviewContextResolver:
    supabase_service = service_client()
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
    supabase_service = service_client()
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
    supabase_service = service_client()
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


def get_review_forecast_service():
    """Read-only due-date forecast over the learner's own ReviewStates."""
    from app.modules.review.application.forecast import ReviewForecastService
    return ReviewForecastService(review_states=ReviewStateRepository(service_client()))

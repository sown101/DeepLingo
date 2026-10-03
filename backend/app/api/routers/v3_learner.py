from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies.auth import require_self_scoped_user, require_authenticated_user
from app.core.config import settings
from app.db.supabase import supabase_service
from app.domain.models.auth import CurrentUser
from app.domain.models.activity_attempt import AttemptSubmission, AttemptSubmissionResult
from app.domain.models.activity_client import LearnerActivityProofResult
from app.domain.models.activity_generation import ActivityGenerationResult
from app.domain.models.activity_execution import ActivityExecutionResult
from app.domain.models.activity_persistence import ActivityPersistenceResult, PersistActivityRequest
from app.domain.models.activity_validation import ActivityValidationRequest, ActivityValidationResult
from app.domain.models.learner import (
    ConceptMasteryRead,
    LearnerLanguageProfile,
    LearnerLanguageProfileUpdate,
    LanguagePreferenceUpsertRequest,
    LearnerInitializationRequest,
    LearnerInitializationResult,
    LearnerModelSnapshot,
    LearnerSkillState,
)
from app.domain.models.planner import (
    CandidateScoringEvaluation,
    CandidateSequencingEvaluation,
    EligibilityEvaluation,
    PlannerConstraints,
    PlannerContext,
    PlannerRequest,
    PlannerSessionType,
    PlanningGoal,
    SessionAssemblyResult,
)
from app.domain.models.relevance import LearnerRelevanceResult
from app.domain.models.review import (
    REVIEW_SELECTION_MAX_CANDIDATES,
    ReviewActivityPlan,
    ReviewCandidateList,
    ReviewCandidateScore,
    ReviewCandidateScoreList,
    ReviewContextResolutionResult,
    ReviewMode,
    ReviewSelectionRequest,
    ReviewSelectionResult,
    ReviewStateRead,
)
from app.domain.models.review import ReviewCandidateEligibility, ReviewCandidateEligibilityList
from app.domain.models.review_session import (
    ReviewQueuePreview,
    ReviewSessionNextResult,
    ReviewSessionStartRequest,
    ReviewSessionStartResult,
    ReviewSessionState,
)
from app.domain.models.v3 import Profile, UserLanguagePreference
from app.domain.services.learner_model import LearnerModelError, LearnerModelService
from app.domain.services.learner_relevance import LearnerRelevanceError, LearnerRelevanceService
from app.domain.services.activity_attempt import ActivityAttemptError, ActivityAttemptService
from app.domain.services.activity_generation import (
    AIActivityGenerator,
    ActivityGenerationError,
    ActivityGenerationService,
    CompositeActivityGenerator,
    DeterministicActivityGenerator,
)
from app.domain.services.activity_execution import ActivityExecutionError, ExecutionDeliveryService
from app.domain.services.activity_persistence import ActivityPersistenceError, ActivityPersistenceService
from app.domain.services.activity_validation import ActivityValidationError, ActivityValidationService
from app.domain.services.planner import PlannerError, PlannerService
from app.domain.services.review_state import ReviewStateError, ReviewStateService
from app.domain.services.review_candidates import ReviewCandidateError, ReviewCandidateService
from app.domain.services.review_eligibility import ReviewEligibilityError, ReviewEligibilityService
from app.domain.services.review_scoring import ReviewScoringError, ReviewScoringService
from app.domain.services.review_selection import ReviewSelectionError, ReviewSelectionService
from app.domain.services.review_context import ReviewContextResolutionError, ReviewContextResolver
from app.domain.services.review_activity_mapping import ReviewActivityMapper, ReviewActivityMappingError
from app.domain.services.review_activity_materialization import (
    ReviewActivityMaterializationError,
    ReviewActivityMaterializationService,
)
from app.domain.services.review_session_orchestration import (
    ReviewSessionOrchestrationError,
    ReviewSessionOrchestrationService,
)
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
from app.services.ai.providers import OpenAICompatibleLLMProvider

router = APIRouter()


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


def get_learner_relevance_service() -> LearnerRelevanceService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return LearnerRelevanceService(
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        concept_mastery=ConceptMasteryRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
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


@router.get("/learner/me", response_model=LearnerModelSnapshot)
async def get_learner_snapshot(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerModelSnapshot:
    return service.get_snapshot(current_user)


@router.get("/learner/me/profile", response_model=Profile)
async def get_learner_profile(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> Profile:
    profile = service.get_profile(current_user)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return profile


@router.get("/learner/me/preferences", response_model=list[UserLanguagePreference])
async def list_learner_preferences(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> list[UserLanguagePreference]:
    return service.list_language_preferences(current_user)


@router.get("/learner/me/language-profile", response_model=LearnerLanguageProfile)
async def get_learner_language_profile(
    current_user: CurrentUser = Depends(require_self_scoped_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerLanguageProfile:
    return service.get_language_profile(current_user)


@router.put("/learner/me/language-profile", response_model=LearnerLanguageProfile)
async def update_learner_language_profile(
    request: LearnerLanguageProfileUpdate,
    current_user: CurrentUser = Depends(require_self_scoped_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerLanguageProfile:
    try:
        return service.update_language_profile(current_user, request)
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/learner/me/preferences/{language_code}", response_model=UserLanguagePreference)
async def upsert_learner_preference(
    language_code: str,
    request: LanguagePreferenceUpsertRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> UserLanguagePreference:
    try:
        return service.upsert_language_preference(current_user, language_code=language_code, request=request)
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/relevance/learning-objects/{learning_object_id}", response_model=LearnerRelevanceResult)
async def score_learning_object_relevance(
    learning_object_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerRelevanceService = Depends(get_learner_relevance_service),
) -> LearnerRelevanceResult:
    try:
        return service.score_learning_object(current_user, learning_object_id)
    except LearnerRelevanceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/planner/context", response_model=PlannerContext)
async def get_planner_context(
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> PlannerContext:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.build_context(current_user, request)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/planner/candidates/{learning_object_id}", response_model=PlannerContext)
async def get_planner_candidates_for_learning_object(
    learning_object_id: UUID,
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> PlannerContext:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.generate_candidates_for_learning_object(current_user, request, learning_object_id)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/planner/eligibility/{learning_object_id}", response_model=EligibilityEvaluation)
async def get_planner_eligibility_for_learning_object(
    learning_object_id: UUID,
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> EligibilityEvaluation:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.evaluate_eligibility_for_learning_object(current_user, request, learning_object_id)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/planner/scoring/{learning_object_id}", response_model=CandidateScoringEvaluation)
async def get_planner_scoring_for_learning_object(
    learning_object_id: UUID,
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> CandidateScoringEvaluation:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.score_candidates_for_learning_object(current_user, request, learning_object_id)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/planner/ordering/{learning_object_id}", response_model=CandidateSequencingEvaluation)
async def get_planner_ordering_for_learning_object(
    learning_object_id: UUID,
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> CandidateSequencingEvaluation:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.order_candidates_for_learning_object(current_user, request, learning_object_id)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/planner/sessions/{learning_object_id}", response_model=SessionAssemblyResult)
async def create_planner_session_for_learning_object(
    learning_object_id: UUID,
    target_language_code: str | None = Query(default=None),
    goal: PlanningGoal = Query(default=PlanningGoal.BALANCED),
    time_budget_seconds: int | None = Query(default=None, gt=0, le=7200),
    max_activities: int | None = Query(default=None, gt=0, le=50),
    session_type: PlannerSessionType = Query(default=PlannerSessionType.PRACTICE),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: PlannerService = Depends(get_planner_service),
) -> SessionAssemblyResult:
    try:
        request = PlannerRequest(
            goal=goal,
            constraints=PlannerConstraints(
                target_language_code=target_language_code,
                time_budget_seconds=time_budget_seconds,
                max_activities=max_activities,
                session_type=session_type,
            ),
        )
        return service.assemble_session_for_learning_object(current_user, request, learning_object_id)
    except PlannerError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/session-activities/{session_activity_id}/generation", response_model=LearnerActivityProofResult)
async def inspect_activity_generation_request(
    session_activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> LearnerActivityProofResult:
    try:
        return _safe_generation_proof(service.inspect(current_user, session_activity_id))
    except ActivityGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/session-activities/{session_activity_id}/generate", response_model=LearnerActivityProofResult)
async def generate_activity(
    session_activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> LearnerActivityProofResult:
    try:
        return _safe_generation_proof(service.generate(current_user, session_activity_id))
    except ActivityGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/session-activities/{session_activity_id}/validate", response_model=LearnerActivityProofResult)
async def validate_generated_activity(
    session_activity_id: UUID,
    request: ActivityValidationRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityValidationService = Depends(get_activity_validation_service),
) -> LearnerActivityProofResult:
    try:
        return _safe_validation_proof(
            session_activity_id,
            service.validate(current_user, session_activity_id, request.generated_activity),
        )
    except ActivityValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/session-activities/{session_activity_id}/persist", response_model=LearnerActivityProofResult)
async def persist_validated_activity(
    session_activity_id: UUID,
    request: ActivityValidationRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    validation_service: ActivityValidationService = Depends(get_activity_validation_service),
    persistence_service: ActivityPersistenceService = Depends(get_activity_persistence_service),
) -> LearnerActivityProofResult:
    try:
        validation = validation_service.validate(current_user, session_activity_id, request.generated_activity)
        if validation.validated_activity is None:
            raise ActivityPersistenceError("GeneratedActivity is not valid for persistence")
        persisted = persistence_service.persist(
            current_user,
            session_activity_id,
            PersistActivityRequest(validated_activity=validation.validated_activity),
        )
        return _safe_persistence_proof(persisted)
    except (ActivityValidationError, ActivityPersistenceError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/session-activities/{session_activity_id}/execute", response_model=ActivityExecutionResult)
async def get_activity_execution(
    session_activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityExecutionResult:
    try:
        return service.get_execution(current_user, session_activity_id)
    except ActivityExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post(
    "/learner/me/session-activities/{session_activity_id}/attempts",
    response_model=AttemptSubmissionResult,
)
async def submit_activity_attempt(
    session_activity_id: UUID,
    request: AttemptSubmission,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityAttemptService = Depends(get_activity_attempt_service),
) -> AttemptSubmissionResult:
    try:
        return service.submit_attempt(current_user, session_activity_id, request)
    except ActivityAttemptError as exc:
        raise HTTPException(status_code=_activity_attempt_status_code(str(exc)), detail=str(exc)) from exc


def _activity_attempt_status_code(detail: str) -> int:
    if detail == "attempt_persistence_unavailable":
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if detail == "submission_conflict":
        return status.HTTP_409_CONFLICT
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized or detail == "activity_not_found":
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY


def _safe_generation_proof(result: ActivityGenerationResult) -> LearnerActivityProofResult:
    request = result.request
    return LearnerActivityProofResult(
        status=result.status,
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        generated=result.generated_activity is not None,
        metadata={
            "round": "5I-2",
            "client_safe": True,
            "capability_status": request.capability.status.value,
            "evidence_policy_activity_type": request.capability.evidence_policy.activity_type.value,
            "produces_evidence": request.capability.evidence_policy.produces_evidence,
            "answer_exposed": False,
            "trusted_context_exposed": False,
        },
    )


def _safe_validation_proof(session_activity_id: UUID, result: ActivityValidationResult) -> LearnerActivityProofResult:
    activity_type = (
        result.validated_activity.generated_activity.activity_type
        if result.validated_activity is not None
        else None
    )
    return LearnerActivityProofResult(
        status=result.status.value,
        session_activity_id=session_activity_id,
        activity_type=activity_type,
        generated=True,
        validated=result.validated_activity is not None,
        reason=";".join(result.reasons) if result.reasons else None,
        metadata={
            "round": "5I-2",
            "client_safe": True,
            "checks": result.checks.model_dump(mode="json"),
            "answer_exposed": False,
            "trusted_context_exposed": False,
        },
    )


def _safe_persistence_proof(result: ActivityPersistenceResult) -> LearnerActivityProofResult:
    return LearnerActivityProofResult(
        status=result.status.value,
        session_activity_id=result.session_activity_id,
        activity_type=result.activity_type,
        generated=True,
        validated=result.status.value != "conflict",
        persisted=result.persisted_activity is not None,
        reason=result.reason,
        metadata={
            "round": "5I-2",
            "client_safe": True,
            "persistence_status": result.status.value,
            "answer_exposed": False,
            "trusted_context_exposed": False,
        },
    )


@router.get("/learner/me/skills", response_model=list[LearnerSkillState])
async def list_learner_skill_states(
    language_code: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> list[LearnerSkillState]:
    return service.list_skill_states(current_user, language_code=language_code)


@router.get("/learner/me/concepts/{concept_id}/mastery", response_model=ConceptMasteryRead)
async def get_learner_concept_mastery(
    concept_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> ConceptMasteryRead:
    try:
        return service.get_concept_mastery(current_user, concept_id)
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-states/{concept_id}", response_model=ReviewStateRead)
async def get_learner_review_state(
    concept_id: UUID,
    review_mode: ReviewMode = Query(default=ReviewMode.CONCEPT_TO_MEANING),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewStateService = Depends(get_review_state_service),
) -> ReviewStateRead:
    try:
        return service.get_for_concept(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewStateError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-queue", response_model=ReviewQueuePreview)
async def get_learner_review_queue(
    max_items: int = Query(default=10, ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES),
    target_language_code: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewQueuePreview:
    try:
        return service.preview_queue(
            current_user,
            ReviewSessionStartRequest(max_items=max_items, target_language_code=target_language_code),
        )
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/review-sessions", response_model=ReviewSessionStartResult)
async def start_or_resume_learner_review_session(
    request: ReviewSessionStartRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionStartResult:
    try:
        return service.start_or_resume(current_user, request)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/review-sessions/{session_id}", response_model=ReviewSessionState)
async def get_learner_review_session(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionState:
    try:
        return service.get_state(current_user, session_id)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-sessions/{session_id}/next", response_model=ReviewSessionNextResult)
async def get_next_learner_review_activity(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSessionOrchestrationService = Depends(get_review_session_orchestration_service),
) -> ReviewSessionNextResult:
    try:
        return service.next_activity(current_user, session_id)
    except ReviewSessionOrchestrationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/learner/me/review-candidates", response_model=ReviewCandidateList)
async def list_learner_review_candidates(
    limit: int = Query(default=50, gt=0, le=200),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewCandidateService = Depends(get_review_candidate_service),
) -> ReviewCandidateList:
    try:
        return service.list_candidates(current_user, limit=limit)
    except ReviewCandidateError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/review-candidates/eligibility", response_model=ReviewCandidateEligibilityList)
async def list_learner_review_candidate_eligibility(
    limit: int = Query(default=50, gt=0, le=200),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewEligibilityService = Depends(get_review_eligibility_service),
) -> ReviewCandidateEligibilityList:
    try:
        return service.evaluate_collection(current_user, limit=limit)
    except ReviewEligibilityError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get(
    "/learner/me/review-candidates/scoring",
    response_model=ReviewCandidateScoreList,
    response_model_exclude={"items": {"__all__": {"language_code"}}},
)
async def list_learner_review_candidate_scores(
    limit: int = Query(default=50, gt=0, le=200),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewScoringService = Depends(get_review_scoring_service),
) -> ReviewCandidateScoreList:
    try:
        return service.score_collection(current_user, limit=limit)
    except ReviewScoringError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/review-candidates/selection", response_model=ReviewSelectionResult)
async def select_learner_review_candidates(
    max_candidates: int = Query(default=10, ge=1, le=REVIEW_SELECTION_MAX_CANDIDATES),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewSelectionService = Depends(get_review_selection_service),
) -> ReviewSelectionResult:
    try:
        return service.select_for_user(
            current_user,
            ReviewSelectionRequest(max_candidates=max_candidates),
        )
    except ReviewSelectionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get(
    "/learner/me/review-candidates/{concept_id}/{review_mode}/eligibility",
    response_model=ReviewCandidateEligibility,
)
async def get_learner_review_candidate_eligibility(
    concept_id: UUID,
    review_mode: ReviewMode,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewEligibilityService = Depends(get_review_eligibility_service),
) -> ReviewCandidateEligibility:
    try:
        return service.evaluate_for_identity(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewEligibilityError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/learner/me/review-candidates/{concept_id}/{review_mode}/scoring",
    response_model=ReviewCandidateScore,
)
async def get_learner_review_candidate_score(
    concept_id: UUID,
    review_mode: ReviewMode,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewScoringService = Depends(get_review_scoring_service),
) -> ReviewCandidateScore:
    try:
        return service.score_for_identity(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewScoringError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/learner/me/review-candidates/{concept_id}/{review_mode}/context",
    response_model=ReviewContextResolutionResult,
)
async def get_learner_review_candidate_context(
    concept_id: UUID,
    review_mode: ReviewMode,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewContextResolver = Depends(get_review_context_resolver),
) -> ReviewContextResolutionResult:
    try:
        return service.resolve_for_identity(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewContextResolutionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/learner/me/review-candidates/{concept_id}/{review_mode}/activity-plan",
    response_model=ReviewActivityPlan,
)
async def get_learner_review_candidate_activity_plan(
    concept_id: UUID,
    review_mode: ReviewMode,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewActivityMapper = Depends(get_review_activity_mapper),
) -> ReviewActivityPlan:
    try:
        return service.plan_for_identity(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewActivityMappingError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/learner/me/review-candidates/{concept_id}/{review_mode}/materialize",
    response_model=ActivityExecutionResult,
)
async def materialize_learner_review_activity(
    concept_id: UUID,
    review_mode: ReviewMode,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ReviewActivityMaterializationService = Depends(get_review_activity_materialization_service),
) -> ActivityExecutionResult:
    try:
        return service.materialize_for_identity(
            current_user,
            concept_id=concept_id,
            review_mode=review_mode,
        )
    except ReviewActivityMaterializationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/learner/me/initialize", response_model=LearnerInitializationResult)
async def initialize_learner_model(
    request: LearnerInitializationRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerInitializationResult:
    try:
        return service.initialize(
            current_user,
            language_codes=request.language_codes,
            create_profile=request.create_profile,
        )
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

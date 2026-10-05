from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.modules.identity.api.dependencies import (
    require_self_scoped_user,
    require_authenticated_user,
)
# Transitional compatibility: dependency factories live in the composition root.
# These are the SAME function objects (never wrappers), so existing
# app.dependency_overrides keys keep working. New code imports app.bootstrap directly.
from app.bootstrap.api_dependencies import (  # noqa: F401
    get_activity_attempt_service,
    get_activity_execution_service,
    get_activity_generation_service,
    get_activity_persistence_service,
    get_activity_validation_service,
    get_learner_model_service,
    get_planner_service,
)
from app.modules.identity.contracts import CurrentUser
from app.domain.models.activity_attempt import AttemptSubmission, AttemptSubmissionResult
from app.domain.models.activity_execution import ActivityExecutionResult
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
from app.domain.models.v3 import Profile, UserLanguagePreference
from app.domain.services.learner_model import LearnerModelError, LearnerModelService
from app.domain.services.activity_attempt import ActivityAttemptError, ActivityAttemptService
from app.domain.services.activity_execution import ActivityExecutionError, ExecutionDeliveryService

router = APIRouter()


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

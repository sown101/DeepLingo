from uuid import UUID

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException

from app.modules.identity.api.dependencies import require_authenticated_user
from app.bootstrap.api_dependencies import (
    get_activity_execution_service,
    get_activity_generation_service,
    get_activity_persistence_service,
    get_activity_validation_service,
    get_planner_service,
)
from app.platform.supabase import supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.video_learning_session import (
    VideoLearningSessionNext, VideoLearningSessionStart, VideoLearningStartRequest,
)
from app.domain.services.activity_execution import ExecutionDeliveryService
from app.domain.services.activity_generation import ActivityGenerationService
from app.domain.services.activity_persistence import ActivityPersistenceService
from app.domain.services.activity_validation import ActivityValidationService
from app.domain.services.planner import PlannerService
from app.domain.services.video_learning_session import VideoLearningSessionError, VideoLearningSessionService
from app.modules.assessment.infrastructure.assessment_applications import (
    AssessmentApplicationRepository,
)
from app.modules.assessment.infrastructure.assessments import AssessmentRepository
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learner_videos import LearnerVideoRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.repositories.v3.videos import VideoRepository


router = APIRouter()


def get_video_learning_service(
    planner: PlannerService = Depends(get_planner_service),
    generation: ActivityGenerationService = Depends(get_activity_generation_service),
    validation: ActivityValidationService = Depends(get_activity_validation_service),
    persistence: ActivityPersistenceService = Depends(get_activity_persistence_service),
    execution: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> VideoLearningSessionService:
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Practice service is unavailable")
    return VideoLearningSessionService(
        library=LearnerVideoRepository(supabase_service), videos=VideoRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        segments=TranscriptSegmentRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        preferences=UserLanguagePreferenceRepository(supabase_service),
        planner=planner, sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        generation=generation, validation=validation, persistence=persistence,
        execution=execution, attempts=AttemptRepository(supabase_service),
        assessments=AssessmentRepository(supabase_service),
        assessment_applications=AssessmentApplicationRepository(supabase_service),
    )


@router.post(
    "/learner/me/library/videos/{library_item_id}/learning-sessions",
    response_model=VideoLearningSessionStart,
)
async def start_video_learning_session(
    library_item_id: UUID,
    request: VideoLearningStartRequest = Body(default=VideoLearningStartRequest()),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: VideoLearningSessionService = Depends(get_video_learning_service),
) -> VideoLearningSessionStart:
    _ = request
    try:
        return service.start_or_resume(current_user, library_item_id)
    except VideoLearningSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.get(
    "/learner/me/video-learning-sessions/{session_id}/next",
    response_model=VideoLearningSessionNext,
    response_model_exclude_none=True,
)
async def next_video_learning_activity(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: VideoLearningSessionService = Depends(get_video_learning_service),
) -> VideoLearningSessionNext:
    try:
        return service.next_activity(current_user, session_id)
    except VideoLearningSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc

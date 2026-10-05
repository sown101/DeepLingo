from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_authenticated_user
from app.platform.supabase import supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.library import (
    LearnerVideoImportRequest,
    LearnerVideoImportResponse,
    LibraryVideoDetail,
    LibraryVideoSummary,
)
from app.domain.services.content_ingestion import ContentIngestionError
from app.domain.services.learner_library import LearnerLibraryError, LearnerLibraryService
from app.repositories.v3.learner_videos import LearnerVideoRepository
from app.repositories.v3.video_work_intents import VideoWorkIntentRepository
from app.services.content.dispatcher import ContentWorkDispatcher
from app.services.content.factory import build_content_ingestion_service


router = APIRouter()


def get_learner_library_service() -> LearnerLibraryService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server-side content service is not configured",
        )
    ingestion = build_content_ingestion_service(supabase_service)
    intents = VideoWorkIntentRepository(supabase_service)
    return LearnerLibraryService(
        library=LearnerVideoRepository(supabase_service),
        videos=ingestion.videos,
        transcripts=ingestion.transcripts,
        ingestion=ingestion,
        work_intents=intents,
        dispatcher=ContentWorkDispatcher(intents),
    )


@router.post(
    "/learner/me/library/videos",
    response_model=LearnerVideoImportResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_library_video(
    request: LearnerVideoImportRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerLibraryService = Depends(get_learner_library_service),
) -> LearnerVideoImportResponse:
    try:
        return service.import_video(current_user, request.url)
    except ContentIngestionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code.value, "message": exc.public_message},
        ) from exc
    except LearnerLibraryError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc


@router.get(
    "/learner/me/library/videos",
    response_model=list[LibraryVideoSummary],
)
async def list_library_videos(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerLibraryService = Depends(get_learner_library_service),
) -> list[LibraryVideoSummary]:
    return service.list_videos(current_user)


@router.get(
    "/learner/me/library/videos/{library_item_id}",
    response_model=LibraryVideoDetail,
)
async def get_library_video(
    library_item_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerLibraryService = Depends(get_learner_library_service),
) -> LibraryVideoDetail:
    try:
        return service.get_video(current_user, library_item_id)
    except LearnerLibraryError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc


@router.post(
    "/learner/me/library/videos/{library_item_id}/retry",
    response_model=LearnerVideoImportResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_library_video(
    library_item_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerLibraryService = Depends(get_learner_library_service),
) -> LearnerVideoImportResponse:
    try:
        return service.retry_video(current_user, library_item_id)
    except LearnerLibraryError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc


@router.post(
    "/learner/me/library/videos/{library_item_id}/learning/retry",
    response_model=LearnerVideoImportResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_library_learning_preparation(
    library_item_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerLibraryService = Depends(get_learner_library_service),
) -> LearnerVideoImportResponse:
    try:
        return service.retry_learning(current_user, library_item_id)
    except LearnerLibraryError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.platform.supabase import supabase, supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.content_ingestion import ContentIngestionResult, VideoIngestRequest
from app.domain.models.v3 import TranscriptSegment, Video, VideoTranscript
from app.domain.services.content_ingestion import ContentIngestionError, ContentIngestionService
from app.services.content.factory import build_content_ingestion_service

router = APIRouter()


def get_content_ingestion_service() -> ContentIngestionService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server-side Supabase client is not configured",
        )
    return build_content_ingestion_service(supabase_service)


def get_content_read_service() -> ContentIngestionService:
    if supabase is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase client is not configured",
        )
    return build_content_ingestion_service(supabase)


@router.post("/videos/ingest", response_model=ContentIngestionResult)
async def ingest_video(
    request: VideoIngestRequest,
    current_user: CurrentUser = Depends(require_content_ingestor),
    service: ContentIngestionService = Depends(get_content_ingestion_service),
) -> ContentIngestionResult:
    # Trusted CurrentUser authorizes global ingestion; there is no caller identity field.
    _ = current_user
    try:
        return service.ingest_video(str(request.url), request.target_language)
    except ContentIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc


@router.get("/videos/{video_id}", response_model=Video)
async def get_video(
    video_id: UUID,
    service: ContentIngestionService = Depends(get_content_read_service),
) -> Video:
    video = service.get_video(video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    return video


@router.get("/videos/{video_id}/transcripts", response_model=list[VideoTranscript])
async def list_video_transcripts(
    video_id: UUID,
    service: ContentIngestionService = Depends(get_content_read_service),
) -> list[VideoTranscript]:
    return service.list_transcripts(video_id)


@router.get("/transcripts/{transcript_id}/segments", response_model=list[TranscriptSegment])
async def list_transcript_segments(
    transcript_id: UUID,
    service: ContentIngestionService = Depends(get_content_read_service),
) -> list[TranscriptSegment]:
    return service.list_segments(transcript_id)

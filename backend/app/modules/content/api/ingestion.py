from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.ingestion import ContentIngestionResult, VideoIngestRequest
from app.modules.content.domain.catalog import TranscriptSegment, Video, VideoTranscript
from app.modules.content.application.ingestion import ContentIngestionError, ContentIngestionService
from app.bootstrap.wiring.content import get_content_ingestion_service, get_content_read_service

router = APIRouter()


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

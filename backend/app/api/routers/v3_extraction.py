from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.platform.supabase import supabase
from app.modules.identity.contracts import CurrentUser
from app.domain.models.extraction import CandidateExtractionRequest, CandidateExtractionResult
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.candidate_extraction import CandidateExtractionService, V3CandidateExtractionService
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider

router = APIRouter()


def get_v3_candidate_extraction_service() -> V3CandidateExtractionService:
    if supabase is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase client is not configured",
        )
    return V3CandidateExtractionService(
        segments=TranscriptSegmentRepository(supabase),
        transcripts=VideoTranscriptRepository(supabase),
        extraction=CandidateExtractionService(provider=OpenAICompatibleLLMProvider()),
    )


@router.post("/extraction/candidates", response_model=CandidateExtractionResult)
async def extract_candidates(
    request: CandidateExtractionRequest,
    current_user: CurrentUser = Depends(require_content_ingestor),
    service: V3CandidateExtractionService = Depends(get_v3_candidate_extraction_service),
) -> CandidateExtractionResult:
    _ = current_user
    result = service.extract_by_segment_id(
        request.transcript_segment_id,
        previous_context=request.previous_context,
        next_context=request.next_context,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transcript segment not found")
    return result


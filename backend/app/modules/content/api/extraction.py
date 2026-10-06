from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.extraction import (
    CandidateExtractionRequest,
    CandidateExtractionResult,
)
from app.modules.content.application.candidate_extraction import V3CandidateExtractionService
from app.bootstrap.wiring.content import get_v3_candidate_extraction_service

router = APIRouter()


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


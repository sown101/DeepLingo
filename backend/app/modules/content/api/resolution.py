from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.extraction import CandidateExtractionRequest
from app.modules.content.domain.knowledge import CandidateResolutionResult
from app.modules.content.application.knowledge_resolution import V3CandidateResolutionService
from app.bootstrap.wiring.content import get_v3_candidate_resolution_service

router = APIRouter()


@router.post("/extraction/resolve", response_model=CandidateResolutionResult)
async def extract_and_resolve_candidates(
    request: CandidateExtractionRequest,
    current_user: CurrentUser = Depends(require_content_ingestor),
    service: V3CandidateResolutionService = Depends(get_v3_candidate_resolution_service),
) -> CandidateResolutionResult:
    _ = current_user
    result = service.extract_and_resolve_by_segment_id(
        request.transcript_segment_id,
        previous_context=request.previous_context,
        next_context=request.next_context,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transcript segment not found")
    return result

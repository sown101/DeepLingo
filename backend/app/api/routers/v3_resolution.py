from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.platform.supabase import supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.extraction import CandidateExtractionRequest
from app.domain.models.knowledge import CandidateResolutionResult
from app.domain.services.knowledge_resolution import CandidateResolutionService, V3CandidateResolutionService
from app.repositories.v3.concept_dictionary_links import ConceptDictionaryLinkRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.dictionary_entries import DictionaryEntryRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.candidate_extraction import CandidateExtractionService, V3CandidateExtractionService
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider

router = APIRouter()


def get_v3_candidate_resolution_service() -> V3CandidateResolutionService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return V3CandidateResolutionService(
        segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        extraction=V3CandidateExtractionService(
            segments=TranscriptSegmentRepository(supabase_service),
            transcripts=VideoTranscriptRepository(supabase_service),
            extraction=CandidateExtractionService(provider=OpenAICompatibleLLMProvider()),
        ),
        resolution=CandidateResolutionService(
            concepts=ConceptRepository(supabase_service),
            dictionary_entries=DictionaryEntryRepository(supabase_service),
            concept_dictionary_links=ConceptDictionaryLinkRepository(supabase_service),
            learning_objects=LearningObjectRepository(supabase_service),
        ),
    )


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

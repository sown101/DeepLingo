from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.platform.supabase import supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.knowledge import LearningObjectEnrichmentRequest, LearningObjectEnrichmentResult
from app.domain.services.learning_object_enrichment import (
    LearningObjectEnrichmentError,
    LearningObjectEnrichmentService,
)
from app.repositories.v3.concept_dictionary_links import ConceptDictionaryLinkRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.dictionary_entries import DictionaryEntryRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.learning_object_enrichment import OpenAICompatibleLearningObjectEnrichmentProvider

router = APIRouter()


def get_learning_object_enrichment_service() -> LearningObjectEnrichmentService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return LearningObjectEnrichmentService(
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        translations=SegmentTranslationRepository(supabase_service),
        concept_dictionary_links=ConceptDictionaryLinkRepository(supabase_service),
        dictionary_entries=DictionaryEntryRepository(supabase_service),
        provider=OpenAICompatibleLearningObjectEnrichmentProvider(),
    )


@router.post("/learning-objects/{learning_object_id}/enrich", response_model=LearningObjectEnrichmentResult)
async def enrich_learning_object(
    learning_object_id: UUID,
    request: LearningObjectEnrichmentRequest,
    current_user: CurrentUser = Depends(require_content_ingestor),
    service: LearningObjectEnrichmentService = Depends(get_learning_object_enrichment_service),
) -> LearningObjectEnrichmentResult:
    _ = current_user
    try:
        result = service.enrich(
            learning_object_id,
            target_language_code=request.target_language_code,
            force=request.force,
        )
    except LearningObjectEnrichmentError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="LearningObject not found")
    return result


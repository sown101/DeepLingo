"""Compose existing extraction, resolution, and enrichment for the worker."""

from app.platform.config import settings
from app.domain.services.knowledge_resolution import (
    CandidateResolutionService,
    V3CandidateResolutionService,
)
from app.domain.services.learning_content_preparation import LearningContentPreparationService
from app.domain.services.learning_object_enrichment import LearningObjectEnrichmentService
from app.repositories.v3.concept_dictionary_links import ConceptDictionaryLinkRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.dictionary_entries import DictionaryEntryRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.repositories.v3.videos import VideoRepository
from app.services.ai.candidate_extraction import CandidateExtractionService, V3CandidateExtractionService
from app.services.ai.learning_object_enrichment import OpenAICompatibleLearningObjectEnrichmentProvider
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider


def build_learning_content_preparation_service(supabase_client, *, claim=None) -> LearningContentPreparationService:
    from app.repositories.v3.content_claims import (
        ClaimedConcepts, ClaimedLearningObjects, ClaimedDictionaryEntries, ClaimedConceptLinks,
    )
    videos = VideoRepository(supabase_client)
    transcripts = VideoTranscriptRepository(supabase_client)
    segments = TranscriptSegmentRepository(supabase_client)
    learning_objects = ClaimedLearningObjects(supabase_client, claim) if claim else LearningObjectRepository(supabase_client)
    concepts = ClaimedConcepts(supabase_client, claim) if claim else ConceptRepository(supabase_client)
    entries = ClaimedDictionaryEntries(supabase_client) if claim else DictionaryEntryRepository(supabase_client)
    links = ClaimedConceptLinks(supabase_client, claim) if claim else ConceptDictionaryLinkRepository(supabase_client)
    extraction = V3CandidateExtractionService(
        segments=segments,
        transcripts=transcripts,
        extraction=CandidateExtractionService(
            provider=OpenAICompatibleLLMProvider(),
            max_candidates_per_segment=settings.AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT,
            max_retries=0 if claim else None,
            propagate_failures=claim is not None,
        ),
    )
    resolution = V3CandidateResolutionService(
        segments=segments,
        transcripts=transcripts,
        extraction=extraction,
        resolution=CandidateResolutionService(
            concepts=concepts,
            dictionary_entries=entries,
            concept_dictionary_links=links,
            learning_objects=learning_objects,
        ),
    )
    enrichment = LearningObjectEnrichmentService(
        learning_objects=learning_objects,
        concepts=concepts,
        segments=segments,
        transcripts=transcripts,
        translations=SegmentTranslationRepository(supabase_client),
        concept_dictionary_links=links,
        dictionary_entries=entries,
        provider=OpenAICompatibleLearningObjectEnrichmentProvider(),
    )
    return LearningContentPreparationService(
        videos=videos, transcripts=transcripts, segments=segments,
        learning_objects=learning_objects, resolution=resolution,
        enrichment=enrichment,
        support_language_code=settings.AI_PREPARATION_SUPPORT_LANGUAGE,
        max_segments=settings.AI_PREPARATION_MAX_SEGMENTS,
        propagate_failures=claim is not None,
    )

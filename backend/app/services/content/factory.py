from app.domain.services.content_ingestion import ContentIngestionService
from app.repositories.v3.channels import ChannelRepository
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.romanization_systems import RomanizationSystemRepository
from app.repositories.v3.segment_romanizations import SegmentRomanizationRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.repositories.v3.videos import VideoRepository
from app.repositories.v3.video_work_intents import VideoWorkIntentRepository
from app.services.content.normalizer import TranscriptNormalizer
from app.services.content.providers import LocalRomanizationProvider, YouTubeContentProvider


def build_content_ingestion_service(supabase_client, *, claim=None) -> ContentIngestionService:
    from app.repositories.v3.content_claims import ClaimedTranscripts, ClaimedSegments, ClaimedRomanizations
    provider = YouTubeContentProvider()
    return ContentIngestionService(
        video_provider=provider,
        transcript_provider=provider,
        romanization_provider=LocalRomanizationProvider(),
        normalizer=TranscriptNormalizer(),
        languages=LanguageRepository(supabase_client),
        channels=ChannelRepository(supabase_client),
        videos=VideoRepository(supabase_client),
        transcripts=ClaimedTranscripts(supabase_client, claim) if claim else VideoTranscriptRepository(supabase_client),
        segments=ClaimedSegments(supabase_client, claim) if claim else TranscriptSegmentRepository(supabase_client),
        translations=SegmentTranslationRepository(supabase_client),
        romanization_systems=RomanizationSystemRepository(supabase_client),
        romanizations=ClaimedRomanizations(supabase_client, claim) if claim else SegmentRomanizationRepository(supabase_client),
        work_intents=VideoWorkIntentRepository(supabase_client),
    )

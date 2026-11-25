import logging
from uuid import UUID
from app.modules.content.domain.work_claims import ContentClaim, StaleContentClaim


from app.modules.content.domain.ingestion import (
    ContentIngestionResult,
    SourceTranscriptTrack,
    SourceVideoMetadata,
)
from app.modules.content.domain.library import ContentProcessingFailureCode
from app.modules.content.domain.catalog import TranscriptSegment, Video, VideoTranscript
from app.modules.content.domain.normalizer import TranscriptNormalizer, TranscriptNormalizationError

from app.modules.content.application.ports import (
    RomanizationProvider,
    SourceProviderError,
    SourceVideoUnavailable,
    TranscriptSourceProvider,
    UnsupportedSourceContent,
    VideoSourceProvider,
)
from app.modules.content.application.store_ports import (
    ChannelStore,
    LanguageStore,
    RomanizationSystemStore,
    SegmentRomanizationStore,
    TranscriptSegmentStore,
    VideoStore,
    VideoTranscriptStore,
    VideoWorkIntentStore,
)

logger = logging.getLogger(__name__)


FAILURE_MESSAGES = {
    ContentProcessingFailureCode.INVALID_VIDEO_URL: "Enter a valid YouTube video URL.",
    ContentProcessingFailureCode.VIDEO_UNAVAILABLE: "This YouTube video is unavailable.",
    ContentProcessingFailureCode.TRANSCRIPT_UNAVAILABLE: "A usable transcript is not available for this video.",
    ContentProcessingFailureCode.UNSUPPORTED_CONTENT: "This video is not supported for learning yet.",
    ContentProcessingFailureCode.PROCESSING_FAILED: "Video processing failed. Try again later.",
}


class ContentIngestionError(Exception):
    def __init__(
        self,
        code: ContentProcessingFailureCode,
        *,
        retryable: bool,
        status_code: int,
    ):
        self.code = code
        self.retryable = retryable
        self.status_code = status_code
        self.public_message = FAILURE_MESSAGES[code]
        super().__init__(self.public_message)


class ContentIngestionService:
    def __init__(
        self,
        *,
        video_provider: VideoSourceProvider,
        transcript_provider: TranscriptSourceProvider,
        romanization_provider: RomanizationProvider,
        normalizer: TranscriptNormalizer,
        languages: LanguageStore,
        channels: ChannelStore,
        videos: VideoStore,
        transcripts: VideoTranscriptStore,
        segments: TranscriptSegmentStore,
        romanization_systems: RomanizationSystemStore,
        romanizations: SegmentRomanizationStore,
        work_intents: VideoWorkIntentStore | None = None,
    ):
        self.video_provider = video_provider
        self.transcript_provider = transcript_provider
        self.romanization_provider = romanization_provider
        self.normalizer = normalizer
        self.languages = languages
        self.channels = channels
        self.videos = videos
        self.transcripts = transcripts
        self.segments = segments
        self.romanization_systems = romanization_systems
        self.romanizations = romanizations
        self.work_intents = work_intents

    def extract_external_video_id(self, url: str) -> str:
        try:
            return self.video_provider.extract_external_video_id(url)
        except (TypeError, ValueError) as exc:
            raise ContentIngestionError(
                ContentProcessingFailureCode.INVALID_VIDEO_URL,
                retryable=False,
                status_code=400,
            ) from exc

    def prepare_video(self, url: str) -> tuple[Video, bool]:
        external_video_id = self.extract_external_video_id(url)
        existing = self.videos.get_by_source_external("youtube", external_video_id)
        if existing is not None:
            return existing, False
        try:
            metadata = self.video_provider.get_video_metadata(url)
            self._require_supported_language(metadata.original_language_code)
        except ContentIngestionError:
            raise
        except SourceProviderError as exc:
            raise _provider_error(exc, transcript_stage=False) from exc
        except Exception as exc:
            logger.error("v3 video preparation failed external_video_id=%s", external_video_id, exc_info=True)
            raise ContentIngestionError(
                ContentProcessingFailureCode.PROCESSING_FAILED,
                retryable=True,
                status_code=503,
            ) from exc
        existing = self.videos.get_by_source_external(metadata.source, metadata.external_video_id)
        if existing is not None:
            return existing, False
        return self._persist_video(metadata)

    def process_video(self, claim: ContentClaim) -> ContentIngestionResult:
        if claim.stage != "transcript" or self.work_intents is None:
            raise ValueError("Transcript processing requires a transcript claim")
        video = self.videos.get_by_id(claim.video_id)
        if video is None:
            raise ContentIngestionError(
                ContentProcessingFailureCode.VIDEO_UNAVAILABLE, retryable=False, status_code=404,
            )
        try:
            self._require_supported_language(video.original_language_code)
            source_track = self.transcript_provider.get_original_transcript(
                video.external_video_id, video.original_language_code,
            )
            transcript, persisted_segments = self._persist_transcript(video, source_track)
            romanization_count = self._persist_romanizations(persisted_segments, video.original_language_code)
            video, _ = self.work_intents.complete_transcript(claim)
            logger.info(
                "v3 content ingestion complete source=%s external_video_id=%s segments=%s romanizations=%s",
                video.source, video.external_video_id, len(persisted_segments), romanization_count,
            )
            return ContentIngestionResult(video=video, transcript=transcript, segments=persisted_segments,
                                          romanization_count=romanization_count)
        except (StaleContentClaim, ContentIngestionError):
            raise
        except SourceProviderError as exc:
            raise _provider_error(exc, transcript_stage=True) from exc
        except (TranscriptNormalizationError, ValueError) as exc:
            raise ContentIngestionError(
                ContentProcessingFailureCode.TRANSCRIPT_UNAVAILABLE, retryable=False, status_code=422,
            ) from exc
        except Exception as exc:
            logger.error("v3 content ingestion failed source=%s external_video_id=%s error=%s",
                         video.source, video.external_video_id, type(exc).__name__)
            raise ContentIngestionError(
                ContentProcessingFailureCode.PROCESSING_FAILED, retryable=True, status_code=503,
            ) from exc

    def _persist_video(self, metadata: SourceVideoMetadata) -> tuple[Video, bool]:
        channel_id = None
        if metadata.external_channel_id and metadata.channel_name:
            channel = self.channels.upsert_by_source_external(
                {
                    "source": metadata.source,
                    "external_channel_id": metadata.external_channel_id,
                    "channel_name": metadata.channel_name,
                    "channel_url": metadata.channel_url,
                    "metadata": {"provider": metadata.source},
                }
            )
            channel_id = str(channel.id)

        return self.videos.create_pending_by_source_external(
            {
                "source": metadata.source,
                "external_video_id": metadata.external_video_id,
                "channel_id": channel_id,
                "original_language_code": metadata.original_language_code,
                "title": metadata.title,
                "description": metadata.description,
                "thumbnail_url": metadata.thumbnail_url,
                "duration_ms": metadata.duration_ms,
                "published_at": metadata.published_at,
                "metadata": metadata.metadata | {"watch_url": metadata.watch_url},
            }
        )

    def _persist_transcript(
        self,
        video: Video,
        source_track: SourceTranscriptTrack,
    ) -> tuple[VideoTranscript, list[TranscriptSegment]]:
        normalized = self.normalizer.normalize(source_track.segments)
        if not normalized:
            raise ValueError("Transcript did not contain any valid text segments")
        transcript = self.transcripts.upsert_track(
            {
                "video_id": str(video.id),
                "language_code": source_track.language_code,
                "source": source_track.source,
                "is_original": source_track.is_original,
                "provider_metadata": source_track.provider_metadata | {"ingestion_status": "completed"},
            }
        )
        rows = [
            {
                "transcript_id": str(transcript.id),
                "sequence_number": segment.sequence_number,
                "start_ms": segment.start_ms,
                "end_ms": segment.end_ms,
                "text": segment.text,
            }
            for segment in normalized
        ]
        return transcript, self.segments.upsert_many(rows)

    def _persist_romanizations(
        self,
        persisted_segments: list[TranscriptSegment],
        language_code: str,
    ) -> int:
        rows = []
        systems = {}
        for segment in persisted_segments:
            for system_code, text in self.romanization_provider.romanize(segment.text, language_code).items():
                if system_code not in systems:
                    systems[system_code] = self.romanization_systems.get_by_language_and_code(language_code, system_code)
                system = systems[system_code]
                if system and text.strip():
                    rows.append(
                        {
                            "transcript_segment_id": str(segment.id),
                            "romanization_system_id": str(system.id),
                            "text": text.strip(),
                            "source": "hybrid",
                        }
                    )
        return len(self.romanizations.upsert_many(rows))

    def _require_supported_language(self, code: str) -> None:
        if not self.languages.get_active(code):
            raise ContentIngestionError(
                ContentProcessingFailureCode.UNSUPPORTED_CONTENT,
                retryable=False,
                status_code=422,
            )


def _provider_error(exc: SourceProviderError, *, transcript_stage: bool) -> ContentIngestionError:
    # Typed source outcomes first; marker matching remains only for the caption adapter's text.
    if isinstance(exc, UnsupportedSourceContent):
        return ContentIngestionError(ContentProcessingFailureCode.UNSUPPORTED_CONTENT, retryable=False, status_code=422)
    if isinstance(exc, SourceVideoUnavailable):
        return ContentIngestionError(ContentProcessingFailureCode.VIDEO_UNAVAILABLE, retryable=False, status_code=422)
    detail = str(exc.detail or "").casefold()
    if any(marker in detail for marker in ("không khả dụng", "không tồn tại", "riêng tư", "unavailable", "private")):
        code = ContentProcessingFailureCode.VIDEO_UNAVAILABLE
        retryable = False
    elif transcript_stage and any(
        marker in detail
        for marker in ("phụ đề", "transcript", "caption", "disabled", "no transcript")
    ):
        code = ContentProcessingFailureCode.TRANSCRIPT_UNAVAILABLE
        retryable = False
    else:
        code = ContentProcessingFailureCode.PROCESSING_FAILED
        retryable = True
    return ContentIngestionError(
        code,
        retryable=retryable,
        status_code=(503 if retryable else 422),
    )

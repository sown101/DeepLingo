from app.domain.models.audio import AudioContext, AudioContextAvailability, AudioContextKind
from app.domain.models.knowledge import LearningObject
from app.domain.models.v3 import TranscriptSegment, Video, VideoTranscript


AUDIO_CONTEXT_SUPPORTED_PROVIDERS = {"youtube"}


def resolve_source_audio_context(
    *,
    learning_object: LearningObject,
    segment: TranscriptSegment,
    transcript: VideoTranscript,
    video: Video | None,
) -> AudioContext | None:
    if video is None or video.id is None:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider="unknown",
            reason="missing_video",
        )
    if video.id != learning_object.video_id or transcript.video_id != video.id:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="video_source_mismatch",
        )
    if segment.id is None or segment.id != learning_object.transcript_segment_id:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="transcript_segment_mismatch",
        )
    if segment.start_ms < 0 or segment.end_ms <= segment.start_ms:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="invalid_segment_timing",
        )
    if learning_object.start_ms < segment.start_ms or learning_object.end_ms > segment.end_ms:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="learning_object_timing_outside_segment",
        )
    if video.source not in AUDIO_CONTEXT_SUPPORTED_PROVIDERS:
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="unsupported_provider",
            video=video,
        )
    if not _clean_text(video.external_video_id):
        return _unavailable(
            learning_object=learning_object,
            segment=segment,
            provider=video.source,
            reason="missing_external_video_id",
            video=video,
        )
    return AudioContext(
        kind=AudioContextKind.SOURCE_MEDIA_WINDOW,
        provider=video.source,
        video_id=video.id,
        external_video_id=video.external_video_id.strip(),
        transcript_segment_id=segment.id,
        start_ms=segment.start_ms,
        end_ms=segment.end_ms,
        availability=AudioContextAvailability.AVAILABLE,
        watch_url=_watch_url(video),
    )


def _unavailable(
    *,
    learning_object: LearningObject,
    segment: TranscriptSegment,
    provider: str,
    reason: str,
    video: Video | None = None,
) -> AudioContext | None:
    video_id = video.id if video and video.id else learning_object.video_id
    segment_id = segment.id or learning_object.transcript_segment_id
    start_ms = max(segment.start_ms, 0)
    end_ms = segment.end_ms if segment.end_ms > start_ms else start_ms + 1
    return AudioContext(
        kind=AudioContextKind.SOURCE_MEDIA_WINDOW,
        provider=provider,
        video_id=video_id,
        external_video_id=video.external_video_id if video else None,
        transcript_segment_id=segment_id,
        start_ms=start_ms,
        end_ms=end_ms,
        availability=AudioContextAvailability.UNAVAILABLE,
        watch_url=_watch_url(video) if video else None,
        reason=reason,
    )


def _watch_url(video: Video) -> str | None:
    value = video.metadata.get("watch_url") if isinstance(video.metadata, dict) else None
    return value if isinstance(value, str) and value.strip() else None


def _clean_text(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None

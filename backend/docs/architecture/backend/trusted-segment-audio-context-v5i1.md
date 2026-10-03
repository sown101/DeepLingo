# Trusted Segment Audio Context v5I-1

Round 5I-1 introduces a typed, server-owned audio contract for real-content DICTATION playback.

## Responsibility

The backend can now resolve a trusted `AudioContext` for one selected real-world occurrence:

```text
SessionActivity
-> LearningObject
-> TranscriptSegment
-> VideoTranscript
-> Video
-> AudioContext(source_media_window)
```

`AudioContext` proves that the playable media window and the authoritative transcript answer come from the same trusted content occurrence. It is not concept-level generic audio.

## Domain Model

`AudioContext` lives in `app/domain/models/audio.py`.

Fields:

- `kind`: currently `source_media_window`
- `provider`: current source provider, for example `youtube`
- `video_id`: internal trusted video id
- `external_video_id`: provider media id
- `transcript_segment_id`: trusted transcript segment
- `start_ms` / `end_ms`: playback window
- `availability`: `available` or `unavailable`
- `provenance_version`: `audio-context-v1`
- `watch_url`: optional server-derived playback metadata
- `reason`: internal unavailable reason

`AudioExecutionPayload` is the client-safe projection. It omits internal ids and provenance.

## Timing Authority

`TranscriptSegment.start_ms/end_ms` is canonical for source audio playback.

`LearningObject.start_ms/end_ms` must be inside the transcript segment window. This allows a learning object to identify a sub-occurrence while playback remains grounded to the authoritative transcript segment.

If timing is invalid or ambiguous, audio is unavailable and DICTATION fails closed.

## Provider Resolution

5I-1 supports source-window playback only for providers that can be represented by trusted provider identity plus external media id. The current supported provider is `youtube`.

`watch_url` is optional and derived server-side from video metadata. It is not authority. The authority is:

```text
provider + external_video_id + trusted transcript segment timing
```

Unsupported providers and missing external ids produce unavailable audio. The backend does not parse client URLs, fabricate playback URLs, generate TTS, download media, or extract clips.

## ReviewContext Integration

`ReviewContext` now includes `audio_context: AudioContext | None`.

`ReviewContextResolver` resolves audio from trusted repositories only. For `audio_to_text`:

- available audio context: context resolution may succeed
- unavailable audio context: fail closed with `MISSING_REQUIRED_AUDIO`

This is context support only.

## DICTATION Generation

Deterministic DICTATION generation consumes trusted `AudioContext`.

Visible prompt payload contains source playback metadata. Hidden `expected_response_payload.text` remains the trusted transcript segment text. The client never supplies audio authority or expected text.

## Validation And Execution

`ActivityValidationService` validates DICTATION audio grounding:

- audio context exists and is available
- transcript segment matches trusted context
- video/source matches trusted LearningObject source
- timing is valid and matches the trusted audio context

`ExecutionDeliveryService` re-checks persisted DICTATION audio before returning the safe playback projection:

```json
{
  "kind": "source_media_window",
  "provider": "youtube",
  "external_video_id": "yt-123",
  "start_ms": 1000,
  "end_ms": 3000,
  "watch_url": "https://www.youtube.com/watch?v=yt-123"
}
```

The execution DTO does not expose the expected transcript, transcript segment id, internal video id, review state provenance, validator diagnostics, or model diagnostics.

## Non-Responsibilities

5I-1 does not implement:

- `audio_to_text` review materialization enablement
- Supabase Storage
- audio asset tables
- signed URLs
- FFmpeg
- media downloads
- background audio workers
- TTS fallback
- speech recognition
- pronunciation scoring
- mobile implementation
- review balancing or FSRS changes

## Review Enablement Boundary

`AudioContext` availability is not the same as review mode enablement.

`ReviewActivityMapper` still marks `audio_to_text -> DICTATION` unsupported in 5I-1, and `ReviewActivityMaterializationService` still allows only the existing executable review mappings. 5I-2 should decide and enable audio-to-text review materialization.

## Future Compatibility

The `kind` field allows a future `audio_asset` variant without changing DICTATION semantics. That future round may add storage, clip extraction, signed playback URLs, and asset lifecycle policy. None of that is simulated in 5I-1.

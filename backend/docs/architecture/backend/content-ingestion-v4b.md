# DeepLingo Content Ingestion v4B

Round 4B migrates the new content/transcript ingestion foundation to PostgreSQL v3. It does not bulk-migrate historical legacy data and does not remove legacy endpoints or tables.

## Existing Ingestion Architecture Found

- Legacy video import starts in `app/features/videos/router.py` at `POST /api/v1/videos/import`.
- `app/features/videos/service.py` extracts a YouTube video id, fetches oEmbed metadata through `YouTubeService`, detects language, writes `public.videos`, and queues `process_video_async`.
- `app/workers/video_processor.py` fetches merged transcript sentences, optionally obtains a YouTube caption track translation, optionally falls back to AI batch translation, writes one legacy `public.subtitles` row per sentence, and updates `public.videos`.
- `analyze_subtitle_ondemand` and `prewarm_video_analysis` are AI enrichment tasks that still read/write `public.subtitles`.
- Legacy subtitles use one overloaded row with JSONB fields for `translations`, `romanizations`, `vocabulary`, and `grammar_notes`.
- Existing retry behavior is Celery retry-based around `process_video_async`; retry safety relied mostly on existing app logic rather than v3 uniqueness constraints.
- Existing tests before Round 4A/4B were absent.

Legacy writes found:

- `app/features/videos/repository.py` writes/updates `videos`.
- `app/features/subtitles/repository.py` writes/updates `subtitles`.
- `app/workers/video_processor.py` writes/updates `videos` and `subtitles`.

Those legacy paths are intentionally preserved for compatibility.

## New Target Architecture

New v3 content ingestion follows:

Provider -> Parser/Normalizer -> Domain Service -> v3 Repository -> PostgreSQL v3

The new content service writes:

- `v3.channels`
- `v3.videos`
- `v3.video_transcripts`
- `v3.transcript_segments`
- `v3.segment_translations`
- `v3.segment_romanizations`

It does not write concepts, learning objects, vocabulary extraction, grammar extraction, difficulty scores, assessments, FSRS state, gamification, or Neo4j domain data.

## Provider Boundary

`app/services/content/providers.py` introduces a lightweight provider boundary:

- `VideoSourceProvider`
- `TranscriptSourceProvider`
- `RomanizationProvider`
- `YouTubeContentProvider`
- `LocalRomanizationProvider`

The provider owns YouTube-specific details. Repositories do not know about YouTube.

## Video Ingestion

`ContentIngestionService.ingest_video()` fetches YouTube metadata and upserts the content catalog row into `v3.videos`.

For YouTube:

- `source = youtube`
- `external_video_id` comes from the URL
- title, thumbnail, watch URL metadata, original language, and channel relationship are preserved where the current provider supplies them
- video status moves deterministically through `pending` to `transcript_ready`, or to `failed` with an error

Idempotency uses the existing v3 unique constraint on `(source, external_video_id)`.

## Channel Relationship

When metadata includes channel information, `v3.channels` is upserted by `(source, external_channel_id)`, then associated to `v3.videos.channel_id`.

## Transcript Ingestion

Original transcript tracks are upserted into `v3.video_transcripts` by `(video_id, language_code, source)`.

Track metadata may include provider metadata and an ingestion status marker. v3 has no dedicated transcript status column, so no schema change was made.

## Segment Normalization

`TranscriptNormalizer` performs deterministic normalization:

- whitespace and newline cleanup
- empty segment removal
- invalid timestamp rejection
- seconds-to-milliseconds conversion
- deterministic ordering
- exact duplicate removal by `(start_ms, end_ms, text)`
- sequence numbers normalized to stable `1..n`

It does not rewrite, paraphrase, correct, or AI-modify transcript text. Overlapping timestamps are preserved unless structurally invalid.

## Segment Persistence

Segments are persisted as individual rows in `v3.transcript_segments` using milliseconds:

- `transcript_id`
- `sequence_number`
- `start_ms`
- `end_ms`
- `text`

Idempotency uses the existing v3 unique constraint on `(transcript_id, sequence_number)`.

## Translation Handling

Round 4B does not add AI translation. If YouTube exposes an existing translated caption track, the service maps translated text by sequence number and upserts it into `v3.segment_translations`.

Translations are not stored in `transcript_segments.text` and are not stored as a JSONB blob.

Idempotency uses the existing primary key `(transcript_segment_id, language_code)`.

## Romanization Handling

Local romanization remains non-AI and is persisted only when the system is known:

- Chinese -> `pinyin`
- Japanese -> `romaji`

The code resolves `v3.romanization_systems` by `(language_code, code)` and writes `v3.segment_romanizations`.

Idempotency uses the existing primary key `(transcript_segment_id, romanization_system_id)`.

## API Endpoints

New v3 content endpoints:

- `POST /api/v1/v3/videos/ingest`
- `GET /api/v1/v3/videos/{video_id}`
- `GET /api/v1/v3/videos/{video_id}/transcripts`
- `GET /api/v1/v3/transcripts/{transcript_id}/segments`

The ingestion endpoint requires an authenticated user with trusted `app_metadata` authorization:

- `content_ingestion = true`, or
- `role = admin/content_ingestor`, or
- `roles` includes `admin/content_ingestor`

The optional request `user_id` exists only to prove compatibility handling. It is never used as identity or authorization input.

## Background Integration

`app/workers/video_processor.py` now exposes `process_video_v3_async(url, target_language=None)`.

This is an additive Celery task for the v3 content path. It uses the same content service factory as the API endpoint and only persists clean content/transcript data. It does not run the legacy AI analysis tasks.

## Security

- Ingestion is not open to ordinary authenticated users.
- User identity still comes from Round 4A `CurrentUser`, backed by Supabase JWT verification.
- Service-role credentials are isolated to the server-side Supabase client and are not returned to clients.
- The new content service/router does not issue direct legacy `public.videos`, `public.subtitles`, or `public.language_config` queries.
- No tokens, API keys, service-role keys, or Authorization headers are logged.
- No RLS policy was changed.

## Legacy Compatibility

Legacy endpoints remain unchanged:

- `/api/v1/videos/*`
- `/api/v1/subtitles/*`
- legacy Celery AI enrichment tasks

The new v3 pipeline is additive and transitional. Historical legacy data migration is intentionally left for a separate round.

## Testing

Tests added in `backend/test/test_v3_content_ingestion.py` cover:

- video metadata ingestion
- duplicate video ingestion does not duplicate video rows
- channel association is preserved
- transcript track persistence
- individual segment persistence
- millisecond timestamp conversion
- deterministic ordering
- empty segment removal and invalid timestamp rejection
- multiple transcript tracks can coexist
- translation persistence to `segment_translations`
- duplicate translations do not duplicate rows
- romanization persistence linked to `romanization_systems`
- duplicate romanizations do not duplicate rows
- ingestion authorization rejects ordinary users
- client-supplied `user_id` does not affect authenticated identity

These tests use in-memory fakes and dependency overrides. They do not create production Supabase users or rows.

## Validation Results

- `venv\Scripts\python.exe -m pytest -q`: 22 passed.
- `venv\Scripts\python.exe -m compileall app -q`: passed.
- Supabase Python upsert docs were checked for `upsert(..., on_conflict=...)`.
- No live Supabase integration test was run because this round avoids creating production test content and no isolated test database credentials were provided.

## Database Changes

None.

No migrations were created or applied. No destructive operations were performed.

## Known Limitations

- The legacy Celery worker still writes to `public.videos` and `public.subtitles`; a future adapter should route it through the v3 content service.
- `process_video_v3_async` is available for new v3 background ingestion, but existing legacy import endpoints still queue `process_video_async`.
- The new v3 ingestion endpoint requires `SUPABASE_SERVICE_ROLE_KEY` for server-side writes.
- Translated caption tracks are mapped to source segments by sequence number; provider tracks with materially different segmentation may produce partial translation coverage.
- No AI fallback translation is used in Round 4B.
- No historical legacy data migration was performed.

## Next Round

Round 4C should introduce DictionaryEntry, Concept, LearningObject, AI extraction, context verification, normalization, difficulty, learning value, and learner relevance on top of the clean v3 content data produced here.

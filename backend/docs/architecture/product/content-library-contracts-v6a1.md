# Content and Library contracts — V6A1

Status: implemented locally

Scope: backend contract and persistence foundation only

Flutter presentation: deferred to 6A-2

## 1. Authority and ownership

`v3.videos` remains the global/shared content identity. The existing unique key
`(source, external_video_id)` deduplicates supported URL shapes after YouTube ID
normalization.

`v3.learner_videos` is the learner-specific Library association:

```text
UNIQUE(user_id, video_id)
```

The same learner importing the same Video reuses one Library item. Different
learners importing the same Video share the global Video and receive separate
Library items.

The learner identity is always `CurrentUser.id` from the verified Supabase JWT.
No learner endpoint accepts `user_id`, `video_id`, processing state, language,
Concept, or LearningObject authority.

## 2. Library semantics

Product V1 Library means:

> Global deduplicated Videos explicitly associated with the authenticated
> learner because the learner imported or saved them.

It is not the global Video catalog. Collections, folders, tags, ratings,
recommendation scores, watch progress, mastery, and gamification are absent.

## 3. Learner API

All routes require a normal authenticated Supabase JWT.

### Import

```text
POST /api/v1/v3/learner/me/library/videos
202 Accepted
```

Strict request:

```json
{
  "url": "https://www.youtube.com/watch?v=..."
}
```

Unknown fields are rejected. The response contains:

```text
command_status = accepted | reused | retry_accepted
item           = LibraryVideoDetail
```

The API normalizes the external YouTube identity, reuses or prepares a global
Video, upserts the current learner's association, dispatches processing only
when required, and returns without waiting for transcript ingestion.

Metadata preparation remains a bounded preflight before queue dispatch. The
long transcript/normalization/romanization work runs in Celery.

### List

```text
GET /api/v1/v3/learner/me/library/videos
```

Returns at most 50 current-learner items, most recently added first. Repository
queries include the authenticated `user_id`; cross-user rows are not returned.

### Detail and polling

```text
GET /api/v1/v3/learner/me/library/videos/{library_item_id}
```

The path identity is the learner association, not a caller-supplied global
Video. An association not owned by the current learner returns 404 to avoid
leaking its existence. Flutter polls this detail resource; no separate status
endpoint is needed in V1.

### Retry

```text
POST /api/v1/v3/learner/me/library/videos/{library_item_id}/retry
202 Accepted
```

Retry is allowed only for a failed, retryable global processing result and
reuses both Video and Library item. A concurrent retry uses a conditional
`failed → pending` update, so only one request wins queue dispatch.

## 4. Learner-safe DTOs

`LibraryVideoSummary` contains only:

```text
library_item_id
video_id
title
thumbnail_url
duration_ms
source
processing_status
language_code
added_at
safe failure (failed only)
```

`LibraryVideoDetail` adds:

```text
description
transcript_available
```

The DTOs exclude `user_id`, provider metadata, Video metadata, raw provider
responses, raw exceptions, service-role information, processing timestamps,
internal status names, and ingestion diagnostics.

No Transcript, Segment, Translation, Romanization, LearningObject, or Concept
payload is exposed in 6A-1.

## 5. Processing state

Processing state belongs to the global Video. Processing a Video once benefits
all associated learners.

Internal state:

```text
pending
→ processing
→ transcript_ready
→ future learning_objects_ready

pending / processing
→ failed
```

Learner mapping:

```text
pending                → pending
processing             → processing
transcript_ready       → ready
learning_objects_ready → ready
failed                 → failed
```

For 6A-1, `ready` means metadata plus a persisted original transcript are
available. It does not mean LearningObjects, Concept interaction, or practice
are ready. `transcript_available` is the explicit safe readiness indicator.

## 6. Failure contract

Persisted Product V1 failure fields are:

```text
processing_error_code
processing_retryable
```

Allowed codes:

```text
invalid_video_url
video_unavailable
transcript_unavailable
unsupported_content
processing_failed
```

Raw exceptions and provider internals are logged server-side but are not
persisted by the V3 ingestion service. The deprecated `processing_error` field
is cleared by the migration and remains absent from learner DTOs.

Non-retryable examples are an unavailable Video, missing transcript, and
unsupported content. Unexpected provider/infrastructure processing failure is
retryable.

## 7. Background orchestration and races

The existing Celery installation is retained, but learner processing uses the
new V3-only `process_prepared_video_v3` task instead of the legacy public-schema
worker pipeline.

```text
API prepares/reuses Video and association
→ enqueue global Video ID
→ worker conditionally claims pending → processing
→ V3 ContentIngestionService.process_video
→ transcript_ready or safe failed state
```

The conditional claim means duplicate tasks caused by two learners, double
taps, or broker redelivery do not duplicate expensive processing. One task
claims; others return `not_claimed`.

The database identity constraints provide durable request idempotency without
a client idempotency key. There remains a small non-transactional handoff
between database commit and broker acceptance; dispatch failure is converted to
a retryable safe failure. A transactional outbox is future reliability debt.

## 8. Language decision

The existing ingestion `target_language` is optional and represents an
additional caption/translation track. V1 global content readiness requires
only the authoritative original transcript, so the learner endpoint does not
send a learner-selected target language.

This is deliberate: using the first importer's learning/support language would
make shared Video processing learner-dependent. Future translation acquisition
must be keyed by requested language and derived from the authenticated language
profile, never from client authority.

## 9. Existing ingestion reuse

The implementation reuses `ContentIngestionService` and its existing providers,
normalizer, and V3 repositories. The service now separates:

```text
prepare_video(url)
process_video(video_id)
```

The internal/admin `POST /api/v1/v3/videos/ingest` remains available and still
runs the same service synchronously for privileged operators. Its compatibility
`user_id` request field remains ignored and is not propagated to learner APIs;
it can be deprecated in a later breaking-contract round.

## 10. Supabase security

The migration explicitly provides:

- foreign keys to `v3.profiles` and `v3.videos`;
- unique `(user_id, video_id)` membership;
- recent-list and Video foreign-key indexes;
- RLS enabled on `v3.learner_videos`;
- authenticated own-row SELECT policy using `auth.uid()`;
- explicit authenticated SELECT grant;
- explicit revocation of authenticated mutations;
- service-role full access for FastAPI and workers.

Grants and RLS are both explicit because they are separate Data API security
layers, and new Supabase tables are moving to opt-in Data API exposure.

## 11. 5L-4 and feature boundaries

This contract has no Concept or LearningObject dependency and does not wait for
the hosted 5L-4 migration. It does not implement the Video Player, interactive
Transcript, Concept interaction, Learning Session, Home data, speech, or any
other modality.

## 12. 6A-2 Flutter expectations

6A-2 can now add the small V2 data/domain foundation and import UI using the
existing `ApiClient`, `SessionManager`, JWT, BLoC conventions, and design
system:

```text
LibraryVideoSummary
LibraryVideoDetail
VideoProcessingStatus
LibraryRepository
ApiLibraryRepository
LibraryBloc
```

Expected UI behavior:

1. Submit only `{url}`.
2. Render the returned item immediately.
3. Poll detail while status is `pending` or `processing`.
4. Stop polling on `ready` or `failed`.
5. Offer Retry only when `failure.retryable` is true.
6. Navigate to safe Video Detail when ready; do not build the Player yet.

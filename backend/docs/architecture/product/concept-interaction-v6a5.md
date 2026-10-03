# 6A-5 — Concept interaction

## Trusted interaction chain

The learner may tap only a persisted transcript annotation. The Flutter
renderer sends its `learning_object_id` together with the already-known
Library item ID; it never submits selected text as identity. The backend
resolves Library association → LearningObject → exact code-point span and
TranscriptSegment → Concept/sense → persisted contextual enrichment. A
DictionaryEntry remains a lexical reference, not the sheet's identity or
fallback meaning source. A video with no LearningObjects has ordinary,
non-interactive transcript text.

`GET /api/v1/v3/learner/me/library/videos/{library_item_id}/learning-objects/{learning_object_id}/concept`
requires `CurrentUser`. Because the repositories use a service-role client,
the service first queries `learner_videos` for that user and Library item,
then checks that the requested LearningObject and its segment/transcript
belong to the associated video. Missing, wrong-video, and cross-user IDs all
return the same 404. The server rechecks the exact persisted span/evidence
slice before projection. This is an application authorization boundary in
addition to existing database RLS, not a public Concept lookup.

The response contains Library item ID, LearningObject ID, source expression,
selected occurrence text and segment context, code-point offsets, learning
and support language codes, contextual meaning, and optional explanation.
It deliberately omits Concept ID and `sense_key`, generic dictionary
definitions, raw AI diagnostics, confidence, provider/model/prompt metadata,
rubrics, mastery, ReviewState, and assessment references. The Pydantic DTO
forbids extra fields; Flutter validates its typed response, including exact
Unicode-code-point source slicing and the requested IDs.

## Context and language provenance

Support language comes from the learner's persisted language preference for
the transcript learning language; no sheet query parameter can override it.
The selected expression remains in the source learning language. Read-only
Concept inspection never invokes an LLM or `SemanticAssessmentService`.

Contextual meaning and explanation come only from the LearningObject's
prepared enrichment. New enrichment prompts include the established Concept
sense internally, and persisted enrichment records bind the Concept ID and
sense key. The read path requires those bindings plus matching source and
support languages. Older enrichment lacking the binding, missing enrichment,
or a support-language mismatch returns a safe 409 instead of guessing from a
DictionaryEntry or generating on demand. Normal content preparation can
re-enrich those rows; the sheet itself cannot. Explanation may be absent,
but contextual meaning is required.

## Flutter feature and overlap policy

`features/concept/` owns a typed domain model/repository, API adapter,
sheet-scoped Cubit (`loading`, `loaded`, `error`), and the presentation sheet.
The video widget owns playback and passes only the tapped trusted annotation.
The renderer partitions text at code-point span boundaries and attaches tap
recognizers only to covered intervals. A non-covered row tap still seeks.
When several LearningObjects cover one tapped interval, the video opens a
chooser listing every covering expression and source position. No longest,
first, or inferred Concept wins silently. Each choice retains its separate
LearningObject ID, including repeated same-Concept occurrences.

Tapping a trusted occurrence pauses the existing player before opening the
sheet. Closing the chooser or Concept sheet never resumes playback
automatically; the player route/controller and media position are preserved.
Active segment state, occurrence emphasis, and sheet selection are distinct.
Read errors remain inside a retryable sheet and never fail the video route.
There are no mastery, save, review-schedule, Practice, or Speech actions.

## Proof and remaining gates

Backend tests cover owner 200, cross-user/wrong-video/missing 404, stale
span rejection, missing/wrong-language enrichment 409, safe response
projection, polysemous `bank`, repeated same-Concept occurrences, and
individually addressable overlap. Flutter tests cover typed decoding,
exact-ID repository requests, tap/pause/close, repeated and polysemous
selection, overlap chooser, retry, and player controls.

The guarded development project currently has a transcript-ready YouTube
video but no automatically ingested LearningObjects. The disposable hosted
smoke therefore associates a temporary learner with the existing video and
adds a trusted `elephants` occurrence plus two `really` occurrences in its
*existing* transcript text. A separate disposable manual fixture supplies
two `bank` senses. Real Auth/FastAPI/Supabase requests passed for the
authorized detail, two distinct meanings, cross-user/missing 404, and
learner-safe transcript annotation. Cleanup removed only exact temporary
auth, association, LearningObject, Concept, and manual-video rows; the
pre-existing YouTube video/transcript were not changed. The smoke is guarded
by `ALLOW_TEST_SEEDING=true`, a matching project ref, and a non-production
environment. On an Android emulator, the authenticated learner opened that
YouTube item, saw the persisted `elephants` annotation, and a native device
tap opened the Concept sheet with its Vietnamese contextual meaning and
source sentence. The separate device integration test dispatched the exact
annotated span callback and passed through Auth, playback/transcript APIs,
Concept API, sheet rendering, pause, close, and player-controller retention.
Its synthetic pointer tap did not reliably reach the RichText recognizer
beside the YouTube platform view; the native touch check closes that gap.
The disposable fixture and credentials were removed after proof.

The 5L-4 development migration and database polysemy proof are in place.
Its separate real semantic-provider smoke previously returned three
`leakage_violation` results; no leakage validation was relaxed. That gate is
not exercised by read-only Concept inspection. For 6A-6, automatic content
extraction/enrichment readiness is a major dependency: Library `ready`
currently means transcript availability, not Concept availability. Build
Video → Learning Session only after defining that readiness transition and
server-authoritative practice entry; do not turn the Concept sheet into an
unsupported scheduling or mastery control.

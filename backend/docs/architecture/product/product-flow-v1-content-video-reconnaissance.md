# Product Flow V1 content/video reconnaissance

Round: **6A-0**  
Status: **READY WITH BLOCKERS**  
Scope: documentation and architecture reconnaissance only  
Inspected: `backend/`, `deeplingo_app/`, and read-only `mobile_app/`

## 1. Decision summary

DeepLingo has most of the trusted learning engine and enough content-ingestion primitives to build Product Flow V1, but it does not yet expose a learner-safe product path from an authenticated import to a video-scoped learning session.

The repository boundary is definitive:

- `backend/` is the active production backend and domain authority.
- `deeplingo_app/` is the only active Flutter application.
- `mobile_app/` is a deprecated, read-only interaction reference.

The first implementation work should therefore establish learner-safe content/library contracts and ownership before building screens. No production file or database object was changed in this round.

## 2. Current target journey and readiness

| Journey step | Current state | Main gap |
| --- | --- | --- |
| Sign in | Ready | None for V1 |
| Onboarding | Ready | None for V1 |
| Home | Visual shell | Hardcoded content; only Review CTA is functional |
| Import/select video | Blocked | Import is privileged and synchronous; no learner library |
| Watch video | Foundation only | V2 has bounded dictation playback, not a full player feature |
| Interactive transcript | Backend primitives only | No learner-safe aggregate API or V2 feature |
| Inspect Concept | Internal data only | No Concept-context view and no safe typed span |
| Practice video | Partial backend | Single-LearningObject planner only; no video-scoped orchestration |
| Complete learning session | Backend partial | No V2 learning-session feature; WATCH/NOTICE renderers absent |
| Initialize mastery/review | Blocked handoff | mastery can be created; ReviewState is not initialized automatically |
| Adaptive Review | Production | Existing backend and V2 ReviewBloc/renderers |
| Progress | Partial backend | skills/mastery reads exist; no product aggregate or V2 screen |

## 3. Backend ingestion architecture

### 3.1 Actual V3 path

The production router is mounted below the configured API V1 prefix and `/v3`. With the current convention, the route is:

```text
POST /api/v1/v3/videos/ingest
```

Call path:

```text
v3_content.ingest_video
→ build_content_ingestion_service(service-role client)
→ ContentIngestionService.ingest_video
→ YouTubeContentProvider / YouTubeService
→ V3 repositories
```

The operation is **synchronous**. It does not enqueue a V3 background job and does not use FastAPI `BackgroundTasks` or the legacy Celery processor.

### 3.2 Current request and response

Request (`VideoIngestRequest`):

```json
{
  "url": "string",
  "target_language": "optional language code",
  "user_id": "optional UUID; ignored as identity"
}
```

The retained `user_id` field is compatibility debt. Authorization comes from the JWT dependency; the field is deliberately not used as authority and should not appear in a new learner-facing contract.

Response (`ContentIngestionResult`) embeds:

- raw `Video`;
- raw `VideoTranscript`;
- every persisted `TranscriptSegment`;
- translation count;
- romanization count.

This is an internal batch result, not an appropriate mobile command response. It can become large and includes models with internal metadata/diagnostics fields.

FastAPI currently returns the normal synchronous success status (`200 OK`); there is no `202 Accepted` job contract. Only the oEmbed metadata request has an explicit 10-second timeout in this path. Transcript retrieval and the route as a whole have no bounded product-level deadline.

### 3.3 Authentication

The route requires `require_content_ingestor`, not merely an authenticated learner. The dependency authorizes only trusted JWT `app_metadata`, including the admin/content-ingestor role or capability. A normal learner cannot call this endpoint today.

### 3.4 Ingestion steps

1. Extract `external_video_id` from supported YouTube URL forms.
2. Fetch public oEmbed metadata with a 10-second HTTP timeout.
3. Inspect available caption tracks to infer the original language; fallback can be `en`.
4. Require the original and optional target languages to be active V3 languages.
5. Upsert Channel.
6. Globally upsert Video by `(source, external_video_id)` and set `pending`.
7. Fetch an original caption track with `youtube-transcript-api`.
8. Merge small captions into sentence-like segments and normalize millisecond timing.
9. Upsert `VideoTranscript` and `TranscriptSegment` rows.
10. If a target-language caption track already exists, independently normalize it and attach translations by `sequence_number`.
11. Generate local Chinese pinyin or Japanese romaji when the optional local libraries and matching active romanization systems are available.
12. Set the Video to `transcript_ready` and synchronously return all segments.

Translation attachment by independently merged sequence number is fragile if source and translated caption segmentation diverge. This is debt, not a reason to perpetuate the legacy aggregate subtitle DTO.

### 3.5 What ingestion does not do

The import stops at `transcript_ready`. It does not automatically:

- extract candidates for all segments;
- resolve Concepts;
- create LearningObjects;
- enrich LearningObjects;
- advance the Video to `learning_objects_ready`.

Those capabilities exist as separate privileged operations:

```text
POST /api/v1/v3/extraction/candidates
POST /api/v1/v3/extraction/resolve
POST /api/v1/v3/learning-objects/{learning_object_id}/enrich
```

Candidate extraction/resolution is segment-scoped. There is no whole-video V3 orchestration endpoint or V3 worker that chains these operations. The old `app/workers/video_processor.py` targets the legacy public-schema pipeline and is not the Product V1 job implementation.

### 3.6 Persistence, ownership, and deduplication

`v3.videos` contains no `user_id`. A Video is global/shared content, with a unique `(source, external_video_id)` constraint. Importing the same YouTube URL upserts the same global Video and currently reprocesses it rather than returning a duplicate conflict.

There is no V3 learner-to-video ownership/save/recent association. The legacy `public.user_library` must not be treated as the V3 product model.

The smallest coherent V1 “Library” is: **global deduplicated Videos explicitly associated with the current learner because they imported or saved them**. That requires a small V3 learner-video association owned by the server. It need not include recommendations, favorites, or detailed watch progress in the first slice.

### 3.7 Processing states and failure behavior

The database enum is:

```text
pending
transcript_ready
learning_objects_ready
failed
```

The current ingestion service only writes `pending`, `transcript_ready`, and `failed`. `pending` does not distinguish import accepted, metadata, transcript, translation, or enrichment stages. There is no dedicated status endpoint, although raw Video detail exposes `processing_status` and `processing_error`.

Current failure behavior:

| Failure | Current behavior | Product safety |
| --- | --- | --- |
| Invalid YouTube URL | HTTP 400, generally before Video exists | Understandable but not a stable typed error |
| Video missing/private/unavailable | HTTP 400 from metadata/transcript provider | Human-readable messages are inconsistent/localized |
| Transcript disabled/missing | HTTP 400; persisted Video becomes `failed` if Video already exists | Usable internally, not a typed UI contract |
| Unsupported language | HTTP 400 | Reason is usable but untyped |
| Provider/network failure | Usually HTTP 400 in YouTube wrapper or uncaught server error; Video may be `failed` | Not consistently product-safe |
| Duplicate URL | Global upsert and reprocess | No duplicate result/status semantics |
| Unexpected processing failure | stores truncated exception in `processing_error`, logs, rethrows | Raw diagnostic may leak through raw Video API |

A mobile request should not wait for this entire workflow. Product V1 should use a hybrid command model: authenticate learner, validate/deduplicate/associate/enqueue, return an accepted summary/job identity, then poll a learner-safe status/detail endpoint. Polling is the smallest V1 mechanism; Realtime is optional.

## 4. Video/content read APIs

The existing GET endpoints use the anonymous Supabase client and the current RLS policies make content publicly readable. They return internal domain models rather than purpose-built learner DTOs.

| Product need | Current API/capability | Status | Needed change |
| --- | --- | --- | --- |
| Import YouTube | `POST /api/v1/v3/videos/ingest` | INTERNAL ONLY | Authenticated learner command, ownership association, async/hybrid response |
| List library | `VideoRepository.list_public` only; no route and no ownership | MISSING | New current-learner library endpoint |
| Video detail | `GET /api/v1/v3/videos/{id}` raw `Video` | PARTIAL | Safe `VideoDetail`; omit metadata/error internals |
| Processing status | Raw field on Video detail | PARTIAL | Stable product status/error DTO; polling semantics |
| Transcripts for video | `GET /api/v1/v3/videos/{id}/transcripts` | PARTIAL | Select/aggregate learner track without provider metadata |
| Segments | `GET /api/v1/v3/transcripts/{id}/segments` | PARTIAL | Safe ordered segment view, preferably within transcript view |
| Translations | Repository/table only | INTERNAL ONLY | Aggregate selected-language translations into segment views |
| Romanizations | Repository/table only | INTERNAL ONLY | Join active system code/text into segment views |
| LearningObjects for video | No repository method or route | MISSING | Verified, learner-safe video query |
| Concepts for video | No route | MISSING | Join through trusted LearningObjects, never surface matching |
| Concept details in occurrence | Raw Concept/LO/enrichment parts exist | INTERNAL ONLY | Safe `ConceptContextView` aggregate |
| Start video learning session | Single-LO planner route only | PARTIAL | Video-scoped selection/session command |
| Execute activity | `GET .../session-activities/{id}/execute` | REUSE AS-IS | Extend V2 renderer coverage |
| Create attempt | `POST /learner/me/attempts` | REUSE AS-IS | Reuse JWT client/contracts |
| Assess attempt | `POST /learner/me/attempts/{id}/assess` | REUSE AS-IS | Fix initial review-state handoff first |
| Progress | skills list + concept mastery reads | PARTIAL | Small learner-safe aggregate for Home/Progress later |

### 4.1 Learner-safe DTO gap

Raw models expose or can expose fields the product should not depend on:

- Video `processing_error` and arbitrary `metadata`;
- Transcript `provider_metadata`;
- Translation `provider_metadata` and provenance details;
- Concept metadata and `sense_key` internals;
- LearningObject `raw_ai_diagnostics`, confidence, extraction/source internals;
- enrichment provider/model/prompt diagnostics.

Product V1 needs small read models conceptually equivalent to `VideoSummary`, `VideoDetail`, `TranscriptSegmentView`, `LearningObjectView`, and `ConceptContextView`. These names are planning labels, not finalized schemas.

Supabase grants, RLS, and Data API exposure are separate controls. Any new V3 library/content table must explicitly receive the intended grants, RLS policy, and schema/API exposure; current Supabase platform changes also make explicit API exposure increasingly important for new tables. See the official [API security guide](https://supabase.com/docs/guides/api/securing-your-api) and [Data API changelog](https://supabase.com/changelog?tags=data+apis).

## 5. Transcript and Concept domain mapping

### 5.1 Legacy subtitle versus current V3 domain

The legacy app expects one denormalized `Subtitle` with maps and AI flags. V3 deliberately separates:

```text
Video
→ VideoTranscript
→ TranscriptSegment
   → SegmentTranslation(s)
   → SegmentRomanization(s) + RomanizationSystem
   → LearningObject occurrence(s)
      → Concept (sense identity)
```

Required V2 transformations should happen in a learner-safe backend aggregate and then in V2 data mappers, not in widgets:

- seconds become authoritative `start_ms`/`end_ms` durations;
- translations are keyed or listed by language code after a backend join;
- romanizations include the system code, not an inferred legacy map key;
- LearningObjects are verified annotations on segments;
- Concepts retain ID/sense association; surface text is display data only.

### 5.2 Interactive transcript feasibility

Already available in storage:

- YouTube external ID and global Video identity;
- ordered segment timing and text;
- normalized translations;
- normalized romanizations;
- verified LearningObjects when the separate resolution pipeline has run;
- Concept IDs/types/canonical expressions;
- occurrence context and media timing.

Missing for the product:

- one safe video/transcript aggregate API;
- whole-video LearningObject production;
- explicit learner-safe character spans;
- Concept occurrence view;
- V2 player/transcript state and UI.

### 5.3 LearningObject highlighting

Current persisted LearningObjects have `evidence_text` and `occurrence_index`, plus `start_ms`/`end_ms`. The timing fields are media windows, not character spans. Candidate extraction computes `evidence_start` and `evidence_end`, but resolution stores them only inside `raw_ai_diagnostics`, not as typed trusted LearningObject fields.

Therefore exact inline highlighting is **not safe today**:

- `evidence_text` can repeat in one segment;
- overlapping/nested expressions are possible;
- `occurrence_index` identifies a Concept occurrence for persistence but does not identify a display span by itself;
- substring matching could select the wrong sense/occurrence;
- raw diagnostics must not become a learner API contract.

V1 may display an occurrence as a separate trusted chip/card before span support, but exact in-line highlighting requires persisted, validated offsets or a safe server-generated annotation list. Offsets must be defined against a specific normalized text representation.

### 5.4 Concept popup data

| Learner-visible data | Current source | Availability |
| --- | --- | --- |
| Concept ID/sense association | LearningObject `concept_id` | Available internally |
| Canonical expression | Concept `canonical_text` | Available internally |
| Type/part | Concept `type`; dictionary part of speech where linked | Available internally |
| Difficulty | Concept/LO scores and enrichment | Available internally; needs presentation policy |
| Current evidence/occurrence | LearningObject | Available internally |
| Previous/next context and time | LearningObject | Available internally |
| Translation | SegmentTranslation / enrichment result | Available internally |
| Romanization | SegmentRomanization | Available internally |
| Contextual meaning/explanation | enrichment nested in `raw_ai_diagnostics` | Internal only |
| Learner actions/state | mastery/save/session systems | Partial or missing |

The legacy interaction is word-centric:

```text
tap token → dictionary lookup by surface word
```

V2 must be Concept/sense-centric:

```text
tap trusted LearningObject annotation
→ exact Concept ID and sense
→ current occurrence/context
→ contextual meaning/explanation
→ server-authorized learner action
```

`DictionaryEntry`, `Concept`, and `LearningObject` are different objects. Neither tokenization nor `canonical_text` may be used to infer Concept identity.

## 6. Legacy `mobile_app` findings

The old app contains valuable interaction evidence but also direct HTTP calls, stale routes, caller-provided identity, raw maps, and widget-owned networking. None of its architecture should be imported.

### 6.1 Old full-video player

The legacy `VideoPlayerPage`:

- creates `youtube_player_flutter`'s `YoutubePlayerController` with autoplay and captions disabled;
- listens to controller updates and reads position in seconds;
- applies a fixed +0.2 second timing offset;
- linearly scans all subtitles for an inclusive start/end match;
- updates the active row and auto-scrolls it to 25% alignment;
- throttles auto-scroll to 400 ms and suppresses it for about 1.2 seconds after user scrolling;
- tap seeks; double-tap seeks and plays;
- long-press pauses, opens an explanation sheet, and resumes if previously playing;
- calls `pause()` in `deactivate()` and disposes the controller.

Worth preserving conceptually:

- position-driven current-segment selection;
- seek by segment;
- active-row auto-scroll that yields to user scrolling;
- pausing around overlays and lifecycle changes;
- translation/romanization toggles.

Weaknesses to correct in V2:

- O(n) segment scan on every player update instead of monotonic cursor/binary search;
- magic timing offset;
- active line is not explicitly cleared during gaps;
- delayed user-scroll reset is not modeled as owned state/timer;
- `deactivate()` is not a complete background lifecycle policy;
- controller, transcript, explanation, and navigation responsibilities live in one widget;
- dependency is `youtube_player_flutter`, while V2 already uses `youtube_player_iframe`;
- subtitle/dictionary identity is surface-based.

### 6.2 Comparison with V2 DICTATION playback

V2 already has a better low-level source-window implementation:

- `SourceMediaWindow` identifies provider, external video, and trusted window;
- `WindowedMediaPlayer` separates media events/positions from the controller;
- YouTube is cued by external ID and bounded start/end;
- `BoundedDictationPlaybackController` seeks, replays, clamps relative position, and pauses at the end with 75 ms tolerance;
- the Review screen pauses playback when the app is not resumed;
- controller errors become typed UI state.

Future design should share a low-level provider/media adapter where useful, but keep distinct controllers:

- full-video controller: unrestricted play/seek, absolute position, transcript synchronization, fullscreen;
- bounded-window controller: current DICTATION semantics.

Do not force the full-video use case into `DictationPlaybackController`, and do not refactor either during reconnaissance.

### 6.3 Legacy reuse matrix

| Legacy capability | Legacy file(s) | Value | Reuse strategy | V2 destination |
| --- | --- | --- | --- | --- |
| Video import | `features/home/.../home_page.dart`, `home_bloc.dart`, `import_video.dart` | URL dialog; importing/success/error states; refresh | PORT UX IDEA | `features/library/application` + presentation |
| Video import HTTP | `home_remote_datasource_impl.dart` | Old `/videos/import`, no JWT | DO NOT REUSE | Rebuild with V2 `ApiClient` |
| Video list/cards | `home_page.dart`, `video_grid.dart`, `video_card.dart` | thumbnail, status badge, empty/loading/error patterns | PORT UX IDEA | `features/library/presentation`, current design system |
| Library networking | `features/library/.../library_page.dart` | Old raw-map library | DO NOT REUSE | Typed repository/BLoC using JWT |
| Full video player | `video_player_page.dart` | playback/transcript interaction | PORT ALGORITHM | `features/video/application` + presentation |
| Current-segment timing | `video_player_page.dart` | position-to-segment behavior | PORT ALGORITHM | Video playback/transcript coordinator, improved lookup |
| Auto-scroll | `video_player_page.dart` | active-line following with user override | PORT ALGORITHM | Interactive transcript controller/widget |
| Translation display | `video_player_page.dart`, `subtitle.dart` | language toggle/fallback UX | PORT UX IDEA | Segment view + transcript presentation |
| Romanization display | `video_player_page.dart`, `ruby_text_widget.dart` | optional ruby/romanization presentation | PORT ALGORITHM | V2 transcript typography component after alignment validation |
| Ruby token alignment | `ruby_text_widget.dart` | Character/token pairing experiment | REFERENCE ONLY | Rebuild against normalized backend system/span data |
| Dictionary popup | `dictionary_popup.dart`, `dictionary_ai_widget.dart` | bottom-sheet interaction, context preservation | PORT UX IDEA | `features/concept/presentation` |
| Token-to-definition lookup | `dictionary_popup.dart` | Surface token lookup | DO NOT REUSE | Trusted LearningObject → Concept context |
| Save vocabulary/groups | `dictionary_popup.dart` | Save interaction idea | REFERENCE ONLY | Future saved Concept API; no caller `user_id` |
| Sentence explanation | `video_player_page.dart`, subtitle datasource/model | Pause/open/resume pattern | PORT UX IDEA | Concept/occurrence sheet, safe server DTO |
| Practice entry | `video_player_page.dart` | Clear CTA from source content | PORT UX IDEA | Video detail/player → server learning session |
| Legacy practice engine | `practice_page.dart` | Local dictation/shadowing and direct multipart HTTP | DO NOT REUSE | Existing server activities/renderers; shadowing out of V1 |

### 6.4 Explicitly prohibited legacy patterns

- `/videos/import`, `/videos/featured`, `/library/`, `/subtitles/...`, and legacy dictionary/vocabulary paths;
- `AuthService.userId`, `user-id` headers, query-string `user_id`, or body-supplied learner authority;
- widget-owned `http` calls and hardcoded base URLs;
- raw `Map<String, dynamic>` product models;
- old repositories/state/navigation/error handling;
- old colors/components as a visual source of truth;
- token/substring lookup as Concept identity;
- local practice scoring or mastery decisions.

The legacy tree was inspected only and was not modified by this round.

## 7. Current `deeplingo_app` state

### 7.1 Feature audit

| Feature | Current V2 classification | Evidence/notes |
| --- | --- | --- |
| Auth | PRODUCTION | session-backed repository, AuthBloc, screens, route guards |
| Onboarding | PRODUCTION | typed repository/BLoC/screens and language profile path |
| Home | VISUAL SHELL | one stateless hardcoded screen |
| Review | PRODUCTION | API repository, ReviewBloc, execution models, assessment flow |
| Video | MISSING / ROUTE PLACEHOLDER | `/video/:videoId` renders `StructuralPage` |
| Library | MISSING / ROUTE PLACEHOLDER | `/library` renders `StructuralPage` |
| Dictionary/Concept | MISSING | no feature tree |
| Learning session | MISSING | ReviewBloc is not a general learning-session owner |
| Profile | ROUTE PLACEHOLDER | placeholder with functional sign-out action |
| Shared/core | PRODUCTION FOUNDATION | no `shared/` feature directory; reusable `core/` contains `ApiClient`, `SessionManager`, config/errors |
| Design system | PRODUCTION FOUNDATION | tokens, theme, cards, fields, states, buttons, sheets |

### 7.2 Home audit

Home currently renders:

- a hardcoded “Continue Learning” hero;
- a hardcoded review-ready card whose Review CTA is functional;
- three hardcoded recommended-content cards;
- a no-op notifications button and no-op learning/content cards.

It has no Home repository/BLoC and performs no backend content query. The minimum Product Flow change is not a redesign: load a small server-backed current-learner content summary (recent/library items plus review availability), preserve the existing visual hierarchy, and route import/select actions into Library/Video.

### 7.3 V2 playback and renderer inventory

V2 has no general Video domain model, repository, BLoC/Cubit, full-video controller, transcript presentation, or Video screen. Its YouTube code is intentionally DICTATION-specific.

Reusable review presentation exists for:

- MCQ;
- CLOZE;
- DICTATION;
- TRANSLATION;
- SENTENCE_BUILD.

`CompositeActivityRenderer` does not support WATCH or NOTICE. Future work should extract a shared activity renderer registry/contract and let Review and LearningSession provide their own shells and orchestration. Do not copy renderer widgets into a second feature.

## 8. Planner and video-scoped learning

### 8.1 Existing pieces

The backend has tested components for:

```text
PlannerContext
→ CandidateGenerator
→ EligibilityEvaluator
→ LearnerRelevance/CandidateScorer
→ DiversitySelector
→ Sequencer
→ SessionAssembler
```

The public-style learner endpoints expose each stage and session assembly for **one LearningObject**. `PlannerService.plan()` remains deliberately unimplemented for global planning.

The selector admits at most one candidate of each activity type (`SAME_ACTIVITY_TYPE_LIMIT = 1`) and the sequencer orders WATCH → NOTICE → MCQ → CLOZE → DICTATION. Session assembly persists a session and activities through separate Supabase REST operations; it documents that atomicity and idempotency are not guaranteed.

### 8.2 Selected-video feasibility

The desired V1 flow is feasible without a global autonomous curriculum:

```text
selected Video
→ query verified LearningObjects for that Video
→ attach Concepts and learner state
→ generate candidates
→ eligibility/relevance/scoring
→ select/sequence bounded N
→ assemble session
```

Missing pieces are:

- `LearningObjectRepository.list_for_video` with deterministic ordering/filtering;
- safe whole-video LearningObject production before planning;
- a multi-LearningObject video-scoped planner orchestration/endpoint;
- an explicit decision on whether the one-per-activity-type diversity cap is correct across many Concepts;
- transactional/idempotent session assembly appropriate for a retryable mobile command;
- automatic ReviewState initialization for selected/assessed Concepts.

### 8.3 WATCH and NOTICE

Both types are deterministically generated, validated, persisted, mapped to learner-safe execution DTOs, and intentionally produce no mastery evidence.

- WATCH returns `video_id`, segment ID, trusted time window, and transcript text. Its generated payload still declares source audio unavailable, and execution does not embed the external YouTube ID; integration must resolve the learner-safe Video source.
- NOTICE returns evidence/context and a display-safe subset of Concept fields. Its internal `concept_id` is omitted from the learner display payload.

They are viable Product V1 activity types after V2 renderers and playback integration are added. They should not initialize mastery merely by exposure.

## 9. Initial learning to review handoff

This is a genuine correctness blocker.

Current behavior:

- a first accepted assessment can create `ConceptMastery` from an empty baseline;
- skill aggregation can create/update learner skill state;
- review update policy maps MCQ, CLOZE, DICTATION, RECALL, TRANSLATION, and SENTENCE_BUILD to a review mode, including activity-type fallback outside a review-origin session;
- WATCH and NOTICE intentionally create no review update;
- `ReviewScheduler` requires the corresponding ReviewState to exist and raises if it does not;
- the atomic assessment path likewise requires an existing ReviewState before constructing the transaction payload.

`ReviewStateService.initialize_for_concept` exists and initializes one requested mode with an initial due time of the server initialization time (`now` by default). It is not exposed as a learner command and is not invoked by planner/session assembly/first assessment. There is no automatic multi-mode initialization policy.

Product Flow must define a server-owned transition, preferably atomically at the first accepted evidence (or deterministically when a trusted Concept is admitted to the learning session). Flutter must not choose review modes or due dates. Until this exists, an initial learning assessment may be rejected/rolled back at the review scheduling boundary.

## 10. Learner actions from content

| Action | Current support | V1 decision |
| --- | --- | --- |
| Learn this Concept | Single-LO planner can assemble, but no product command/context API | Add server command later; client supplies trusted LO ID/action only |
| Already know | No authoritative evidence/mastery semantics | Do not show in V1 until policy exists |
| Save for later | `saved_concepts` table/RLS exists; no V3 repository/API found | Optional later V1 addition, not first slice |
| Practice video | Planner components exist but video orchestration is missing | Required backend endpoint for 6A-6 |

## 11. Target Product Flow architecture

```text
Home
  → compact learner content/progress summary
  → LibraryRepository

Library (LibraryBloc)
  → authenticated import command
  → current-learner video associations
  → polling of safe processing status

Video (VideoBloc + full-video playback controller)
  → VideoRepository
  → VideoDetail + TranscriptSegmentView
  → playback position ↔ current segment
  → trusted LearningObject annotations

Concept sheet (small scoped Cubit/BLoC if needed)
  → ConceptContextView by LearningObject ID
  → server-authorized actions

Practice video
  → LearningSessionRepository
  → server creates video-scoped session

Learning session (LearningSessionBloc)
  → shared activity renderer registry
  → execute → attempt → assess
  → server mastery/skill/review transition

Adaptive Review
  → existing ReviewBloc and review orchestration
```

Ownership boundaries:

- `LibraryBloc`: list/import/retry/poll library items, not playback.
- `VideoBloc`: detail/transcript/loading/current data state; playback timing can live in a dedicated controller/Cubit.
- `LearningSessionBloc`: session lifecycle, current activity, attempts/assessment, not review queue orchestration.
- existing `ReviewBloc`: remains review-specific.

All networking must use V2 `ApiClient` + `SessionManager` JWT. Flutter supplies learner intent; backend supplies identity, Concept/LO association, eligibility/relevance, correctness, mastery, and review scheduling.

## 12. Backend gap classification

| Backend item | Classification | Reason/next contract |
| --- | --- | --- |
| YouTube metadata/transcript providers and normalizer | REUSE AS-IS | Proven ingestion primitives; wrap behind product orchestration |
| V3 Video/Transcript/Segment repositories | REUSE AS-IS | Add queries/DTO mapping rather than replacing domain |
| Learner import command | NEW ENDPOINT | Normal auth, no caller identity, accepted/idempotent response |
| Learner-video Library association | BACKEND LOGIC GAP | Global Video is not user-owned; add smallest server-owned association |
| Library list | NEW ENDPOINT | Current learner only, safe summaries |
| Video summary/detail/status DTOs | SMALL DTO/API ADDITION | Hide metadata/raw errors and stabilize UI semantics |
| Transcript aggregate with translations/romanization | NEW ENDPOINT | Avoid client fan-out and raw provider records |
| Verified LOs/Concept occurrence view | NEW ENDPOINT | Trusted join and learner-safe fields |
| Typed annotation offsets | BACKEND LOGIC GAP | Candidate offsets are diagnostics only; exact highlight unsafe |
| Whole-video extract/resolve/enrich pipeline | BACKEND LOGIC GAP | Current operations are manual/segment-scoped |
| Background execution + polling | BACKEND LOGIC GAP | Current import synchronously blocks |
| Video-scoped planner/session | NEW ENDPOINT | Compose existing planner stages over multiple verified LOs |
| Execute/attempt/assess APIs | REUSE AS-IS | Already authenticated and server authoritative |
| WATCH/NOTICE generation/execution | REUSE AS-IS | Add V2 renderers and Video source integration |
| Initial ReviewState creation | BACKEND LOGIC GAP | Must be server-owned and atomic with first applicable evidence |
| Saved Concept API | NOT NEEDED FOR FIRST SLICE | Schema exists; Product V1 can add after Concept interaction |
| “Already know” | NOT NEEDED FOR V1 | No evidence policy exists |
| Progress aggregate | SMALL DTO/API ADDITION | Skills/mastery data exists; defer to Home/Progress round |
| Speech/shadowing/roleplay | NOT NEEDED FOR V1 | Explicitly out of scope |

## 13. Flutter gap classification

| Flutter item | Classification | Next action |
| --- | --- | --- |
| Auth/onboarding | REUSE | Keep current BLoCs and guards |
| V2 `ApiClient`/JWT session | REUSE | All new repositories use it |
| Design system | REUSE | Build all new presentation with current components/tokens |
| Home interaction hierarchy | PORT BEHAVIOR | Make current shell data-driven; do not port legacy visuals |
| Library route | PLACEHOLDER TO REPLACE | Typed feature with data/domain/application/presentation |
| Import state UX | PORT BEHAVIOR | Recreate legacy dialog/state lessons in LibraryBloc |
| Video route | PLACEHOLDER TO REPLACE | Typed Video feature and player/transcript screen |
| Full-player synchronization | PORT BEHAVIOR | Reimplement improved algorithm on V2 iframe foundation |
| General player controller | NEW V2 IMPLEMENTATION | Share only low-level provider abstraction with DICTATION when justified |
| Transcript/ruby presentation | PORT BEHAVIOR | Rebuild against V3 safe views/annotation spans |
| Concept bottom sheet | NEW V2 IMPLEMENTATION | LearningObject/Concept-centric, never token identity |
| Learning-session feature/BLoC | NEW V2 IMPLEMENTATION | Separate from ReviewBloc |
| Review activity renderers | REUSE | Share through renderer contract/registry, no duplication |
| WATCH/NOTICE renderers | NEW V2 IMPLEMENTATION | Add to shared activity presentation later |
| Legacy HTTP/auth/repositories | NOT NEEDED / PROHIBITED | Do not import |
| Legacy shadowing/practice engine | NOT NEEDED | Outside Product Flow V1 |

## 14. Product Flow blockers, debt, and optional polish

### BLOCKER

1. Ordinary authenticated learners cannot call the current privileged ingest route.
2. Ingestion is synchronous and has no mobile-safe accepted/job/status contract.
3. There is no V3 learner-video Library association or list endpoint.
4. Import does not orchestrate extraction/resolution/enrichment, so a transcript-ready Video may have no LearningObjects.
5. There is no safe aggregate transcript/translation/romanization/LO/Concept API.
6. Exact LearningObject highlighting lacks trusted typed spans.
7. Video-scoped multi-LO session planning is missing.
8. Initial learning does not initialize ReviewState, so the first assessment-to-review transition can fail.
9. V2 Library, Video, Concept, and LearningSession features are absent/placeholders.

### DEBT

1. Raw public content endpoints expose internal metadata/diagnostics-shaped models.
2. `VideoIngestRequest.user_id` remains despite being ignored.
3. Processing states are too coarse for product feedback and raw errors are not typed.
4. Translation alignment assumes independently normalized sequence numbers match.
5. Language detection can fall back to English and needs observable confidence/failure semantics.
6. Global re-import reprocesses rather than producing explicit idempotent semantics.
7. Session assembly is not atomic/idempotent through current REST repositories.
8. Planner diversity permits only one activity per type, which needs validation for multi-Concept video sessions.
9. WATCH source integration and full-video media abstraction need alignment.
10. Home/progress lack small aggregate APIs.

### NICE TO HAVE

- Realtime processing updates instead of polling;
- content discovery/search/recommendation;
- watch-position persistence and detailed progress;
- refined multi-script ruby layout;
- saved Concepts/groups after the core journey works;
- rich import-stage animation and advanced player overlays.

## 15. Antigravity candidates

Antigravity polish is appropriate only after contracts and behavior are working:

| Surface | Why it benefits |
| --- | --- |
| Home content cards | High-frequency decision surface; needs clear continue/import/review hierarchy |
| Library | Import processing, empty/error/ready states need legible motion and status |
| Video detail/player | Dense media, controls, and state transitions require careful hierarchy |
| Transcript overlays | Active segment and Concept annotations must remain readable over motion |
| Concept bottom sheet | Context, meaning, learner state, and action need progressive disclosure |
| Learning-session shell | Must feel continuous while accommodating shared heterogeneous renderers |
| Progress | Multiple mastery/skill signals need restrained visual explanation |

Do not invoke or apply Antigravity design work before the corresponding product contract exists.

## 16. 5L-4 dependency

Concept Sense Identity 5L-4 is implemented locally, but hosted migration/application smoke may still be pending.

Can proceed before hosted application:

- this reconnaissance;
- Flutter feature skeletons and typed models based on reviewed contracts;
- learner-safe API design;
- local repository/service tests;
- Library/import/status work that carries Concept IDs opaquely.

Must wait for hosted migration/smoke before claiming production E2E:

- hosted Concept creation/resolution using `sense_key` uniqueness;
- exact LearningObject → Concept/sense interaction against remote data;
- video-scoped session and review E2E relying on sense-aware Concept rows.

No Product Flow API may assume surface text uniquely identifies a Concept, regardless of hosted migration timing.

## 17. Recommended Phase 6 sequence

1. **6A-1 — Content / Library contracts**  
   Finalize global Video versus learner association, safe DTOs, import idempotency, status/error vocabulary, RLS/grants, and focused tests.
2. **6A-2 — Learner YouTube Import + processing orchestration**  
   Add authenticated import command, server-owned association, background/hybrid processing, whole-video content pipeline, and polling status.
3. **6A-3 — V2 Library + Video Detail / full player foundation**  
   Replace placeholders, add repositories/BLoCs, implement player lifecycle and basic detail.
4. **6A-4 — Interactive Transcript contracts and V2 UI**  
   Aggregate segments/translations/romanizations, synchronize playback, and add validated annotation spans.
5. **6A-5 — Concept interaction**  
   Safe Concept occurrence DTO/sheet and supported learner actions; apply hosted 5L-4 gate.
6. **6A-6 — Video → Learning Session backend**  
   Multi-LO video planner/session command, idempotency, WATCH/NOTICE integration, and initial ReviewState policy.
7. **6A-7 — V2 Learning Session UI**  
   LearningSessionBloc, shared renderer registry/shell, WATCH/NOTICE renderers, existing attempt/assessment flow.
8. **6A-8 — Data-driven Home + Progress**  
   Replace hardcoded cards with compact aggregates and return-to-content flow.
9. **6A-9 — Full authenticated Product E2E**  
   Import → processing → watch → Concept → practice → assessment → mastery/review → adaptive review.

The evidence justifies splitting the expected “Video Detail + Player” round: backend content processing must be made product-safe before the V2 player can rely on it, while full transcript annotations should follow the basic player.

## 18. Recommended first vertical slice

The best visible slice remains:

```text
authenticated learner
→ paste YouTube URL
→ server validates, globally deduplicates, and associates it with learner
→ command returns without a long mobile wait
→ V2 Library shows pending/ready/failed safe status
→ learner opens a transcript-ready Video Detail
```

Boundaries for this first slice:

- stop at basic Video Detail; do not fake Concept highlighting or practice;
- use polling, not Realtime;
- do not expose raw processing errors/metadata;
- do not reuse legacy routes or caller identity;
- define ownership/idempotency in 6A-1 before implementation;
- the vertical slice is complete only when an ordinary authenticated learner can perform it with the V2 JWT client.

This gives visible product value while establishing the contracts every later player, transcript, and learning-session round needs.

## 19. Files and production impact

Created:

```text
backend/docs/architecture/product/product-flow-v1-content-video-reconnaissance.md
```

Production files modified: **NONE**  
Database migrations added or changed: **NONE**  
`mobile_app` files modified by this round: **NONE**

## 20. Recommended next round

Proceed with **6A-1 — Content / Library Contracts** as a focused backend contract round. It should decide and test the learner-video association, safe read DTOs, authenticated import command semantics, processing/status errors, idempotency, explicit Supabase grants/RLS/exposure, and polling contract—without building Flutter screens yet.

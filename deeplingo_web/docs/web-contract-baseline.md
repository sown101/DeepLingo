# WEB-9B — Current backend contract baseline

Status: reviewed against the repository's current V3 backend routes and service
implementations on 2026-09-29. This is a Web compatibility baseline, not a
backend schema export and not a promise about future contracts. Backend sources
are read-only evidence; the handwritten Web boundary remains authoritative for
what the UI consumes.

The cross-layer findings here extend the current findings in
[frontend architecture](../../docs/architecture/FRONTEND_ARCHITECTURE.md#api-contracts-current--target--migration-gap)
and [data authority](../../docs/architecture/DATA_AUTHORITY.md#react-web-contract).
No standalone Backend→Web audit document was present when this baseline was
prepared; the architecture W04 audit is the existing cross-layer record.

## Endpoint parity matrix

“Service shape” below means the value returned by the route's current service
before FastAPI response serialization. Pydantic defaults/null exclusion are
called out separately; `response_model_exclude_none=True` matters for feedback
and Practice `/next`.

| Surface / endpoint | Backend model → current service-emitted shape | Web decoder / consumed fields | Required, nullable, enum/status, ignored fields | Relative strictness and actual drift risk |
|---|---|---|---|---|
| Languages `GET /languages` | `list[Language]`; active repository rows with `code,name_en,name_native,script,is_active,display_order` | `parseLanguages`; all six fields | All required/non-null; `is_active` bool; display order integer. Unknown properties ignored. | Decoder now fails on missing/wrong fields instead of substituting empty values. Web additionally requires nonempty display text, compatible with current active catalog service. |
| Learner profile `GET /learner/me/profile` | `Profile`; current user's profile or 404; nullable `display_name,created_at,updated_at`; `timezone` defaults UTC | No Web adapter/screen consumes this endpoint | `id` required UUID; `display_name`, timestamps nullable; `timezone` non-null. | Not currently part of the Web product path. No Web decoder/risk for current rendering; must be inventoried if adopted. |
| Language profile `GET/PUT /learner/me/language-profile` | `LearnerLanguageProfile`; absent preference returns `{learning_language:null,support_language:null,is_complete:false}`; update returns persisted language/support values and derived completeness | `parseLanguageProfile`; all three fields | Language strings may be null; `is_complete` required bool. | Decoder now requires explicit bool and explicit string-or-null values; the service serializes its Pydantic defaults. |
| Initialize `POST /learner/me/initialize` | `LearnerInitializationResult`; service always supplies `user_id`, `profile_status` (`skipped|created|reused`), initialized/existing skill-state arrays | `parseLearnerInitializationResponse`, called before the subsequent profile read | UUID `user_id` shape is checked then discarded, never compared or used as identity; status enum and both safe skill-state lists required. | Current command receipt is now validated; skills are parsed with the same bounded enum/range decoder. |
| Library list `GET /learner/me/library/videos` | `list[LibraryVideoSummary]`; service constructs every summary field. Processing maps to `pending|processing|ready|failed`; learning status is its enum; failure is explicit null unless processing failed, then safe `{code,retryable,message}` | `parseLibraryVideoSummaryList` → `parseLibraryVideoSummary` | Required: IDs, title/source/statuses/count/language/added timestamp/failure. Thumbnail/duration/prepared language nullable. Failure code enum: five `ContentProcessingFailureCode` values; statuses: four processing and five learning values. Unknown backend columns intentionally ignored. | Decoder now rejects missing fields, invalid status/count/failure, and failed-status/failure mismatches rather than defaulting or dropping data. Service guarantees explicit safe failure projection for processing failures. |
| Library detail `GET /learner/me/library/videos/{id}` | `LibraryVideoDetail`; summary plus `description` (nullable) and `transcript_available` (bool) explicitly supplied by service | `parseLibraryVideoDetail` | Summary fields plus required `transcript_available`; description nullable. | All service-emitted summary/detail nullable fields now require explicit JSON null or the expected value type; malformed success fails. |
| Import/retry/learning retry `POST /learner/me/library/videos`, `/{id}/retry`, `/{id}/learning/retry` | `LearnerVideoImportResponse`; service returns dynamic nonempty `command_status` and detail. Same detail response for all three commands (202) | `parseImportResponse` + `parseLibraryVideoDetail` | `command_status` required string (backend model intentionally leaves it open); `item` required detail. | Envelope and strict detail decoder now fail on malformed success; command-status enum remains intentionally open because backend has no closed enum. |
| Playback `GET /learner/me/library/videos/{id}/playback` | `PlayableVideo`; service constructs an owned item/video projection; model constrains provider to `youtube`, external ID to 11 chars, duration nonnegative | `parsePlayableVideo` | IDs UUID; provider `youtube`; external ID YouTube ID; duration nullable/nonnegative. | Web validates the security-relevant playback shape and is at least as strict for consumed fields. No current risk found. |
| Transcript `GET /learner/me/library/videos/{id}/transcript` | `VideoTranscriptView`; service emits nonempty sorted segments, occurrence annotations already checked against trusted source text, explicit nullable translation, romanization/LO arrays; malformed stored annotations are filtered server-side | `parseVideoTranscriptView` / segment and nested parsers | Segment UUID, 1-based sequence, nonempty text, valid timing; translation nullable; arrays required by current service; occurrence UUID and code-point range. Translation language nullable. Unknown safe-projection extras ignored. | Decoder now rejects malformed segment/occurrence/nested rows instead of silently dropping them; requires explicit nullable translation language and current-service arrays. Server-filtered invalid persisted annotations remain absent from valid fixtures. |
| Occurrence Concept `GET /learner/me/library/videos/{id}/learning-objects/{lo}/concept` | `ConceptInteractionView`; service returns exact trusted occurrence, source slice matches occurrence, meaning required; optional explanation; `meaning_provenance` (`dictionary`/`unverified`) with `dictionary_sense` (headword, reading, part of speech, definition, source/licence names and https URLs) only for dictionary meanings (ADR-017) | `parseConceptInteractionView` | IDs UUID; expression/source/meaning required; code-point range and exact source slice; explanation nullable; absent provenance means `unverified`; `dictionary` requires a complete sense with https links and `unverified` forbids one. | Web enforces exact slice/range, model bounds for expression/context, explicit nullable explanation and provenance/sense consistency; the sheet labels AI meanings and shows dictionary credit links. Concept ID, sense key, sense ID, mastery and diagnostics are not emitted/consumed. Flutter decodes the same rules and shows the credit as selectable text (no link-opening dependency). |
| Practice start `POST /learner/me/library/videos/{id}/learning-sessions` | `VideoLearningSessionStart`; service returns one or more activities and `session_id,status,created,activity_count,next_session_activity_id`; start status comes from session (`planned|active|completed` in current path), count is 1–3 (`VIDEO_PRACTICE_MAX_ACTIVITIES`) | `parseVideoSessionStart` | `session_id` UUID; `session_type` literal `practice`; created bool; count integer 1–3; next activity UUID or null. Unknown extras ignored. | Web checks current service statuses/count and UUIDs; start requires the nullable next-ID field explicitly and ties null to completed. |
| Practice next `GET /learner/me/video-learning-sessions/{id}/next` | `VideoLearningSessionNext`, `exclude_none=True`; service emits `active` + ready current activity, `completed` + count equality/null activity, or `materialization_failed` + null activity; completed count in `[0,total]` | `parseVideoSessionNext` then activity decoder | Session UUID, count fields; current activity nullable/omitted only under `exclude_none`; current service statuses are active/completed/materialization_failed (never planned here). Unknown extras ignored. | Decoder now rejects `planned`, impossible counts, malformed nested activities and count/status mismatches; W02 server-owned completion remains intact. |
| Activity execution `GET /learner/me/session-activities/{id}/execute` and execution embedded in Practice/Review `/next` | `ActivityExecutionResult`; `ExecutionDeliveryService` returns `status="ready"`, activity object, metadata; Web-supported semantic payloads: mcq, cloze, dictation, translation, sentence_build. Backend model also includes watch/notice; Web maps known unsupported types to an unrenderable `unknown` state | `parseActivityResult`, activity-specific execution parsers | Activity ID UUID; activity type backend enum; LO nullable; payload required by type. Dictation window requires ordered nonnegative integer bounds and current YouTube provider/ID. `reason` nullable; `metadata` object. Internal expected response is excluded by service projection. | Decoder now rejects malformed wrapper/identity/supported payloads and unknown future enum values. Known backend enum values without a Web renderer remain unrenderable. Current service narrows the backend's string provider to YouTube; that source-policy narrowing is a compatibility risk if ingestion adds providers. |
| Attempt submission `POST /learner/me/session-activities/{id}/attempts` | `AttemptSubmissionResult`; service always returns `status=submitted`, `attempt` with UUID `attempt_id,submission_id,session_activity_id`, positive attempt number, backend `activity_type`, status and timestamp; `metadata.created` is true for first write and false for same-key reconciliation | `parseAttemptReceipt`; persists only `{attemptId}` as receipt | Top status `submitted`, nested Attempt object and valid UUID `attempt_id` required. Other Attempt fields and all metadata deliberately ignored. | Intentional subset. Ignored `submission_id`, attempt number/type, created flag are not required for recovery (same original UUID/raw response stays in durable pending store; receipt supplies only Assessment selector). |
| Assessment `POST /learner/me/attempts/{attempt_id}/assess` | `LearnerAssessmentFeedback`, `exclude_none=True`; router projection always assigns outcome and feedback text. Emits assessed outcome correct/incorrect/partial, or unassessed/uncertain. Unassessed paths omit nullable `correct`/`score` in JSON; assessed score is `[0,1]`; `correct` may be null if internal assessment feedback has no bool | `parseAssessmentFeedback`; status/outcome/correct/score/text only | `outcome` is optional in Pydantic but always set by current projection. `correct`, `score`, `feedback_text` model-nullable; null correct/score excluded from JSON by route; current service always supplies non-null learner feedback text. Outcomes: correct/incorrect/partial/uncertain; uncertain only unassessed. | **Currently compatible / drift risk:** Web requires service-guaranteed outcome/text, accepts omitted correct/score as null per current serialization, bounds finite score, and rejects missing outcome without fallback. |
| Review queue `GET /learner/me/review-queue` | `ReviewQueuePreview`; service returns available/due/overdue/new counts plus up to five preview items and metadata; available is count of selected new+due+overdue candidates | `parseReviewQueuePreview`; four counts only | Four nonnegative integer counts required. `preview` (Concept IDs, ReviewMode/status/language) and `metadata` intentionally ignored; they do not select/render Review content. | Intentional safe subset; decoder verifies available equals the sum of the three mutually exclusive candidate classes. Metadata and preview IDs/modes remain ignored. |
| Review start `POST /learner/me/review-sessions` | `ReviewSessionStartResult`; current service emits nothing_due/active/completed/materialization_failed; empty start has null session/all-zero progress; active has a session and positive totals; nested activities contain internal IDs/modes but current activity is safe execution | `parseReviewSessionState` | Status enum; progress counters nonnegative integers, nullable position 1..total; session null or `{id}`; current activity nullable. `activities`, created/messages and metadata are not consumed; review metadata/mode/Concept IDs ignored. | Decoder now validates arithmetic/status/current activity consistency from current service projections. No completion is inferred from counts alone; explicit status remains required. |
| Review state `GET /learner/me/review-sessions/{id}` | `ReviewSessionState`; service returns active or completed based on authoritative assessment-application counts; includes progress and activity summaries, but current activity defaults null | `parseReviewSessionState` | Same required progress/status fields; session required for active/completed; current activity legitimately null on state read. Internal activities/metadata ignored. | Arithmetic/status consistency is checked without requiring a current activity on this state-read endpoint. |
| Review next `GET /learner/me/review-sessions/{id}/next` | `ReviewSessionNextResult`; completed snapshot, or active with safe execution, or materialization_failed with safe message; backend internally strips provenance/expected-answer metadata from execution | `parseReviewSessionState`, reducer calls shared activity parser | Same review snapshot fields; activity shape shared with Practice. Internal review identity/mode/scheduling are not promoted. | Arithmetic/status validation applies; malformed supported activity responses fail at decoder boundary, while known unsupported types stay non-renderable. |
| Review Attempt execution | No separate Review execute route; current Review `/next` returns the safe `ActivityExecutionResult`; durable submission uses shared Attempt route above | Shared activity decoder + `ActivityAttemptApi` | No client-selected ReviewMode/ActivityType; review activity selector comes only from server response. | No separate DTO. Same activity wrapper and receipt validation as Practice. |
| Skills `GET /learner/me/skills` | `list[LearnerSkillState]`; repository returns all row fields including required `user_id`, language, enum skill, bounded score/confidence, nonnegative sample/version, nullable updated time | `parseSkillStates`; UI uses language/skill/score/confidence/sample_count/version/time | Skill enum: listening/reading/vocabulary/grammar/speaking/pronunciation. Score/confidence `[0,1]`; sample/version >=0; updated time nullable. `user_id` is a read projection and is not Web identity authority. | Decoder now rejects unknown skills, missing required projections, invalid UUID, non-finite/out-of-range scores and bad counters; user ID remains projection only, not authority. |
| Structured learner errors | FastAPI `HTTPException` bodies are `{detail:string}` or `{detail:{code,message}}`; relevant statuses: 400/422 validation, 401 auth, 404 not found, 409 `submission_conflict`/resource conflict, 503 `attempt_persistence_unavailable` or `practice_temporarily_unavailable`, generic 5xx | `ApiClient` → `detailFromResponse` / `kindFromStatus`; feature UI maps to fixed safe copy | status maps to unauthorized/validation/not_found/conflict/server; network and AbortError map separately to network/timeout. submission_conflict code/message retained and is not retryable; temporary/server errors retryable; raw response retained diagnostically but not rendered. | `ApiError.message` is stable learner-safe copy; structured detail stays available for classification. Tests cover statuses/codes/retryability, internal diagnostic suppression, and Network vs Timeout. Malformed 2xx is rejected by endpoint decoder, not generic ApiClient cast. |

## Model versus service differences and decisions

### Assessment feedback

`LearnerAssessmentFeedback` permits `outcome=None`, nullable correctness/score/text,
and a bounded optional score. The current router helper
`_learner_assessment_feedback` assigns one of the four outcomes on every return
path and always assigns a user-facing feedback string. It returns:

- `unassessed / uncertain`, with score and correctness `None`, when assessment or
  score is unavailable, or semantic evidence is not accepted/confident;
- `assessed / partial`, `correct=False`, with the assessment score for accepted
  semantic scores strictly between 0 and 1;
- `assessed / correct|incorrect` for other assessed results. `correct` can remain
  `None` if internal feedback lacks a boolean; score is still present.

The route's `response_model_exclude_none=True` omits null `correct` and `score`;
it does not omit outcome or current service feedback text. The learner feedback
model has no confidence field; semantic confidence remains server-internal and
is used only to choose assessed versus uncertain output. Web intentionally
requires explicit outcome because the current service guarantees it; it does not
derive outcomes from booleans or invent fallback semantics. Web accepts omitted
correct/score as null to match actual current serialization, validates finite
scores in `[0,1]`, and requires feedback text as a current-service guarantee.
This is **currently compatible / drift risk**: if the service later stops setting
outcome or learner text, the Web boundary will fail loudly.

### Attempt receipt

`AttemptSubmissionResult.metadata.created` is `true` for a newly created row and
`false` when the same immutable submission is reconciled. Both results return the
same attempt identity fields. The Web deliberately consumes only `attempt_id`;
pending recovery already stores the original submission UUID/raw response before
POST and only needs the server Attempt ID to retry Assessment. `submission_id`,
`attempt_number`, `activity_type`, timestamp, and `metadata.created` do not affect
recovery correctness and must not expand persisted pending state or change
submission-ID semantics.

### Review preview and progression counts

Review preview is a count-only Home signal. The service recomputes selection on
session start and sets `metadata.authoritative_for_start=false`; Web intentionally
ignores preview Concept IDs, ReviewMode, candidate status and metadata. No Review
UI is added.

Practice service emits `completed_count == activity_count` only for `completed`;
`active` and `materialization_failed` remain below total. `active` has a current
execution; `completed` and `materialization_failed` have none. Practice `/next`
does not emit `planned`.

Review `_progress` computes `completed`, `pending`, `ready`, `failed`,
`remaining = total - completed - failed`, and current position from the same
activity summaries. Thus `total = completed + pending + ready + failed`,
`remaining = pending + ready`, and completed status has positive total and zero
remaining. Empty start is `nothing_due`, no session, all counters zero. Materialization
failure preserves progress and is not completion. The Web's stricter arithmetic
checks are intentional and preserve W02/server completion authority.

## Error compatibility fixtures

Current route exceptions use scalar `detail` for plain FastAPI errors and object
`detail={code,message}` for structured Library/Practice/Review errors. The Web
retains status classification and structured code while feature screens map to
fixed learner-safe copy. For Attempt `409 submission_conflict`, raw code/message
shape differs by exception path, so the compatibility test covers the current
scalar serialization and ensures it stays a non-retryable conflict. `503
attempt_persistence_unavailable` is currently a scalar code; `503
practice_temporarily_unavailable` is structured. Generic 5xx detail is never
displayed. Transport/network failures and timeouts remain distinct from HTTP 5xx.

## Authority and omission policy

Unknown response properties are ignored by the Web only after known learner-safe
fields parse. In particular `user_id` is never used to establish identity;
Concept/Review/FSRS/provider/expected-answer/Evidence/mastery/skill/completion
authority is never inferred from ignored properties. The Web decoders return
explicit safe subsets for Attempt receipts, queue counts, Review sessions and
activity execution. Decoder omission does not compensate for backend leakage;
safe projection must occur before HTTP serialization.

Absent versus null (2026-10-11): routes declared with `response_model_exclude_none`
(for example `GET /learner/me/video-learning-sessions/{id}/next`) omit null fields, so a
nullable field may be absent rather than `null`. Decoders treat absent nullable fields
(`reason`, `learning_object_id` in activity execution) as null and still validate any
present value strictly. Fixtures built by hand with explicit `null` did not catch this;
backend-emitted fixtures are tracked as debt A22.

## Backend evidence reviewed

Route/model/service evidence (paths updated to the ADR-015 module layout):
[learner routes](../../backend/app/modules/learner/api/routes.py),
[review routes](../../backend/app/modules/review/api/routes.py),
[Library router](../../backend/app/modules/content/api/library.py),
[playback router](../../backend/app/modules/content/api/playback.py),
[Practice/execution routes](../../backend/app/modules/learning/api/routes.py),
[assessment router](../../backend/app/modules/assessment/api/routes.py),
[Library model](../../backend/app/modules/content/domain/library.py) and
[Library service](../../backend/app/modules/content/application/library.py),
[playback model](../../backend/app/modules/content/application/playback_views.py) and
[playback service](../../backend/app/modules/content/application/playback.py),
[Concept interaction model](../../backend/app/modules/content/application/concept_interaction_views.py),
[Practice session model](../../backend/app/modules/learning/application/video_learning_views.py)
and [Practice session service](../../backend/app/modules/learning/application/video_learning.py),
[activity execution model](../../backend/app/modules/learning/application/views.py)
and [execution service](../../backend/app/modules/learning/application/execution.py),
[Attempt model](../../backend/app/modules/assessment/domain/attempt_submission.py) and
[Attempt service](../../backend/app/modules/assessment/application/attempts.py),
[feedback model](../../backend/app/modules/assessment/api/feedback.py), and
[Review model](../../backend/app/modules/review/application/views.py) and
[Review orchestration service](../../backend/app/modules/review/application/session_orchestration.py).

## Remaining contract debt

- No executable shared schema or producer-generated cross-client fixture pipeline.
- Profile `GET /learner/me/profile` is not currently consumed by Web.
- Learner initialization is shape-validated for current required fields, then its
  user ID is discarded before the authoritative language-profile read.
- Service-emission claims are source-reviewed, not captured from a live backend;
  normal tests remain deterministic and do not require hosted availability.
- `ApiClient<T>` remains a transport cast; endpoint-specific decoders are required
  at each consumed success boundary.
- `ApiError.detail` retains response code/raw detail for internal classification;
  `ApiError.message` is stable safe copy. Do not render `detail.message` or
  `detail.raw` directly.

OpenAPI code generation is **not recommended in WEB-9B**. First stabilize these
reviewed learner-safe subsets and producer-emission fixtures. Revisit a curated
OpenAPI inventory only if drift remains costly; generated TypeScript types alone
would not validate runtime JSON or encode authority boundaries.

# Data authority and consistency boundaries

Canonical ownership, authority and consistency rules for persisted data. Backend
code follows them through module-owned repositories and ports (ADR-015).
Hosted security posture and the migration-ledger caveat are recorded in the
[Supabase runbook](../runbooks/supabase-security-and-migration-ledger.md); that
record is development evidence, not a production verification.

## Data ownership matrix

All unqualified application table names below are in schema `v3`.
Readers are backend modules; public/own-row Data API projections have separate grants.
Writers describes permitted authority and the current authoritative path, not unrestricted
SQL access. Service role is a technical capability, not the business owner.

| Data / table | Canonical owner | Readers | Writers | Authoritative mutation path |
|---|---|---|---|---|
| `auth.users`, verified principal | identity (Supabase owns auth persistence) | identity; modules receive CurrentUser | Supabase Auth | Auth sign-up/session verification; never arbitrary client user_id |
| `profiles` | learner; identity ID projection | learner, authorized profile API | learner init (service role); own-row UPDATE of non-pedagogical profile fields under RLS; no direct INSERT/DELETE (SEC-03) | ProfileRepository/initialization; allowed display fields only |
| `user_language_preferences` | learner | learner/content/learning/review | learner application | validated JWT-owned language-profile/preference service; not direct pedagogical client mutation |
| `languages` | content reference catalog | all modules; public catalog | trusted maintenance/content authority | LanguageRepository/approved catalog migration |
| `romanization_systems` | content | content/learning | trusted maintenance | catalog migration; language-compatible provider integration |
| `channels` | content | content/clients | trusted ingestion/maintenance | ChannelRepository from source metadata |
| `videos` | content | content/learning/review/clients | content ingestion/preparation workers | VideoRepository global dedup, conditional processing/preparation claims and terminal updates |
| `video_transcripts` | content | content/learning/assessment/review | content ingestion | VideoTranscriptRepository; original/source language chain |
| `transcript_segments` | content | content/learning/assessment/review | content normalization/ingestion | TranscriptSegmentRepository; trusted immutable text once linked to LOs |
| `segment_translations` | content | content/learning/review | trusted ingestion | source-track mapping; translation remains separate from original occurrence |
| `segment_romanizations` | content | content/learning/review | trusted ingestion | validated system/language romanization adapter |
| `dictionary_entries` | content | content/resolution/enrichment; learning companion (read-only `lookup_word`, ADR-021 G2, through a learning-owned port) | trusted resolver/reference maintenance | DictionaryEntryRepository, never learner mastery input |
| `concepts` | content | learner/learning/assessment/review/content | trusted resolution | ConceptRepository semantic-identity upsert with sense_key |
| `concept_dictionary_links` | content | content/enrichment | trusted resolution | resolver/repository links canonical reference and sense |
| `learning_objects` | content | learning/assessment/review/content | grounded resolver + enrichment | exact-span resolution/upsert and per-language prepared enrichment; trigger validates occurrence |
| `learner_videos` (Library association) | content | own Library/playback/learning | JWT-owned Library application | LearnerVideoRepository upsert unique user/video; no ownership transfer from client |
| `learner_video_workspaces` | content (Library association) | own read (RLS select); own workspace/data export | only `PUT /learner/me/library/videos/{id}/workspace/position` and `/workspace/region` (service role) after the Library item → video → current original transcript check (M1 S1) | watch position and study region (segment range of one transcript version, revalidated on read); presentation state, never Attempt, Evidence, mastery or ReviewState |
| `saved_concepts` | content (learner organization) | own organization projections | own organizational writes permitted by existing RLS | explicit own Concept save; not mastery or ReviewState |
| `learner_new_video_imports` | content (learner organization) | service role only | only `v3.charge_new_video_import` (service role) | O12 budget ledger: which learner paid for which not-yet-prepared video; not mastery or learner state |
| `corpus_sentences` | content | service role only | offline import script `import_tatoeba.py` (`--apply`, non-production) | licensed Tatoeba text with author (CC BY 2.0 FR); reference candidates only, shown through `example_sentences` after a sense check (ADR-020) |
| `example_sentences` | content | service role only (via authenticated route after an own-saved-word check) | `GET/POST /learner/me/words/{concept_id}/examples` only | shared reference text (dictionary or validated AI); not a LearningObject, not learner state (ADR-020) |
| `session_activities.example_sentence_id` | learning | not exposed | only `v3.start_or_resume_example_practice_session` (service role) | grounds an example-practice activity to an ExampleSentence instead of a LearningObject; immutable once materialized (ADR-020) |
| `learner_known_concepts` | learner | own read (RLS select) | only `v3.mark_concept_known` after a fully correct known check (ADR-020) | excludes the Concept from new practice; not mastery or ReviewState |
| `learner_companion_settings`, `learner_companion_memory` | learner | own read (RLS select); learning companion through a learning-owned port | server only: consent and delete routes, the companion's end-of-session notes and practised-item counts (ADR-018), reinforcement of a stored note and the learner's own text correction via `PATCH /learner/me/companion/memory/{id}` (ADR-021 G3) | companion context with consent; never read by grading, mastery, review or progression |
| `companion_plans`, `companion_proposals` | learning (companion planner) | own read (RLS select); learning study-plan service | `v3.create_companion_plan` (service role) creates a day's plan and proposals together; `v3.append_companion_proposals` (service role) adds up to two follow-ups when a conversation ends (ADR-021 G4); `POST /learner/me/plan/items/{id}/accept|dismiss` changes only `status` from `open` | daily study-plan snapshot and the learner's choices (ADR-021 G1); not mastery, review or progression, and no authority reads it |
| `word_groups`, `word_group_items` | content (learner organization) | own organization projections | own organizational writes permitted by existing RLS | ownership-checked organization; not V1 scoring authority |
| `learning_sessions` | learning; review owns review-session policy | learning/review/assessment; own projections | learning start/progression; coordinated review lifecycle RPC | Practice start-or-resume RPC; Review lifecycle RPC; old SessionAssembler is non-atomic exception |
| `session_activities` | learning; review owns review provenance | learning/assessment/review; safe execution projection | learning validated materialization; coordinated review reservation | session/reservation RPC + ActivityPersistenceService; expected response internal |
| `attempts` | assessment | assessment and completion/progression projections | canonical raw submission application | ActivityAttemptService validates owned execution/raw input; service-only create_or_reconcile_attempt allocates history number under an activity lock; unique learner/submission UUID and immutable-row trigger (deployed on development only) |
| `assessments` | assessment | assessment and completion projections; safe feedback API | authoritative deterministic/semantic assessment | AssessmentRepository insert/reuse, one authoritative row per Attempt |
| Evidence (no standalone table) | assessment | learner/review proposal policies | assessment Evidence policies | policy-approved typed signal traced to Attempt/Assessment; persisted through existing feedback/application trace |
| `assessment_applications` | assessment | assessment/learning/review completion | coordinated atomic application RPC only | unique assessment_id marker commits with allowed target effects |
| `concept_mastery` | learner | learner/learning/review | learner target proposal committed by assessment coordinator | RPC applies version-checked target; initialization is no assessed gain |
| `learner_skill_states` | learner | learner/learning/review | learner skill mapping/aggregation proposal committed by coordinator | RPC version-checked skill targets; no raw client proficiency |
| `review_states` | review | review/assessment proposal context; own read | review transition proposal committed by coordinator; explicit initial state path | FSRSAdapter target -> atomic RPC; no view/import-created assessed scheduling |
| `review_events` | review | review/audit; own read | atomic assessment application | unique assessment linkage, rating/provenance and safe before/after scheduling snapshots |
| `review_materializations` | review | review/assessment provenance, lifecycle | review reservation/transition RPCs | unique state-version opportunity, reserve/activate/fail; generic session/activity remain learning identities |
| legacy `public.*` tables and views (videos, subtitles, vocabulary, flashcards, user_library, word groups, language_config, learning_activities, stats views) | none — historical compatibility only | no backend reader since ADR-015 (2026-10-05); read-only legacy `mobile_app` only | none from the backend | not V3 product data; never a source for V3 learner state |

This covers every V3 table created in the migration inventory, not just the main loop.
Legacy public inventory is bounded to repository/hardening evidence; no fresh hosted
catalog dump was performed and no complete public-schema certification is implied.

## Server authority map

Every row applies equally to active Flutter mobile and React web. Client caches,
UI guards and reducers are presentation only; React findings W01/W02, closed by
6B-1A, are recorded in [frontend authority/debt](FRONTEND_ARCHITECTURE.md), not sanctioned
server-state ownership. Neither client may independently grade or schedule.

| Authority | Establishment |
|---|---|
| identity | SupabaseJWTVerifier -> CurrentUser; JWT subject, not query user_id |
| language | supported learner choice persisted by learner service; execution resolves trusted session/content profile |
| Concept / LearningObject | content resolution + exact source chain; selector IDs are rechecked |
| activity selection / type | learning planner/product policy; review mapper selects supported execution |
| ReviewMode / provenance | review opportunity/policy + reserved SessionActivity provenance |
| expected answers / semantic target | trusted generation/validation/persistence and assessment context; excluded from execution DTO |
| score / correctness | deterministic assessor or strict semantic judgment plus server validation |
| Evidence | deterministic/semantic acceptance policies, not raw input or provider authority |
| mastery / skills | learner policy computes versioned targets |
| ReviewState / FSRS | review policy + FSRSAdapter computes versioned proposal |
| completion | backend counts AssessmentApplications/authoritative progress, never local answer submission |
| provider / model | settings read only in `bootstrap/wiring`; no request-level override |

## Authentication and permission boundaries

`get_current_user` requires a Bearer token and converts verifier errors to 401.
V3 learner routes use CurrentUser.id. 6B-1B removes the declared optional user_id
queries from language-preferences and GET/PUT language-profile: presence returns 422,
even matching/empty/repeated values. V3 VideoIngestRequest removes its unused user_id
and forbids extra fields; trusted ingestor authorization remains. Ownership is still
enforced in services/repositories because service-role database requests bypass RLS.

Verifier modes: JWKS RS256/ES256 with issuer/audience; HS256 configured secret; and
Auth-server /user with bounded HTTP timeout. Auth-server rebuilds subject/role/email
claims but does not preserve trusted app_metadata. Consequently its ingestor
authorization path fails closed; it is an auth-mode capability mismatch, not a bypass.
Privileged ingestion uses trusted app_metadata, never editable user_metadata.

Legacy caller-ID, fallback-user and unauthenticated mutation/AI routes were retired
(6B-1B) and then deleted with `features/*` (ADR-015). The numbered mutable Attempt
writer was retired (6B-1C); the sole Attempt writer is the immutable keyed RPC
([ADR-009](adr/009-immutable-attempt-submission.md)).

RLS/grants protect public and own-row direct access as recorded in 5L-1; pedagogical
writes/RPCs are service-only. Profiles/organizational collections have narrower existing
own-row write permissions. Avoid documenting all client writes as universally denied.
Official guidance confirms [service-role keys bypass RLS](https://supabase.com/docs/guides/database/secure-data);
therefore application authorization remains mandatory. Secrets stay server-side.

## Transaction map: what is actually atomic

| Operation | Current boundary / protection | Failure or concurrency gap | Target invariant |
|---|---|---|---|
| bounded video Practice creation | `start_or_resume_video_learning_session` RPC validates Library/readiness/selection and inserts session + activities atomically; partial active-session unique index and unique-conflict reuse | later lazy generation is separate; not entire end-to-end request transaction | retain existing RPC/IDs and owned proposal inputs |
| Review start/resume | `start_or_resume_review_session` RPC + partial unique active-session index; migration 034 lifecycle repair | materialization is a later boundary | one active owned session; no false empty/completed state |
| Review reservation | `reserve_review_materialization` atomically creates/reserves activity and optionally session with state-version/source checks; unique opportunity and race reuse | no LLM generation inside transaction; reserved failures persist | stable opportunity identity and distinct reserve/active/failed transitions |
| activity payload persistence | 6B-2D: validated source/expected-response checks, backend-only conditional RPC, canonical winner readback and immutable payload/identity trigger; existing SessionActivity UUID is identity | A09 CLOSED ONLY on authorized development sqlcckgdfxyrepqawahn: reviewed migration, distinct/same races, HTTP receipt-loss/process restart, Practice/Review recovery, security and cleanup passed; no other environment deployment inferred | first valid payload wins; loser returns winner, never candidate; no LLM in transaction; historical payloads unchanged; [dated proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/activity-materialization-live-report-v6b2d.md) |
| canonical Attempt submission/reconciliation | owned activity lock, history allocation, unique learner/submission UUID and insert-or-return in one invoker RPC; same raw JSONB required; no UPDATE | deployed and race-proven only on the development project (A02); materialization CAS is the separate A09 boundary | one immutable receipt per logical submission; 409 never mutates; only retry the stored original command |
| older V3 Attempt create | RETIRED in 6B-1C: HTTP handler, application create and mutable repository upsert removed | historical rows remain readable with null submission keys | no alternate runtime writer; no historical IDs/relationships renumbered |
| authoritative Assessment creation | existing assessment reuse; insert_authoritative_for_attempt uses unique constraint and race read-back | provider work/Attempt/application are separate commits; expensive calls may race | one authoritative judgment per Attempt, no provider call inside SQL transaction |
| application of Evidence effects | `apply_assessment_application` updates mastery, skills, ReviewState/Event and marker in one transaction | versions can conflict; caller reloads/recomputes with bounded retries | unique assessment_id and CAS targets; failure rolls back all effects |
| first eligible video-learning review state | `apply_first_video_learning_assessment` inserts verified initial NEW state then calls application RPC in same transaction | not arbitrary ReviewMode creation; existing-state conflict requires recomputation | first scheduling + mastery/skills/event/marker atomic |
| no-Evidence/no-review result | application can mark completion with empty targets; no fake event | Assessment existence alone is insufficient progress proof | application marker means durable effects processed, not necessarily learning gain |
| fallback mastery/review service paths | REMOVED in the M1 lean pass (2026-10-20): the no-application branch, `ReviewScheduler.apply` and the Python ReviewState/ReviewEvent writers are gone; the application store is a required dependency | none in Python; the application RPC is the only writer of these effects | every Assessment effect commits through `apply_assessment_application` or `apply_first_video_learning_assessment` |
| Library association | global Video prepare/dedup, then association + transcript work intent in one admission RPC (ADR-010) | Video creation precedes admission; safe shared content may remain on failure | preserve shared global content; association ownership/dedup distinct from delivery |
| preparation lifecycle | work-intent claim with token/epoch lease; fenced intermediate and terminal writes; expired claims recovered (ADR-011/012) | extraction/enrichment writes are incremental, not one transaction | recoverable incremental content under current-owner fencing |
| content persistence | sequential original/translated segments/romanizations and LO/enrichment updates, exact-span DB triggers | partial content can remain; retries must not duplicate identity | stable source/occurrence identities, truthful terminal readiness |
| learner language profile | service validates choices then repository writes | profile/preferences initialization is not one audited multi-table transaction | owned supported choices; review separate atomic onboarding need if future requirements demand |

No explicit long-held FOR UPDATE/advisory-lock protocol was found in the audited
application RPCs. They rely on unique constraints, atomic statements and optimistic
version predicates; writes acquire normal PostgreSQL row locks.
Do not call this pessimistic serialization or whole-request exactly-once execution.

The authoritative assessment route supplies AssessmentApplicationRepository today.
A persisted judgment with a missing marker remains retryable using the same Attempt.
The marker does not confer write authorization: Python rechecks owned identities,
and SQL verifies assessment/Attempt linkage before new effects. Reuse assumes the
trusted service caller already authorized the request.

Evidence:
[application RPC](../../backend/supabase/migrations/031_assessment_application_transaction.sql),
[video/session/first-state RPC](../../backend/supabase/migrations/20260924134746_video_learning_session_v6a7.sql),
[Review orchestration](../../backend/supabase/migrations/033_review_session_orchestration.sql),
[payload repository](../../backend/app/modules/learning/infrastructure/session_activities.py)
(the session assembler proof path was retired by Beta-0/A13).

## Async process boundary

Content background work (transcript ingestion, learning preparation) is delivered
through PostgreSQL work intents, at-least-once Celery publication, a Beat reconciler,
fenced token/epoch leases and bounded claim budgets. PostgreSQL is product truth;
task return values are not status. Clients receive no work-intent authority. Full
model and limits: [async reliability](ASYNC_RELIABILITY.md).

Product tasks (`modules/content/worker/tasks.py`): `deeplingo.process_prepared_video_v3`,
`deeplingo.prepare_video_learning_content`, `deeplingo.reconcile_content_work_intents`.
External source and AI calls stay outside database transactions.

## LLM boundary

LLMProvider.generate_structured is a generic Protocol; OpenAICompatibleLLMProvider
uses OpenAI SDK parsed Pydantic JSON schema, explicit model/base URL/key, bounded
timeout and SDK retries disabled. OpenRouter require_parameters is adapter-specific.
No automatic provider fallback is implemented. Config recognizes gemini/openrouter/
custom/vertex/fake (fake only in tests); it does not make OpenCode a runtime provider.
Transcript acquisition is a separate content source (ADR-016): the Gemini YouTube-URL
transcriber calls the native Gemini API through its own content-owned adapter, not
`LLMProvider`, and its output is stored as source content (`source='ai'`), never
learner state. Word meanings are to be grounded in dictionary senses (ADR-017).

Consumers: content extraction/enrichment, learning AI activity generation and
assessment semantic judgment. Deterministic video CLOZE/DICTATION do not require
LLM materialization. Review activities can require AI and exceed a client request
timeout despite bounded provider calls/retries.

Prompts and prompt versions live in each consuming module (content extraction/
enrichment, learning activity generation, assessment semantic judgment); transport is
the shared `platform/llm` adapter. Model choice and retry budgets are injected by
bootstrap wiring; application code reads no settings.

Canonical semantic schema: required verdict/score/confidence/rationale/evidence_alignment,
extra fields forbidden, existing verdict enum, finite score/confidence 0..1.
Local leakage/forbidden-authority checks, trusted semantic context and injection
separation remain authoritative. Threshold stays 0.7. Uncertain/low-confidence/
invalid output produces no Evidence; provider outage is not negative learner Evidence.
Free-tier/router availability and attributable model qualification are operational
debt, not grounds to change schema or grading policy.
No live provider gate was rerun in 6B-0.

## Speaking practice boundary (ADR-014)

Shadowing and JAM accept only selectors (Library item, transcript segment, signed JAM
ticket, curated topic ID) and raw 16 kHz mono PCM WAV. The backend rechecks Library
ownership, chooses the reference sentence, calls Azure pronunciation assessment and
the configured LLM for verbatim transcription/coaching, and returns bounded practice
feedback. It writes no Attempt, Assessment, Evidence, mastery, skill, ReviewState or
FSRS state and persists no audio or transcript; since M1 S4 a successful Shadowing assessment
adds one practice-log row saying only which sentence was shadowed (no score, band, audio or
transcript). JAM hints are learner-owned prepared
occurrences; model output is accepted only for offered item IDs and exact transcript
quotes. Provider outage or no-speech results are unavailable feedback, never learner
failure. Clients may render scores but never compute, submit or store them as state.

## M1 learning flow boundary

Accepted 2026-10-19 with the [M1 spec](../product/M1_VIDEO_SESSION_SPEC.md); implemented in
slices S1–S6 and the S7 pilot preparation (status in [STATUS](../product/STATUS.md)). Applies to the new video workspace and
Quick review only; sessions started under earlier policies finish under those policies.

- Quick review MCQ is the only M1 path that changes learner state: Attempt → deterministic
  Assessment → `recognition` Evidence → policy `quick_review_v1` → one atomic application
  carrying only `review_transition`. The `mastery` key is omitted from the RPC payload
  (JSON `null` is not SQL `NULL`); `skill_states` is empty.
- A question is issued as a review opportunity only for a due or not-yet-existing
  ReviewState and records `source_review_state_version`. A transition applies only if the
  ReviewState version at application time (re-checked after every CAS reload) equals it,
  or the state still does not exist for a new card; otherwise the Attempt is extra
  practice and never applies to the newer version.
- New-card creation for origin `quick_review` requires a forward-only migration widening
  the origin list of `v3.apply_first_video_learning_assessment` (S5 migration
  `20261019180000_quick_review_m1s5`).
- Quick review batch (S5): one practice session per learner and language
  (`goal.origin = 'quick_review'`, `session_policy_version = 'quick_review_v1'`) with up to 20
  pre-built MCQ activities grounded to a Concept and one real sentence: since S7b an occurrence of
  the word in one of the learner's own Library videos (current transcript, exact span), else an
  ExampleSentence; exactly one source per activity. A video sentence also records its transcript
  segment, and serving the question rechecks the whole occurrence -> segment chain. Quick review has its
  own `GET /learner/me/quick-review/sessions/{id}/next` (M1 lean pass): one read-only RPC
  (`v3.quick_review_next_snapshot`) returns the learner's own batch, its applied answers and the open
  question's trusted chain; the server checks them as before, serves the stored questions in order and
  never generates an activity or calls a model (a skip after that read is refused by the Attempt RPC); the
  Practice `next` refuses Quick review batches. Saved words are
  searched until the batch is full, and the preview counts only questions that can be built. The server builds every
  question from the dictionary sense (answer key, stored as the option index) and other words'
  senses (never the same headword), plus "Không nhớ" as option 3, graded as wrong;
  `v3.start_or_resume_quick_review_session` rechecks ownership, due state, versions, saved/known
  marks and payload shape in one transaction. The client sends only the chosen option index.
- Quick review completion (S7d): new items are saved words, then words the learner looked up and
  the server resolved to one dictionary sense (`v3.learner_looked_up_concepts`, 90 days; a lookup is
  not a save). Two forms: "choose the meaning in the sentence" (one source sentence) and "choose the
  meaning" (no sentence, only when the word has none); the batch RPC checks which form a payload is.
  With a non-English support language the answer is the dictionary sense in that language (the
  occurrence's meaning translated from its sense, else `v3.dictionary_sense_translations`, first
  writer wins) and wrong options are other words' meanings in the same language, never close to the
  answer or each other; a word without such a meaning is left out. "Bỏ mục này"
  (`v3.skip_quick_review_item`) records `v3.learner_quick_review_skips` and closes an unanswered
  question as `skipped`: no Attempt, Evidence, FSRS, mastery or known mark; the learner removes the
  skip from My Words, which also lists skipped words that were only looked up. A lookup or a save
  reuses the video's own Concept only when that Concept records the very dictionary sense chosen
  (its occurrence's meaning was translated from it); another sense of the same headword gets its
  own Concept. A question may carry a context (the learner's own Library item and the
  sentence's start, or the example's source) for "Xem ngữ cảnh"; it never carries the answer.
- The application RPC payload leaves out `mastery` and `review_transition` when the commit does
  not carry them (both are tested with `is not null` on JSON), for every flow.
- Workspace region questions, Dictation, Shadowing, companion turns and the practice log
  write no Attempt, Evidence, mastery, skill or ReviewState. Practice-log entries are marked
  `observed` (server-seen or server-recomputed) or `inferred` (model summary); Dictation
  results are recomputed by the server and client scores are ignored.
- Practice log (S4): `v3.learner_practice_events`, one row per client UUID (a retried request
  is stored once; a reused ID for another event is 409), owner-bound to the Library item by a
  composite foreign key, deleted with it or the profile, unread after 90 days (row policy and
  service reads), purged for the learner on the next write and for everyone by an hourly Beat job
  (S7b, `v3.purge_expired_learner_data`, also for companion memory), included in the data export
  while kept. Kinds: `dictation_checked` (counts and
  up to five missed words, never the typed answer; whether a hint was open is kept as
  client-reported), `shadowing_attempted` (the fact only), `word_lookup` (the server's text of the
  selected span), `region_question_answered` (S6: question ID, chosen option and whether the
  server found it right). S7 adds `region_opened` (a newly chosen part; choosing the same part
  again adds nothing), `companion_turn` (the turn number only; the only kind that may have no
  sentence) and `session_summarized` (the end-of-session summary). The companion reads at most five
  recent `observed` rows of the video per turn, of the four practice kinds only.
- End-of-session summary (S7): the server counts the current session (practice events of the video
  with no pause over 30 minutes since the last summary) from its own log and suggests the next
  part; the client sends only a UUID. The summary is stored as `session_summarized` and closes the
  session. Its `completed` flag (a tool used or three companion turns) is the pilot's
  "went all the way", not a score.
- LLM usage lines (S7) name the work they are spent on (`scope=region_preparation:<id>`,
  `companion:<Library item>`, `lookup:<Library item>`) and a UTC time, for cost per region and per
  session. They carry no learner ID, prompt, reply or learner text.
- Region questions (S6): global content of one prepared region (`v3.region_questions`, at most
  three, service role only), proposed by a model once per region and kept only if four distinct
  options, an answer index and an exact quote of one region sentence pass the validator and the
  fenced write `v3.write_claimed_region_questions` (current region claim; the quote must be inside
  the cited segment and the segment inside the region). The learner reads them without the answer
  key, sends the option index, and the server returns the key, quote and explanation. A question
  is resolved only through the learner's own Library item and current region.
- M1 selectors and prompts do not read ConceptMastery or LearnerSkillState. Since S7b no video
  conversation reads mastery (with or without a study part, including Flutter's video entry; only
  the order of offered words changes). A part that cannot be read is an error, never a silent
  switch to the start of the video. With a part chosen, the conversation needs that part, not the
  whole video's preparation.

## Flutter contract

Flutter owns presentation, navigation, local orchestration, input and media.
Backend owns pedagogy and durable progression. SupabaseSessionManager/ApiClient
establish JWT transport; onboarding persists supported languages.
ReviewBloc and LearningSessionBloc are separate orchestrators sharing
`features/shared/activity` renderers and ApiActivityAttemptRepository.
Only raw_response goes to canonical submission; assessment uses the returned receipt.
Safe feedback projection excludes expected answers, hidden rubric, Evidence targets,
raw diagnostics and FSRS internals. Content Concept views may expose learner-safe
meanings, not assessment authority.

OccurrenceText maps trusted codepoint spans to UTF-16 for rendering, never discovers
new occurrences. Media failures do not become learner failure Evidence.
Assessment receipt retry is safe. Before an Attempt POST the client durably stores the
principal-scoped submission UUID and raw response; after an ambiguous outcome or process
death it reconciles only that exact command ([ADR-009](adr/009-immutable-attempt-submission.md)).
Password-recovery deep links remain debt (O07).

See [API ownership](BACKEND_BOUNDARIES.md) for route-level controlled inputs.

## React web contract

React is a separate active presentation client with thin feature-owned API adapters,
Supabase Auth-only session transport and local Practice/Review reducers sharing raw
Attempt/Assessment APIs and renderers. FastAPI, not localStorage/session.user or
route guards, verifies identity and resource ownership. Browser configuration must
contain only publishable values, never service-role/provider/broker/DB secrets.

The same safe execution/feedback, trusted occurrence, uncertainty, same-receipt
assessment retry and server progression rules apply. TanStack caches are read
projections, not authority; they require identity/language isolation and disposal
across auth changes. 6B-1A closes W01 with disposable principal-bound learner cache,
request fencing and keyed workflow reset; public languages retains a separate cache.
It closes W02 by requiring explicit consistent server completion/counts, never null
activity or a provisional feedback increment. Local principal metadata is not sent
as API authority. No PostgreSQL ownership, backend or Flutter contract was changed.

See [frontend architecture](FRONTEND_ARCHITECTURE.md) for current/target/gap,
both clients' handwritten contract drift and classified web findings.

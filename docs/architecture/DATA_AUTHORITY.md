# Data authority and consistency boundaries

Status: 6B-0 repository audit plus 6B-1B authority closure, 2026-09-27.
No live database mutation/re-audit or schema/RPC change.
Ownership below is canonical policy; current adapters often access other owners directly.
Current deployed security evidence is historical
[5L-1 hardening](../runbooks/supabase-security-and-migration-ledger.md).
Do not substitute that history for a fresh production verification.

## Data ownership matrix

All unqualified application table names below are in schema `v3`.
Readers are backend modules; public/own-row Data API projections have separate grants.
Writers describes permitted authority and the current authoritative path, not unrestricted
SQL access. Service role is a technical capability, not the business owner.

| Data / table | Canonical owner | Readers | Writers | Authoritative mutation path |
|---|---|---|---|---|
| `auth.users`, verified principal | identity (Supabase owns auth persistence) | identity; modules receive CurrentUser | Supabase Auth | Auth sign-up/session verification; never arbitrary client user_id |
| `profiles` | learner; identity ID projection | learner, authorized profile API | learner init; own non-pedagogical profile fields under existing RLS | ProfileRepository/initialization; allowed display fields only |
| `user_language_preferences` | learner | learner/content/learning/review | learner application | validated JWT-owned language-profile/preference service; not direct pedagogical client mutation |
| `languages` | content reference catalog | all modules; public catalog | trusted maintenance/content authority | LanguageRepository/approved catalog migration |
| `romanization_systems` | content | content/learning | trusted maintenance | catalog migration; language-compatible provider integration |
| `channels` | content | content/clients | trusted ingestion/maintenance | ChannelRepository from source metadata |
| `videos` | content | content/learning/review/clients | content ingestion/preparation workers | VideoRepository global dedup, conditional processing/preparation claims and terminal updates |
| `video_transcripts` | content | content/learning/assessment/review | content ingestion | VideoTranscriptRepository; original/source language chain |
| `transcript_segments` | content | content/learning/assessment/review | content normalization/ingestion | TranscriptSegmentRepository; trusted immutable text once linked to LOs |
| `segment_translations` | content | content/learning/review | trusted ingestion | source-track mapping; translation remains separate from original occurrence |
| `segment_romanizations` | content | content/learning/review | trusted ingestion | validated system/language romanization adapter |
| `dictionary_entries` | content | content/resolution/enrichment | trusted resolver/reference maintenance | DictionaryEntryRepository, never learner mastery input |
| `concepts` | content | learner/learning/assessment/review/content | trusted resolution | ConceptRepository semantic-identity upsert with sense_key |
| `concept_dictionary_links` | content | content/enrichment | trusted resolution | resolver/repository links canonical reference and sense |
| `learning_objects` | content | learning/assessment/review/content | grounded resolver + enrichment | exact-span resolution/upsert and per-language prepared enrichment; trigger validates occurrence |
| `learner_videos` (Library association) | content | own Library/playback/learning | JWT-owned Library application | LearnerVideoRepository upsert unique user/video; no ownership transfer from client |
| `saved_concepts` | content (learner organization) | own organization projections | own organizational writes permitted by existing RLS | explicit own Concept save; not mastery or ReviewState |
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
| legacy `public.videos/channels/subtitles/vocabulary_master` and content views | content compatibility only | legacy/public projections | restricted server/worker authority | 6B-1B keeps 15 content GETs, removes eight mutation/AI handlers; old repositories/worker are not a parallel canonical model |
| legacy `public.user_library/saved_words/word_groups/word_group_members` | historical content compatibility only | historical own projections | no mounted legacy HTTP writer after 6B-1B | caller-ID Library/Vocabulary/Dictionary HTTP paths retired; schemas/unmounted repositories retained without new authority |
| legacy `public.flashcards/flashcard_reviews` | historical review compatibility only | historical projections | no mounted legacy rating writer after 6B-1B | direct Vocabulary FSRS/rating method removed; canonical V3 ReviewState/Event path unchanged |
| legacy `public.language_config` | content reference compatibility | legacy content projections | service maintenance | approved catalog maintenance, not learner language authority |
| legacy `public.user_language_preferences/user_vocabulary_progress` | learner compatibility only | legacy own projections | restricted server authority | legacy projection paths, not canonical V3 preferences/mastery |
| legacy `public.learning_activities` | learning compatibility only | legacy own projections | restricted server authority | legacy activity path, not canonical SessionActivity/Evidence |
| legacy `public.mv_video_stats`, other views | content read projection | public/legacy | service maintenance only | maintenance RPC; not learner-state source of truth |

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
| provider / model | Settings and bootstrap/router factories; no request-level override |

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

6B-1B removes the legacy Library fallback `test-user-123`, Vocabulary query identity,
personalized Dictionary and Shadowing handlers, plus all eight content mutation/AI
handlers. The first four routers are empty and unmounted, preventing alternate
mounts from restoring them. No unsafe HTTP compatibility is kept. This closes A01/A03
at the application surface, not hosted grants, public-read privacy or production
deployment certification. See [inventory and proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/legacy-authority-surface-v6b1b.md).
At the 6B-1B checkpoint A02/A10 were unchanged. 6B-1C retires the mutable application writer and implements durable reconciliation. [Dated live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) records the authorized development migration, actual PostgreSQL races, unchanged graded effects and real Android-native process restart. A02 and Android 6A-8 are CLOSED. [6B-1C-R](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) passes the real React whole-browser process-stop gate and closes A10 on development. No authority schema/grading/FSRS policy was weakened or other-environment deployment certified.

RLS/grants protect public and own-row direct access as recorded in 5L-1; pedagogical
writes/RPCs are service-only. Profiles/organizational collections have narrower existing
own-row write permissions. Avoid documenting all client writes as universally denied.
Official guidance confirms [service-role keys bypass RLS](https://supabase.com/docs/guides/database/secure-data);
therefore application authorization remains mandatory. Secrets stay server-side.

## Transaction map: what is actually atomic

| Operation | Current boundary / protection | Failure or concurrency gap | Target invariant |
|---|---|---|---|
| bounded video Practice creation | `start_or_resume_video_learning_session` RPC validates Library/readiness/selection and inserts session + activities atomically; partial active-session unique index and unique-conflict reuse | later lazy generation is separate; not entire end-to-end request transaction | retain existing RPC/IDs and owned proposal inputs |
| old planner assembly | SessionAssembler inserts session then bulk activities through REST; attempts session deletion on failure/count mismatch | no cross-call atomicity or request idempotency; compensation may fail | explicit atomic session+activities persistence when separately authorized |
| Review start/resume | `start_or_resume_review_session` RPC + partial unique active-session index; migration 034 lifecycle repair | materialization is a later boundary | one active owned session; no false empty/completed state |
| Review reservation | `reserve_review_materialization` atomically creates/reserves activity and optionally session with state-version/source checks; unique opportunity and race reuse | no LLM generation inside transaction; reserved failures persist | stable opportunity identity and distinct reserve/active/failed transitions |
| activity payload persistence | 6B-2D: validated source/expected-response checks, backend-only conditional RPC, canonical winner readback and immutable payload/identity trigger; existing SessionActivity UUID is identity | A09 CLOSED ONLY on authorized development sqlcckgdfxyrepqawahn: reviewed migration, distinct/same races, HTTP receipt-loss/process restart, Practice/Review recovery, security and cleanup passed; no other environment deployment inferred | first valid payload wins; loser returns winner, never candidate; no LLM in transaction; historical payloads unchanged; [dated proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/activity-materialization-live-report-v6b2d.md) |
| canonical Attempt submission/reconciliation | owned activity lock, history allocation, unique learner/submission UUID and insert-or-return in one invoker RPC; same raw JSONB required; no UPDATE | migration is not deployed; real PostgreSQL races not certified; activity materialization CAS A09 remains separate | one immutable receipt per logical submission; 409 never mutates; only retry the stored original command |
| older V3 Attempt create | RETIRED in 6B-1C: HTTP handler, application create and mutable repository upsert removed | historical rows remain readable with null submission keys | no alternate runtime writer; no historical IDs/relationships renumbered |
| authoritative Assessment creation | existing assessment reuse; insert_authoritative_for_attempt uses unique constraint and race read-back | provider work/Attempt/application are separate commits; expensive calls may race | one authoritative judgment per Attempt, no provider call inside SQL transaction |
| application of Evidence effects | `apply_assessment_application` updates mastery, skills, ReviewState/Event and marker in one transaction | versions can conflict; caller reloads/recomputes with bounded retries | unique assessment_id and CAS targets; failure rolls back all effects |
| first eligible video-learning review state | `apply_first_video_learning_assessment` inserts verified initial NEW state then calls application RPC in same transaction | not arbitrary ReviewMode creation; existing-state conflict requires recomputation | first scheduling + mastery/skills/event/marker atomic |
| no-Evidence/no-review result | application can mark completion with empty targets; no fake event | Assessment existence alone is insufficient progress proof | application marker means durable effects processed, not necessarily learning gain |
| fallback mastery/review service paths | optional no-application repo branch writes sequentially; ReviewScheduler.apply writes state then event | non-atomic partial effects remain possible if wiring uses fallback | production application repo required; migrate/remove unsafe fallback deliberately |
| Library association | global Video prepare/dedup then unique user/video association upsert | video creation + association + publish not one transaction; safe shared content may remain on failure | preserve shared global content; association ownership/dedup distinct from delivery |
| preparation lifecycle | conditional pending/not_started -> processing and processing -> terminal updates | no worker lease/token; crash can strand processing; all extraction/enrichment writes not one transaction | recoverable incremental content; later lease/outbox design |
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

6B-2C development-qualified ownership uses a server-generated token/epoch and DB-clock
lease, with claim verification in the same transaction as every async mutable
effect and terminal result. Expiry recovery keeps the original intent/generation.
Deployed ONLY on authorized development sqlcckgdfxyrepqawahn:
[exact live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-report-v6b2c.md).
B2-02 CLOSED on real PostgreSQL/Redis/process qualification, not staging/production
or an always-running recovery-topology guarantee.

The flow below is the **pre-6B-2B historical audited baseline**. In 6B-2B,
6B-2B adds a server-owned PostgreSQL Content work intent in the same
transaction as Library admission and an atomic transcript-to-preparation
handoff. Celery carries the intent ID; a bounded scheduled reconciler
republishes due work after broker loss. The migration and real
Beat/Redis/worker recovery gates passed on authorized development
`sqlcckgdfxyrepqawahn` (2026-09-30); no deployment elsewhere is implied. See
[6B-2B implementation/runbook](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-v6b2b.md)
and the [async reliability record](ASYNC_RELIABILITY.md). No client receives
work-intent authority. Worker death after claim was B2-02 at that checkpoint;
the separately authorized 6B-2C development proof above closes it there.

```text
FastAPI content application -> PostgreSQL Video/Library writes
    -> Celery dispatcher -> Redis broker -> separate Celery worker
        -> PostgreSQL conditional claim
        -> source/transcript processing -> persisted watch readiness
        -> Redis dispatch learning preparation
            -> claimed extraction/resolution/enrichment -> PostgreSQL terminal state
```

Product tasks:

- `deeplingo.process_prepared_video_v3`: global Video ID, conditional pending claim,
  bounded retry max 3 for retryable ContentIngestionError; reset failed state before retry.
- `deeplingo.prepare_video_learning_content`: global Video ID, conditional learning
  claim, existing extraction/resolution/enrichment; max 2 retries after failed reset.

Both use the default Celery queue today. Config uses JSON serialization, UTC,
1800s hard/1500s soft task limits. No result backend is configured; returned dicts
are not product status. No durable lease/outbox/reconciler or queue isolation was found.
No task_acks_late/autoretry/reject-on-worker-lost policy is configured in the core file;
do not infer recovery guarantees from max_retries alone.

Legacy tasks also registered in video_processor: process_video_async,
process_video_v3_async, analyze_subtitle_ondemand, prewarm_video_analysis,
sync_channel_videos_task. Content owns them as compatibility infrastructure;
they are not evidence that new pedagogical modalities are supported.

DB commit and broker publish are separate. Caught publish errors mark safe retryable
failure, but a process crash between commit and publish can leave pending/not_started
without delivery. Worker death after claim can strand processing; duplicate delivery
then returns not_claimed. Retry resets do not solve arbitrary death.
A later 6B-2 task should design delivery/reconciliation, leases and idempotency;
none is implemented here. Keep external calls outside transactions.

## LLM boundary

LLMProvider.generate_structured is a generic Protocol; OpenAICompatibleLLMProvider
uses OpenAI SDK parsed Pydantic JSON schema, explicit model/base URL/key, bounded
timeout and SDK retries disabled. OpenRouter require_parameters is adapter-specific.
No automatic provider fallback is implemented. Config recognizes gemini/openrouter/
custom/fake (fake only in tests); it does not make OpenCode a runtime provider.

Consumers: content extraction/enrichment, learning AI activity generation and
assessment semantic judgment. Deterministic video CLOZE/DICTATION do not require
LLM materialization. Review activities can require AI and exceed a client request
timeout despite bounded provider calls/retries.

Prompts/versions currently live in shared services/ai/prompts.py. Target ownership:
content prompts in content, generation in learning, judgment in assessment;
transport stays reusable infrastructure. Settings and provider-module imports in
domain services are actual leaks, even though a Protocol is injected.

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
FSRS state and persists no audio or transcript. JAM hints are learner-owned prepared
occurrences; model output is accepted only for offered item IDs and exact transcript
quotes. Provider outage or no-speech results are unavailable feedback, never learner
failure. Clients may render scores but never compute, submit or store them as state.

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
Assessment receipt retry is safe; ambiguous Attempt submission is not auto-retried.
LearningSessionBloc's same-process guard does not survive process death as a
durable backend reconciliation protocol. Recovery/deep-link limitations remain debt.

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

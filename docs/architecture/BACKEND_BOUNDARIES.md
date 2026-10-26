# Backend bounded modules and dependency rules

Package structure and dependency rules for `backend/app`, governed by
[ADR-015](adr/015-backend-module-structure.md). All rules below are machine-checked by
`backend/.importlinter` through `tests/architecture/test_import_boundaries.py`; a broken
contract is a failing test. Paths are relative to `backend/app`.

## Package map

| Package | Holds |
|---|---|
| `main.py` | ASGI entry (`app = create_app()`) |
| `bootstrap/api.py`, `bootstrap/worker.py` | HTTP app factory; Celery `-A` entrypoint (task imports, beat, process hooks) |
| `bootstrap/wiring/<module>.py` | the only place concrete repositories/adapters/services are constructed |
| `platform/` | config, logging, Supabase clients, Celery app, persistence base, rate limiting, LLM port + OpenAI-compatible transport |
| `kernel/` | `ActivityType` only (shared vocabulary; ADR-015 2a) |
| `modules/identity` | principal, token verifier port, JWT verifier, auth dependencies, `/me` |
| `modules/content` | catalog, Concepts/occurrences, ingestion, extraction/resolution/enrichment/preparation, Library, playback, transcript sources (YouTube captions or Gemini YouTube-URL transcription + YouTube Data API), dictionary provider, Celery tasks (`worker/`) |
| `modules/learner` | profiles/preferences, ConceptMastery, skill state, relevance, skill mapping and mastery/skill target computation |
| `modules/assessment` | Attempts, grading (deterministic/semantic), Evidence policy, atomic evidence application |
| `modules/learning` | sessions/activities, planner, activity generation/validation/persistence/execution, video learning, speaking practice |
| `modules/review` | review states/events, eligibility/scoring/selection, context/mapping/materialization, FSRS scheduling |

Each module: `contracts.py` (public surface), `domain/`, `application/` (use cases,
`ports.py`), `infrastructure/`, `api/`, optional `worker/`. Tests live in
`backend/tests/<module>/`, operational scripts in `backend/scripts/<module>/`.

## Rules

1. **Privacy.** Another module is imported only through its `contracts.py`. Exception
   by design: other modules' API layers may import `modules/identity/api/dependencies.py`
   (FastAPI authentication dependencies).
2. **Thin contracts.** `contracts.py` re-exports published domain values, enums, errors
   and pure functions; never repositories, adapters or concrete services.
3. **Ports.** Cross-module behavior/data goes through consumer-owned
   `application/ports.py` Protocols listing only the methods used, wired in
   `bootstrap/wiring/<module>.py`. Never pass a concrete repository across modules by type.
4. **Layers.** `api | worker | infrastructure` -> `application` -> `domain`. Entry
   points reach infrastructure only through `bootstrap.wiring`.
5. **Domain purity.** Standard library, pydantic, own module and other modules'
   contracts only; no FastAPI, Supabase, httpx/requests, OpenAI, Celery, Redis, fsrs,
   JWT, Google or YouTube SDKs, `app.platform` or `app.bootstrap`.
6. **Application purity.** No frameworks, vendor SDKs, settings, Supabase client or
   composition; collaborators and configuration values arrive through constructors.
7. **Value DAG.** `domain` and `contracts` import only modules below them:
   `identity`/`kernel` -> `content` -> `learner` -> `assessment` -> `learning` ->
   `review`. Back-edges are `TYPE_CHECKING` annotations or ports.
8. **Persistence.** Each repository lives in the module that owns its table. SQL RPCs
   are the authoritative boundary for atomicity, uniqueness, CAS, idempotency,
   fencing and multi-table commits. Grading, Evidence and FSRS math never move into SQL.
9. **No shims.** Moves are hard cuts with every importer, test and script rewritten.
10. **Server authority.** Learner clients submit learner-owned input only. They never
    control expected answers, canonical activity payloads, grading truth, Evidence,
    mastery, skills, review scheduling, FSRS state or provenance. A learner-mounted
    route exists only for a real product caller, must not accept server-authority
    fields, and proof/diagnostic plumbing is never learner-mounted.

## Module responsibilities

| Module | Owns | Key application services | Tables (own repositories) |
|---|---|---|---|
| identity | verified principal, authorization primitives | `TokenVerifier` port; FastAPI auth dependencies (`get_current_user`, `require_self_scoped_user`) | none (Supabase Auth) |
| content | reference catalog, Concept semantic identity, exact occurrences, Library, preparation, playback | `ContentIngestionService`, `CandidateResolutionService`, `LearningObjectEnrichmentService`, `LearningContentPreparationService`, `LearnerLibraryService`, `LibraryOccurrenceService` (trusted Library sentences for Quick review), `VideoPlaybackService`, `VideoWorkspaceService`, `ConceptInteractionService`, `LanguageCatalogService` | languages, channels, videos, video_transcripts, transcript_segments, segment_translations, romanization_systems, segment_romanizations, dictionary_entries, concepts, concept_dictionary_links, learning_objects, learner_videos, learner_video_workspaces, saved_concepts, learner_new_video_imports, example_sentences, corpus_sentences, video_work_intents (+ playback/claim views) |
| learner | language profile/preferences, ConceptMastery, skill states, relevance, target computation | `LearnerModelService`, `LearnerRelevanceService`; pure `targets.py`, `skill_mapping.py` | profiles, user_language_preferences, concept_mastery, learner_skill_states, learner_companion_*, learner_known_concepts |
| assessment | Attempts, deterministic/semantic grading, Evidence policy, application coordination | `ActivityAttemptService`, `DeterministicAssessmentService`, `SemanticAssessmentService`, `MasteryEvidenceService` | attempts, assessments, assessment_applications |
| learning | sessions/activities, planner, activity pipeline, video Practice, speaking practice | `PlannerService`, `ActivityContextService` (owner-checked trusted context; no generator), `ActivityGenerationService`, `ActivityValidationService`, `ActivityPersistenceService`, `ExecutionDeliveryService`, `VideoLearningSessionService`, `QuickReviewService`, `ShadowingPracticeService`, `JamPracticeService` | learning_sessions, session_activities |
| review | due selection, context/mapping/provenance, materialization, scheduling | `ReviewCandidateService`, eligibility/scoring/selection, `ReviewContextResolver`, `ReviewActivityMapper`, `ReviewActivityMaterializationService`, `ReviewSessionOrchestrationService`, `ReviewScheduler` | review_states, review_events, review_materializations |

Do not split Library, LLM or FSRS into standalone business modules. Review sessions
reuse learning's session/activity identities; review owns review-specific goal,
reservation and scheduling policy.

## Cross-module interactions

| Consumer -> provider | How |
|---|---|
| Learning -> Content | reader ports for Concepts, LearningObjects, segments, transcripts, videos, translations, romanizations; content values from `content.contracts` |
| Learning -> Learner | preference/mastery/skill reader ports; `LearnerRelevanceScorer` pure function via `learner.contracts` |
| Learning -> Assessment | `resolve_activity_policy` / `ActivityEvidencePolicy` values via `assessment.contracts` |
| Assessment -> Learning/Content | session/activity/LO/segment/Concept reader ports and the `ActivityExecutionPort` |
| Assessment -> Learner | pure target functions (`compute_mastery_target`, `EvidenceSkillMapper`, ...) via `learner.contracts`; mastery/skill reads for the targets of the one atomic application |
| Assessment -> Review | `ReviewSchedulingPort`; review values (`ReviewUpdatePolicy`, `ReviewEvent`, ...) via `review.contracts` |
| Review -> Content/Learner | reader ports for content context, mastery, skills, preferences |
| Review -> Learning | generation/validation/persistence/execution ports; learning values via `learning.contracts` |
| Review -> Assessment | Attempt/Assessment/application reader ports to establish completion |
| All API layers -> Identity | `identity.api.dependencies`; principal value via `identity.contracts` |
| Assessment commit -> many tables | one service-role atomic RPC (`apply_assessment_application`), owned by assessment |

Assessment and Review interact both ways at the use-case level (Assessment needs
review proposals; Review needs assessment completion); ports wired in bootstrap keep
imports acyclic. Commit coordination has a single owner: assessment. No internal event
bus exists; Celery tasks are processing commands, not inter-module events.

## API ownership

Base path `/api/v1/v3`. Selector IDs are always re-authorized against the verified
principal. Both clients consume learner-safe contracts; see
[frontend architecture](FRONTEND_ARCHITECTURE.md) for the consumed subset.
S = server-authoritative values; L = learner-controlled inputs; F = forbidden client authority.

| Routes | Owner (router) | Auth | S | L | F |
|---|---|---|---|---|---|
| `GET /languages` | content (`api/languages.py`) | public | supported catalog | none | invented languages |
| `GET/PUT /learner/me/language-profile` (`user_id` query rejected, 422), `/learner/me/profile`, `POST /learner/me/initialize` | learner | JWT | own identity, supported choices | validated language choices | proficiency/mastery authority |
| `GET /learner/me/skills` | learner | JWT | Evidence-derived projections | selectors/filter | scores, confidence, targets |
| `POST/GET /learner/me/library/videos`, `GET .../{id}`, `POST .../{id}/retry`, `POST .../{id}/learning/retry` | content (`api/library.py`) | JWT | association owner, status, dedup, work intent | YouTube URL, owned item, explicit retry | global content/readiness/Concept targets |
| `GET .../{id}/playback`, `.../{id}/transcript`, `.../{id}/learning-objects/{lo}/concept` | content (`api/playback.py`) | JWT + association | source chain, exact occurrence, bound support language | selectors | invented spans/meanings/sense identity |
| `GET /learner/me/continue-learning` (M2.2) | content (`api/playback.py`) | JWT; workspace rows of the caller only, each rechecked as an owned, ready Library video | the latest of 5 recent workspaces with a saved position or region; the region only if it matches the current transcript; read-only | none | item choice, position, region, writes of any kind |
| `POST .../{id}/lookup` | content (`api/playback.py`) | JWT + association; segment must belong to the video; 120 lookups/hour per learner | server-derived text of the selected span, longest dictionary unit, `word_lookup_sense_v1` choice among offered `sense_id`s (ADR-017), read-only | segment selector + code-point span | free text, invented senses, writes of any kind |
| `GET/POST /me/words`, `DELETE /me/words/{concept_id}` | learner (`api/routes.py`), Concept resolution in content (`WordConceptService`) | JWT; lookup re-grounded in an owned segment, occurrence must be in an owned video, dictionary language must be learned | Concept (dictionary sense or the video's prepared Concept), saved/known list, mastery and next review (read) | source + selectors (span and offered `sense_id`, entry + sense, or occurrence) | `concept_id`, `list`/`known`, user IDs, mastery or review values |
| `GET /me/dictionary/search` | content (`api/playback.py`) | JWT; shares the lookup rate limit | dictionary entries and senses, read-only | language + query text | writes of any kind |
| `POST /learner/me/words/{concept_id}/practice` | learning (`api/routes.py`) | JWT + the learner saved the word; the example belongs to it | one deterministic "choose the meaning" activity on an ExampleSentence; answer key is the dictionary sense (ADR-020 section 7) | none | options, answer, example choice |
| `POST .../{id}/known-checks` | learning (`api/routes.py`) | JWT + association; prepared, executable occurrence of that video | cloze (+ dictation) known-check session; `known` decided by `v3.mark_concept_known` from applied Assessments (ADR-020) | `learning_object_id` | known claims, scores, activity choice |
| `POST .../{id}/learning-sessions`, `GET /learner/me/video-learning-sessions/{id}/next` (video Practice, known checks, example practice; not Quick review) | learning (`api/routes.py`) | JWT + resource chain | selection, expected answers, progression | owned selectors | score, type/Concept selection, completion |
| `GET /learner/me/session-activities/{id}/execute` | learning | JWT | owned server-materialized payload | selector | hidden expected answers |
| `POST /learner/me/session-activities/{id}/attempts` | assessment (`api/routes.py`) | JWT + execution ownership | JWT user, owned target, history number | `submission_id` UUID, `raw_response`, non-authoritative timing | same key/payload returns original receipt; mismatch 409; persistence failure 503 |
| `POST /learner/me/attempts/{id}/assess` | assessment | JWT + Attempt/session chain | grading, Evidence, targets, provider | Attempt selector | scores, expected response, Evidence, state targets |
| `GET /learner/me/review-queue`, `POST /learner/me/review-sessions`, `GET .../review-sessions/{id}`, `.../{id}/next` | review (`api/routes.py`) | JWT | due eligibility, mode/context/provenance/completion | `max_items`, selectors | review state/version/rating/FSRS/completion |
| `POST .../{id}/shadowing/assessments`, `/learner/me/speaking/jam/{topics,sessions,live,report}` | learning (`api/speaking.py`, ADR-014) | JWT + Library/segment chain or signed JAM ticket | server-chosen reference, provider result, grounded LLM output | selectors + raw WAV | scores, Evidence, mastery, review effects, client-supplied topic/hint text |
| `GET .../{id}/region-questions`, `POST .../{id}/region-questions/{question_id}/answer` | learning (`api/region_questions.py`, M1 S6; questions read from content through a wiring adapter) | JWT + Library/video/current transcript/current region chain; client UUID for idempotency | questions without answer keys; server check of the chosen option, key, quote and explanation after answering | the chosen option index | scores, Evidence, mastery, review effects, answer keys before answering, client-reported correctness |
| `POST .../{id}/session-summary` | learning (`api/practice_log.py`, M1 S7) | JWT + Library/video/current region chain; client UUID for idempotency | counts of this session rebuilt from the server's practice log, next part | an event UUID | client counts, scores, completion, Evidence, mastery, review effects |
| `POST .../{id}/practice-events/{dictation,lookup}` | learning (`api/practice_log.py`, M1 S4) | JWT + Library/video/current-original-segment chain; client UUID for idempotency | server re-check of the Dictation answer against the transcript, server text of a lookup span | selectors, raw Dictation answer, client-reported hint flag | scores, Evidence, mastery, review effects, stored raw answers |
| `POST /learner/me/quick-review/sessions/{session_id}/activities/{activity_id}/skip`, `GET /learner/me/quick-review/skips`, `DELETE /learner/me/quick-review/skips/{concept_id}` | learning (`api/routes.py`, M1 S7d) | JWT; the skip RPC rechecks that the session is the learner's Quick review and the question is in it; a restore deletes only the learner's own row | the skipped word and whether the question closed; the learner's skipped words | selectors only | answers, scores, FSRS or known changes, other learners' rows |
| `GET /learner/me/quick-review`, `POST /learner/me/quick-review/sessions`, `GET /learner/me/quick-review/sessions/{session_id}/next` | learning (`api/routes.py`, M1 S5; own `next` since the M1 lean pass) | JWT; due states, saved/known marks and versions rechecked in the start RPC; `next` serves only the learner's own `quick_review_v1` batch | server-built batch of deterministic MCQ (dictionary answer key, ExampleSentence), counts; `next` reads the batch, its applied answers and the open question's trusted chain in one RPC (`v3.quick_review_next_snapshot`, read only), checks them as before and never generates or calls a model; answers go through the existing attempt/assessment routes under policy `quick_review_v1` | nothing (start), the chosen option index (attempt) | scores, ratings, review targets, mastery, client-chosen words |
| `POST /learner/me/companion/{sessions,turns,finish}` | learning (`api/speaking.py`, ADR-018) | JWT + Library ownership rechecked per turn, signed learner-bound companion ticket | server-built context (video or the learner's study region, due Concepts or recent items), recent observed practice of the video, validated `companion-turn-v3` output (optional practice suggestion on an offered region line), synthesised reply audio | entry point + selectors, signed ticket, raw WAV | scores, Evidence, mastery, review effects, client text in prompts, provider keys |
| `GET/DELETE /learner/me/companion/memory[/{id}]`, `PUT .../memory/settings` | learner (`api/routes.py`, ADR-018) | JWT; every query filtered by CurrentUser.id | the learner's own notes and consent | consent boolean, note ID selector | other learners' notes, scores, mastery, review effects |
| `GET /`, `GET /health` | bootstrap | public | process facts | none | not a DB/broker/provider readiness check |

Retired and not mounted (404): `/learner/me/planner/*`, `/learner/me/relevance/*`,
`/learner/me/review-candidates/*`, activity generate/validate/persist proof routes,
numbered `/learner/me/attempts` create, and all non-V3 legacy routes.
Removed in the M1 lean pass (D3, 2026-10-20; no client, script, runbook or CI caller): `/me`,
`/profile`, `/language-preferences`, `GET /learner/me`, `GET /learner/me/preferences`,
`PUT /learner/me/preferences/{code}`, `/learner/me/concepts/{id}/mastery`, `/learner/me/review-states/{id}`,
and the content operator routes `/videos/ingest`, `/videos/{id}`, `/videos/{id}/transcripts`,
`/transcripts/{id}/segments`, `/extraction/candidates`, `/extraction/resolve`, `/learning-objects/{id}/enrich`.
`/learner/me/profile` stays: `scripts/review/smoke_semantic_review.py` calls it.

For persistence and failure semantics see [data authority](DATA_AUTHORITY.md); for
open items see the [debt register](DEBT_REGISTER.md).

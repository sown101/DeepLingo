# Backend bounded modules and dependency rules

6B-2D development-qualified consistency implementation (2026-10-01): Learning consumes the narrow
`ActivityMaterializationPort`; its SessionActivity repository implements final-write
CAS and canonical winner readback. Practice and Review reuse the same persistence
service; Review retains its opportunity reservation and heals committed-but-not-yet-
activated payloads without another provider call. No asynchronous work boundary,
module extraction or frontend contract changed. Reviewed migration and hosted
PostgreSQL/HTTP/process/security/Practice/Review/cleanup gates passed ONLY on
authorized development sqlcckgdfxyrepqawahn. **A09 CLOSED**; B2-01/B2-02 remain
development-qualified CLOSED. Other environments are not certified.
See [dated live report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/activity-materialization-live-report-v6b2d.md).

Status: target ownership accepted for 6B-0; 6B-1B legacy authority closure recorded.
Package structure is governed by [ADR-015](adr/015-backend-module-structure.md)
(2026-10-05/06), which supersedes the Beta-0 structural rules; all six modules are
migrated. Service names in the ownership tables below are the module's application
or domain files (for example `review_context` is `modules/review/application/context.py`).

## Package map (`backend/app`)

| Package | Holds |
|---|---|
| `main.py` | ASGI entry (`app = create_app()`) |
| `bootstrap/api.py`, `bootstrap/worker.py` | HTTP app factory; Celery `-A` entrypoint (task imports, beat, process hooks) |
| `bootstrap/wiring/<module>.py` | the only place concrete repositories/adapters/services are constructed |
| `platform/` | config, logging, Supabase clients, Celery app, persistence base, rate limiting, LLM port + OpenAI-compatible transport |
| `kernel/` | `ActivityType` only (shared vocabulary; ADR-015 2a) |
| `modules/identity` | principal, token verifier port, JWT verifier, auth dependencies, `/me` |
| `modules/content` | catalog, Concepts/occurrences, ingestion, extraction/resolution/enrichment/preparation, Library, playback, YouTube adapters, Celery tasks (`worker/`) |
| `modules/learner` | profiles/preferences, ConceptMastery, skill state, relevance, skill mapping and mastery/skill target computation |
| `modules/assessment` | Attempts, grading (deterministic/semantic), Evidence policy, atomic evidence application |
| `modules/learning` | sessions/activities, planner, activity generation/validation/persistence/execution, video learning, speaking practice |
| `modules/review` | review states/events, eligibility/scoring/selection, context/mapping/materialization, FSRS scheduling |

Each module: `contracts.py` (public surface), `domain/`, `application/` (use cases,
`ports.py`), `infrastructure/`, `api/`, optional `worker/`.

## Backend architecture contract (ADR-015, enforced by import-linter)

Direction: monorepo; modular-monolith deployment; business modules
`identity`, `content`, `learning`, `assessment`, `learner`, `review` under
`app/modules/<module>/` with `contracts.py`, `domain/`, `application/`,
`infrastructure/`, `api/` (and `worker/` where needed); technical capabilities in
`app/platform/`; one composition root in `app/bootstrap/`. The rules are machine
checked by `backend/.importlinter` through `tests/architecture/test_import_boundaries.py`.

1. **Privacy.** Another module is imported only through its `contracts.py`.
   Exception by design: other modules' API layers may import
   `modules/identity/api/dependencies.py` (FastAPI authentication dependencies).
2. **Ports.** Cross-module behavior/data goes through consumer-owned
   `application/ports.py` Protocols wired in `bootstrap/wiring/<module>.py`.
3. **Layers.** `api | worker | infrastructure` → `application` → `domain`.
   Entry points reach infrastructure only through `bootstrap.wiring`.
4. **Domain.** Standard library, pydantic and module contracts only — no
   FastAPI, Supabase, httpx, OpenAI, Celery, Redis, fsrs, JWT, Google SDKs,
   `app.platform` or `app.bootstrap`.
5. **Application.** No frameworks, vendor SDKs, settings, Supabase client or
   composition; collaborators arrive through constructors.
6. **Persistence.** Each repository lives in the module that owns its table.
   SQL RPCs remain the authoritative boundary for atomicity, uniqueness, CAS,
   idempotency, fencing and multi-table authority commits. Grading, Evidence and
   FSRS math never move into SQL.
7. **No shims.** Moves are hard cuts; legacy `features/*`, `video_processor`,
   Neo4j and legacy AI analyzers are deleted (ADR-015 step 1).
8. **Server authority.** Ordinary learner clients submit learner-owned input
   only. They never control expected answers, canonical activity payloads,
   grading truth, Evidence, mastery, skill updates, review scheduling, FSRS
   state or server provenance. A learner-mounted route exists only for a real
   Product V1 caller or explicit product need, must not accept server-authority
   fields, and proof/diagnostic plumbing is never learner-mounted.

## Module validation

The six modules fit existing policy/service boundaries without adding runtime systems.
Identity is small but security-critical. Content includes Library: associations authorize
access to global video/occurrence content and do not own mastery or scheduling.
Learning owns reusable execution/session machinery. Assessment owns evaluation and
application coordination. Learner owns learning projections. Review owns due
opportunities, provenance and scheduling, not generic exercise generation.
Do not split Library, LLM or FSRS into standalone business modules.

## Current service and repository ownership

| Canonical owner | Current policy / application code | Concrete repository/adapters currently used |
|---|---|---|
| identity | `modules/identity/` (principal, TokenVerifier port, api dependencies) | SupabaseJWTVerifier (`infrastructure/jwt_verifier.py`), PyJWKClient/httpx JWT verification; no auth.users repository |
| content | `content_ingestion`, `knowledge_resolution`, `occurrence_spans`, `learning_object_enrichment`, `prepared_concept_context`, `learning_content_preparation`, `learner_library`, `video_playback`, `concept_interaction`; AI candidate extraction | channels, videos, video_transcripts, transcript_segments, segment_translations, romanization_systems, segment_romanizations, languages, dictionary_entries, concepts, concept_dictionary_links, learning_objects, learner_videos, playback_transcripts; source/normalizer/dispatch/enrichment adapters |
| learning | `planner`, `candidate_generation/eligibility/scoring/selection`, `session_assembly`, `activity_generation/validation/persistence/execution`, `audio_context`, `video_cloze`, `video_learning_session` | learning_sessions, session_activities; today also directly borrows content and learner repositories |
| assessment | `activity_attempt`, `deterministic_assessment`, `semantic_assessment`, `activity_evidence_policy`, `semantic_evidence_policy`; application part of `mastery_update.MasteryEvidenceService` | attempts, assessments, assessment_applications; today borrows sessions/activities, content, learner and review storage |
| learner | `learner_model`, `learner_relevance`, `skill_aggregation`; `MasteryUpdater`, pure mastery/skill target calculations in `mastery_update`; learner part of `v3_foundation` | profiles, user_language_preferences, concept_mastery, learner_skill_states; reads languages/Concepts/occurrences |
| review | `review_candidates/eligibility/scoring/selection`, `review_context`, `review_activity_mapping/materialization`, `review_session_orchestration`, `review_state`, `review_update_policy`, `review_scheduler`, `fsrs_adapter` | review_states, review_events, review_materializations; today directly borrows sessions/activities, attempts/assessments/applications, preferences and content |
| bootstrap / technical infrastructure | `main.py`, `core/config.py`, `core/celery.py`, `db/supabase.py`, router factories, content factories | process clients/settings, router registration, provider construction, logging |

Mixed files must be split by responsibility, not assigned wholesale by filename.
`models/learner.py` also contains LearningSession/Activity, Attempt/Assessment/Evidence;
`models/v3.py` includes both Profile and content values. These are current couplings.
`activity_client`, `activity_execution`, `assessment_feedback`, Library/playback
response projections and request DTOs belong at API/application boundaries, not pure domain.
`audio_context` is learning's trusted execution-context construction using content data.

Legacy `features/*` adapters are not another canonical subsystem:
videos/channels/subtitles/dictionary/library belong to content; vocabulary organization
belongs to content. 6B-1B retires Library/Vocabulary/Dictionary/Shadowing HTTP
routers and removes direct legacy flashcard scheduling; only 15 global content
GETs remain mounted in videos/channels/subtitles. Historical unmounted services
are not a second scheduling subsystem. The legacy Shadowing router stays retired;
ADR-014 speaking practice is new V3 code in `modules/learning`, not a legacy revival.
Do not extend these paths; see the [47-route inventory](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/legacy-authority-surface-v6b1b.md).
`db/neo4j.py` is legacy technical debt, not a target module.

## Internal layers

| Layer | Owns | Allowed dependencies | Forbidden examples |
|---|---|---|---|
| domain | invariants, identities, pure eligibility/scoring/evidence/mastery/review policy | standard types; vendor-neutral values/rules | FastAPI, HTTP DTOs, settings, repository implementations, Supabase, Celery, Redis, OpenAI/FSRS SDK |
| application | owned commands/queries, orchestration, authorization with verified principal, transaction intent | domain and consumer-owned abstract ports | environment reads, concrete database queries, vendor-specific scheduling objects |
| ports | contracts required by use cases: repositories, trusted snapshots, target proposals, structured judgment, dispatch, atomic commit | stable application/domain values | Supabase result objects, FastAPI Request, Celery task object, vendor response types |
| infrastructure | PostgREST/RPC, auth/source/LLM/FSRS/job adapters | ports + domain/application mapping types + vendor SDK | choosing Evidence policy or accepting client authority |
| API | HTTP auth dependencies, command mapping, error/status mapping, learner-safe projection | owned application contracts, transport models | direct pedagogical state mutation or hidden-answer serialization |
| bootstrap | process lifecycle/configuration and concrete object graph | all adapter/application interfaces for assembly | learning or grading policy |

Pydantic can validate vendor-neutral values. Keep request/response shapes out of domain,
and preserve current transport mapping during migration. No ORM replacement is required.
An application error has business semantics; HTTP status belongs to API translation.

## Actual cross-module dependencies

| Interaction | Mechanism found today | Assessment | Target communication |
|---|---|---|---|
| Learning -> Content | Planner/generation/video session directly load Concepts, LOs, transcripts/segments/videos through repositories | healthy trusted-context requirement; concrete cross-owner coupling debt | content read port with immutable trusted execution snapshot |
| Learning -> Learner | direct preference/mastery/skill reads; LearnerRelevanceService call | healthy adaptation; storage coupling debt | validated language + learner snapshot/relevance application contracts |
| Assessment -> Learning/Content | grading loads activity/session/LO/segment/Concept directly; ActivityAttempt calls ExecutionDeliveryService | healthy ownership/grounding checks; implementation coupling debt | authorized assessment-context port, immutable expected-answer/context values |
| Assessment -> Learner | MasteryEvidenceService computes targets and writes mastery/skills; EvidenceSkillMapper | healthy evidence direction and atomicity; mixed ownership debt | learner computes proposed versioned targets; assessment coordinates commit |
| Assessment -> Review | ReviewUpdatePolicy + ReviewScheduler/FSRSAdapter prepare transition; commit payload writes state/event | healthy closed loop; service/repository coupling debt | review proposes versioned transition/event from accepted Evidence |
| Review -> Content/Learner | candidates/context/scoring directly read content, mastery, skills, preferences | healthy selection signals; repository coupling debt | bounded snapshot/read ports |
| Review -> Learning | mapper/materializer calls generation/validation/persistence/execution; reservation RPC writes sessions/activities | healthy reuse; lifecycle ownership crosses storage | learning materialization/progression contract + coordinated reservation port |
| Review -> Assessment | orchestration lists Attempts/Assessments/applications to establish completion | healthy application-marker requirement; N+1/direct-store debt | authoritative completion projection |
| Content -> Identity/Learner | Library receives CurrentUser; playback/prepared interaction consult preferences | healthy owner and support-language requirements | verified principal + language-profile read contract |
| Identity -> all API owners | FastAPI Depends/get_current_user | healthy boundary; HTTP wiring not domain | principal created once at entry and passed into use cases |
| Application commit -> multiple tables | service-role PostgreSQL RPC | essential consistency boundary, not automatically debt | one coordinated persistence adapter with module-owned proposal types |
| Workers -> Content | factories construct service/repository/provider objects; dispatch next stage | healthy async execution; factory/location coupling debt | content application entry + infrastructure dispatcher |

No internal domain-event bus was found. Celery jobs are processing commands, not
inter-module events. Do not describe them as event-sourced learner state.
Narrow post-commit internal facts may eventually refresh read projections; they must
not replace the atomic evidence application or require Redis for synchronous grading.

## Cycles and ownership discipline

Assessment needs Review proposals; Review needs Assessment completion.
Assessment reads Learning context; Learning progression reads Assessment application.
These conceptual interactions are valid. Concrete import cycles are not.
Expose consumer-owned read/proposal ports and wire them at bootstrap; rules do not
call back into orchestrators. Commit coordination has a single owner (assessment).
Use immutable contract values; never pass a concrete repository into another module.
Keep ports narrowly shaped to actual use cases, not universal CRUD abstractions.
Do not move all shared models into `core` to disguise ownership.

## API ownership matrix

Base V3: `/api/v1/v3`. Selector IDs are always re-authorized.
Both active clients (`deeplingo_app` Flutter and `deeplingo_web` React) consume
learner-safe product contracts; neither inherits backend module/layer structure
or authority. See [frontend architecture](FRONTEND_ARCHITECTURE.md) for the web's
actual consumed subset and transport-contract strategy; this matrix stays canonical.
S = server authoritative values; L = learner-controlled requested inputs.
F = forbidden client authority (not a claim every older route currently rejects it).

| Current family / router | Canonical owner | Auth | Use case | S | L | F / current exception |
|---|---|---|---|---|---|---|
| `/languages`; foundation | content | public | supported catalog | supported codes | none | invented supported languages |
| `/me`, `/profile`; foundation | identity / learner | JWT | principal/profile view | verified subject / own projection | none | caller identity; /me currently broad CurrentUser projection, not active-client safe assessment feedback |
| `/language-preferences`, `/learner/me/profile/preferences/language-profile/initialize`; foundation/learner | learner | JWT; declared user_id query compatibility removed (422 on presence) | profile/init/language read/write | own identity, supported choices | validated preference/language choice | caller identity, proficiency/mastery authority |
| `/learner/me/skills`, `/concepts/{id}/mastery`; learner | learner | JWT | progress | stored Evidence-derived projections | authorized selectors/filter | scores, confidence, relevance targets; `/relevance/*` RETIRED by Beta-0 (404) |
| `/learner/me/library/videos` import/list/detail/retry/learning/retry; library | content | JWT | own Library and global preparation | association user, status, dedup, worker intent | YouTube URL, owned item ID, explicit retry | global content/readiness/Concept targets |
| `/learner/me/library/videos/{id}/playback/transcript`, Concept occurrence view; playback | content | JWT + association ownership | trusted media/span/prepared Concept | source chain, exact occurrence, bound support language | Library/occurrence selector | invented spans/meanings/sense identity |
| `/learner/me/library/videos/{id}/learning-sessions`, `/video-learning-sessions/{id}/next`; video_learning | learning | JWT + resource chain | Practice start/resume/next | selection, expected answers, progression | owned item/session selector | score, type/Concept selection, completion |
| `/learner/me/planner/*`; learner | learning | RETIRED by Beta-0/A13; unmounted (404) | none; planner algorithms remain internal to video Practice | — | none | SessionAssembler proof path deleted |
| `/learner/me/session-activities/{id}/execute`; learner | learning | JWT | learner-safe execution | owned activity/context; server-materialized payload | selector | hidden expected answers; generation/generate/validate/persist proof routes RETIRED by Beta-0/A13 (404), so learners cannot submit GeneratedActivity or answer keys |
| `/learner/me/session-activities/{id}/attempts`; learner | assessment | JWT + execution ownership | immutable keyed raw submission | JWT user, owned target and DB history number | required submission_id UUID, raw_response, non-authoritative timing/metadata | same key/payload returns original receipt; mismatch 409; persistence failure safe 503; migration required |
| `/learner/me/attempts`; mastery | assessment | RETIRED by 6B-1C | no numbered create/upsert handler | none | none | 404; no internal mutable repository/application writer retained |
| `/learner/me/attempts/{id}/assess`; mastery | assessment | JWT + Attempt/session chain | grade + idempotent effects | trusted grading/Evidence/targets/provider | Attempt selector only | scores, expected response, Evidence, state targets |
| `/learner/me/review-queue/review-sessions/*`; learner | review | JWT | due preview/start/resume/state/next | due eligibility, mode/context/provenance/completion | max_items bound, session selector | review state/version/rating/FSRS/completion |
| `/learner/me/library/videos/{id}/shadowing/assessments`, `/learner/me/speaking/jam/*`; learning (ADR-014) | learning | JWT + Library/segment chain or signed JAM ticket bound to the learner | non-evidential speaking feedback | server-chosen reference, provider result, grounded LLM output | selectors + raw WAV audio | scores, Evidence, mastery, review effects, topic or hint text from the client |
| `/learner/me/review-states/*`; learner | review | JWT | own state read | checked Concept/state | selectors | caller scheduling/provenance/ratings; `/review-candidates/*` diagnostics and materialize RETIRED by Beta-0/A13 (404); materialization stays internal to review sessions |
| `/videos/{id}`, transcripts, `/transcripts/{id}/segments`; content | content | public | global content read | stored global content | selector | no mutation authority |
| `/videos/ingest`, `/extraction/candidates/resolve`, `/learning-objects/{id}/enrich`; content/extraction/resolution/LO | content | JWT + trusted app_metadata ingestor | privileged content processing | validated source/resolution/storage | authorized source/segment/context request | ordinary learner mutation, invented Concept identity |
| non-V3 `/library/*`, `/vocabulary/*`, `/dictionary/*`, `/shadowing/*` | historical content / review / unsupported modality | RETIRED by 6B-1B; empty routers unmounted | no HTTP use case | no handler | none | no caller-ID/fallback/rating compatibility retained |
| non-V3 videos/channels/subtitles | content compatibility | public GET only | 15 global content reads retained | stored global content | selectors/read filters | eight mutation/AI handlers removed; 404 or GET-only 405, never mutation |
| `/`, `/health` | bootstrap | public | liveness/legacy client presence | process facts | none | do not treat constructed clients as DB/broker/provider readiness |

6B-0 grouping assigned future ownership. 6B-1B removes unsafe legacy handlers,
not safe product URLs; V3 ingestion also rejects its unused body user_id/extra fields.
CurrentUser and resource-chain checks remain required. The 6B-1C immutable writer is deployed and live-verified only on authorized development sqlcckgdfxyrepqawahn; A02 is CLOSED. [6B-1C-R React whole-browser restart proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) closes A10 on that development environment without changing the writer.
For authoritative persistence and failure semantics see [data authority](DATA_AUTHORITY.md).
For precise phased movement see [migration plan](AUDIT_6B0.md).

## 6B-1C deployment boundary

[6B-1C implementation and dated live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) describes the sole `create_or_reconcile_attempt` RPC writer. SQL owns serialization/uniqueness, not grading. The exact reviewed SQL was authorized/applied only to development sqlcckgdfxyrepqawahn, and real concurrent PostgreSQL plus native Android restart/reconciliation passed. [6B-1C-R](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) also passed React browser-process restart/reconciliation; A10 is CLOSED on this development evidence, not other environments or full release. Hosted history version 20260927172542 maps to source 20260927145417 by exact SQL hash; do not blindly bulk-push/replay it.

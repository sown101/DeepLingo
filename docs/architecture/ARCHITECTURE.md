# DeepLingo architecture

High-level architecture of the system. [Root governance](../../AGENTS.md) defines rule
precedence; these documents specialize it:

- [Domain model](DOMAIN_MODEL.md) — owners, entities and invariants.
- [Backend boundaries](BACKEND_BOUNDARIES.md) — package map, dependency rules, API ownership.
- [Data authority](DATA_AUTHORITY.md) — table owners, authority map, transaction map.
- [Async reliability](ASYNC_RELIABILITY.md) — Content worker delivery/claim/retry model.
- [Frontend architecture](FRONTEND_ARCHITECTURE.md) — both active clients.
- [Scaling strategy](SCALING_STRATEGY.md) — measure first, extraction gates.
- [AI provider policy](AI_PROVIDER_POLICY.md) — provider/environment eligibility.
- [Debt register](DEBT_REGISTER.md) — open and closed debt with scope.
- [ADRs](adr/README.md) — accepted decisions; [runbooks](../runbooks/) — operations.

Per-round implementation records and live-run evidence were removed from the tree on
2026-10-06; they remain in git history (last present at commit `12eeee3`) and are
linked by permalink where a document cites them. A round's old next-step
recommendation is not authorization. Product milestones are not public-release
readiness: qualification so far is development-only (see the debt register).

## System

One FastAPI deployment and separately running Celery workers + Beat share one
PostgreSQL (Supabase). Supabase Auth supplies identity. The backend uses service-role
Supabase/PostgREST repositories and SQL RPCs for atomic multi-table effects; SQL
migrations define persistence (no ORM). Redis is the Celery broker, not a database.
Two active presentation clients — Flutter (`deeplingo_app`) and React
(`deeplingo_web`) — consume learner-safe V3 contracts. `mobile_app` is a read-only
legacy reference.

## Backend structure ([ADR-015](adr/015-backend-module-structure.md))

A modular monolith organized by business ownership, with Clean/Hexagonal layering
inside each module:

```text
backend/app/
  main.py                  ASGI entry: app = create_app()
  bootstrap/               api.py, worker.py (Celery -A), wiring/<module>.py
  platform/                config, logging, Supabase clients, Celery app, LLM port/transport
  kernel/                  ActivityType only (shared vocabulary)
  modules/
    identity/  content/ (incl. Library)  learner/  assessment/  learning/  review/
      contracts.py  domain/  application/ (ports.py)  infrastructure/  api/  [worker/]
```

- A pure rule is domain; a use case loading, saving or coordinating is application;
  HTTP/JWT/DB/vendor integration is infrastructure or API, never domain.
- Other modules are imported only through `contracts.py`; cross-module behavior goes
  through the consumer's `application/ports.py` Protocols wired in `bootstrap/wiring`.
- Published values form a DAG `identity`/`kernel` -> `content` -> `learner` ->
  `assessment` -> `learning` -> `review`; back-edges are type-only or ports.
- All of this is enforced by `backend/.importlinter` in the normal test suite.

Clients stay feature-first with thin transport contracts; they do not mirror backend
layering and never own pedagogy.

## Module interactions

```text
HTTP / Celery entry point
  -> owning application use case
       -> pure domain policies/values
       -> consumer-owned ports (persistence, providers, other modules)
Infrastructure implements ports; bootstrap injects implementations and settings.

Learning   -> Content (trusted context reads), Learner (preferences, mastery, relevance)
Review     -> Content + Learner reads, Learning (materialization pipeline), Assessment (completion reads)
Assessment -> Learning (authorized execution/context), Content (trusted context),
              Learner (pure target computation), Review (scheduling port)
Assessment -> one atomic application-commit RPC for all learner/review effects
```

Arrows are application-level contracts, not table access. Assessment and Review
interact both ways at the use-case level; ports and bootstrap wiring keep imports
acyclic. Only Assessment applies evidence effects; Review requests completion and
materialization; Learning never calls Review to grade. Identity supplies a verified
principal at the entry point. Internal synchronous calls are the norm; learner-state
effects must not become independently delivered events.

## Product and authority path

```text
Auth -> CurrentUser -> persisted language profile
Library import -> global Video -> trusted Transcript/Segments
  -> grounded extraction -> sense-aware Concept -> exact LearningObject
  -> language-bound enrichment -> prepared content
Practice / due Review -> server selection -> session/activity
  -> validated materialization -> learner-safe execution -> raw Attempt
  -> authoritative Assessment -> accepted Evidence
  -> atomic mastery + skills + review/event + application marker
  -> server progression -> Progress / return to content
```

Attempt, Assessment and state application are distinct durable boundaries; a stored
Assessment alone does not prove its effects were applied. Clients submit interaction,
never scores, ratings or learner-state targets. LLMs propose or assess structured
information and never own learner state. Speaking practice (shadowing, JAM) is
non-evidential and outside this path ([ADR-014](adr/014-speaking-practice.md)).

## External integrations

| System | Boundary |
|---|---|
| Supabase Auth | `modules/identity/infrastructure/jwt_verifier.py` behind the `TokenVerifier` port; `modules/identity/api/dependencies.py` |
| PostgreSQL / Supabase | `platform/supabase.py` process clients; each module's `infrastructure/` repositories; SQL RPCs in `backend/supabase/migrations` |
| Redis / Celery | `platform/celery.py`; `bootstrap/worker.py` entrypoint; `modules/content/worker/` tasks and dispatch |
| YouTube / transcripts | one configured transcript source behind content source ports: caption tracks (`modules/content/infrastructure/{youtube,sources}.py`) or Gemini YouTube-URL transcription with YouTube Data API metadata (`gemini_transcription.py`, `youtube_data_api.py`; [ADR-016](adr/016-gemini-youtube-transcription-source.md)) |
| Dictionaries | `v3.dictionary_entries` behind the content `DictionaryProvider` port; open dictionaries are the source of truth for meanings ([ADR-017](adr/017-dictionary-grounded-meanings.md), planned) |
| LLM gateway | `platform/llm/port.py` (LLMProvider) and `platform/llm/openai_compatible.py`; prompts versioned in each consuming module; billed token usage logged per call (`llm_usage`) |
| Speech (ADR-014) | `modules/learning/infrastructure/speech/` (Azure pronunciation, JAM tickets); LLM audio transcription |
| FSRS | `modules/review/infrastructure/fsrs_adapter.py` behind the `SchedulingAlgorithm` port |
| Flutter / React | separate presentation clients over Bearer-JWT V3 APIs |

No Neo4j, microservice, additional broker or external agent runtime dependency is
approved. Extraction requires the criteria in the [scaling strategy](SCALING_STRATEGY.md)
and an ADR. The [product vision](../product/PRODUCT_VISION.md) plans a learner companion
agent; it needs its own ADR (tools are server APIs, the server keeps authority) before
any agent runtime is added.

The development deployment (one GCP VM running API, Linux prefork worker, Beat, Redis
and Caddy via `backend/deploy/compose.yaml`; web on Firebase Hosting) is described in the
[GCP runbook](../runbooks/gcp-staging.md). It uses the development Supabase project.

## Change policy

Structural moves preserve URLs, JSON contracts, IDs, thresholds and transaction
semantics. Reliability or behavior changes are separately scoped tasks with their own
evidence. Record exceptions in the debt register instead of normalizing them as rules.

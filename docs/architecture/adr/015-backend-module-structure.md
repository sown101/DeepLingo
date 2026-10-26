# ADR-015 — Backend Module Structure and Enforced Boundaries

## Status

ACCEPTED, 2026-10-05, on the project owner's explicit request to restructure the
backend "the most correct way, with no exceptions, including previously settled
plans". Supersedes the *structural* parts of ADR-002 and the Beta-0 backend
architecture contract (shared `repositories/v3`, top-level `api/routers`,
global `domain/services`, compatibility shims, retained legacy `features/*`).
It does not supersede any behavioral, authority, data or reliability decision
(ADR-001, ADR-003..ADR-014 remain in force).

Migration is incremental; the [migration status](#migration-status) table is the
source of truth for what has moved. Until a module is migrated its old location
remains recorded debt and is listed as a temporary import-linter exception.
The end state has zero exceptions.

## Context

The 6B-0 audit and the 2026-10-05 review measured the current organization:

- `app/domain/services` held 44 files (~43% of backend code) from all six
  business owners; 22 of them imported concrete repositories, 7 imported AI or
  infrastructure services, one raised `HTTPException`, two read settings.
- 8 of 10 routers imported repositories directly; one composition file imported
  ~40 classes from every module.
- Legacy `features/*`, `workers/video_processor.py`, Neo4j and legacy AI
  analyzers (~6,000 lines) remained beside canonical code.
- Rules existed only as prose. Nothing failed when they were broken, so the
  structure drifted.

Finding all code of one business capability required searching technical layers.
That makes the code hard to read, debug and grow.

## Decision

### 1. Package layout

```
backend/app/
  main.py                 # ASGI entry: app = create_app()
  bootstrap/              # the only composition root
    api.py                # create_app(): middleware, routers, handlers, lifecycle
    worker.py             # Celery task registration and beat schedule
    wiring/<module>.py    # concrete object graphs / FastAPI dependency providers
  platform/               # technical capabilities with no business meaning
    config.py logging.py supabase.py process_clients.py persistence.py
    celery.py rate_limit.py llm/
  modules/
    identity/ content/ learning/ assessment/ learner/ review/
      contracts.py        # the module's ONLY public import surface
      domain/             # entities, values, enums, pure policy
      application/        # use cases, ports.py (consumer-owned Protocols),
                          # views (read projections), commands (inputs)
      infrastructure/     # repositories, RPC adapters, vendor adapters, prompts
      api/                # HTTP routers and transport schemas
      worker/             # Celery task entrypoints (content only today)
```

A sub-package exists only when it has content; do not create empty folders.

### 2. Dependency rules (enforced by import-linter in the test suite)

1. **Privacy.** Code in module A may import module B only through
   `app.modules.B.contracts`. Never another module's `domain`, `application`,
   `infrastructure`, `api` or `worker`. One designed exception: API layers may
   import `app.modules.identity.api.dependencies` (FastAPI authentication
   dependencies are an HTTP concern and cannot live in a contracts file).
2. **Contracts are thin.** `contracts.py` re-exports the module's published
   domain values, enums, errors and pure functions that other modules legitimately
   share. It never exports repositories, adapters or concrete services. It may
   import its own `domain` and `application` (errors/ports/views), never its own
   `infrastructure`, `api` or `worker`.
3. **Cross-module behavior uses consumer-owned ports.** When A needs B's behavior
   or data, A declares a `typing.Protocol` in `A/application/ports.py` with only
   the methods A uses. `bootstrap/wiring` passes B's concrete object, which
   satisfies the Protocol structurally. A never constructs B's objects.
4. **Layers inside a module.** `api | worker | infrastructure` → `application`
   → `domain`. A lower layer never imports a higher one; `api` never imports
   `infrastructure`.
5. **Domain purity.** `domain` imports only the standard library, pydantic,
   its own module and other modules' `contracts`. No FastAPI, Supabase, httpx,
   OpenAI, Celery, Redis, fsrs, `app.platform` or `app.bootstrap`.
6. **Application purity.** `application` imports no FastAPI, Supabase, Celery,
   Redis, vendor SDKs, `app.platform.config` or `app.bootstrap`. Values and
   adapters arrive through constructors.
7. **Platform knows no business.** `app.platform` never imports `app.modules`
   or `app.bootstrap`.
8. **Composition.** Only `app.bootstrap` constructs concrete object graphs.
   `api`/`worker` may import their module's `bootstrap.wiring` provider functions;
   nothing else imports `app.bootstrap`.
9. **No compatibility shims.** Moves are hard cuts: every importer, test and
   script is rewritten in the same change. Old paths stop existing.

### 2a. Module DAG for published values and the shared kernel

Learning, assessment, learner and review form a real closed loop (Evidence ->
mastery/review -> next activity), so values flow in both directions. Routing all of
them through contracts would create order-dependent import cycles. The rule is:

- At runtime, `domain` and `contracts` imports form a DAG:
  `identity`, `app.kernel` -> `content` -> `learner` -> `assessment` -> `learning` -> `review`.
  A module's values never import a module above it.
- A back-edge is allowed only as a type annotation (`if TYPE_CHECKING:`), or at the
  application layer through a consumer-owned port wired in bootstrap.
- `app/kernel` holds only values whose owner would otherwise sit above some of its
  runtime consumers. Admission: an enum or identifier used at runtime by three or
  more modules. Today it holds exactly `ActivityType`. It is not a place for models,
  helpers or "shared" code; growing it needs an ADR amendment.
- Enforced by `dag-*` import-linter contracts (runtime imports only;
  `exclude_type_checking_imports`) and by a test that imports every public surface
  first in a fresh interpreter.

### 3. Ownership of tables (infrastructure)

Each repository lives in the module that owns the table, matching the canonical
ownership in [BACKEND_BOUNDARIES](../BACKEND_BOUNDARIES.md). Multi-table SQL RPCs
live in the module that owns the business commit (assessment owns evidence
application; review owns review materialization reservation; content owns
content work intents). Atomicity, CAS, idempotency and fencing stay in SQL RPCs,
unchanged.

### 4. Legacy removal

`features/*`, the 15 non-V3 GET routes, `workers/video_processor.py`,
`db/neo4j.py`, `services/ai/grammar_analyzer.py`, `services/ai/nlp/gemini_service.py`
and unused `core/exceptions.py` are deleted. Active clients (`deeplingo_app`,
`deeplingo_web`) do not call them; only read-only legacy `mobile_app` did. Git
history is the archive.

### 5. Preserved runtime contracts

Restructuring is behavior-preserving. Unchanged: every V3 URL, method, status code
and JSON shape; SQL schema, RPCs and migrations; Celery task names
(`deeplingo.*`); configuration variable names; authority, grading, Evidence, FSRS,
thresholds and policy versions. Each migration step must pass the full backend
suite and import-linter.

## Consequences

- One folder answers "where is review?" or "where is content ingestion?".
- Boundary drift fails CI instead of accumulating as prose debt.
- Cross-module surfaces become explicit Protocols that can later be backed by a
  network client if a module is ever extracted (still gated by the
  [scaling strategy](../SCALING_STRATEGY.md)).
- More small files and explicit wiring in bootstrap; this is the intended cost.
- Historical round records keep old paths as evidence of their round.
- Celery's entrypoint is `celery -A app.bootstrap.worker`; task names are unchanged.
- Tests live in `backend/tests/<module>/` (plus `architecture/`, `platform/`,
  `integration/`) and operational scripts in `backend/scripts/<module>/`; run the
  suite with `python -m pytest -q` from `backend/`.

## Migration status

| Step | Status |
|---|---|
| Legacy removal | done (2026-10-05) |
| platform + identity + bootstrap app factory + import-linter gate | done (2026-10-05) |
| review | done (2026-10-05): domain/application/infrastructure/api, consumer-owned ports, FSRSAdapter injected |
| learner | done (2026-10-06): profiles/preferences/mastery/skill-state repositories, learner model, profile queries, relevance (pure scoring in domain); former `/profile`, `/language-preferences` foundation routes; `/me` moved to identity and `/languages` to content. Skill mapping/aggregation and mastery target computation move with assessment (they are only consumed by the evidence-application commit) |
| assessment | done (2026-10-06): Attempts/Assessment/Evidence, evidence and semantic policies, deterministic/semantic grading, evidence application (atomic RPC coordination unchanged), attempt submission, prompts, repositories and routes. Learner now owns skill mapping and mastery/skill target computation as pure functions; assessment depends on review only through a scheduling port. Semantic retry budget is injected from configuration |
| learning | done (2026-10-06): sessions/activities, planner and candidate policies, activity generation (pure builders in `domain/activity_builders.py`, AI generator + service in `application/generation.py`), validation (pure checks in `domain/activity_checks.py`), persistence, execution, video-learning sessions, prompts, repositories, routes; AI generation retry budget injected from configuration |
| content | done (2026-10-06): catalog/knowledge/extraction/ingestion/work-intent/library values and pure normalizer/occurrence spans, ingestion/resolution/enrichment/preparation/library/playback/concept-interaction use cases, store ports, Supabase repositories, YouTube/romanization/LLM adapters, Celery tasks and dispatch (`worker/`), routes. YouTube errors are a `SourceProviderError` port error instead of FastAPI `HTTPException`; extraction limits are injected from configuration |
| zero import-linter exceptions | done (2026-10-06): 19 contracts, no pending entries |
| tests/scripts regrouping by module | done (2026-10-06): `backend/tests/<module>/`, `backend/scripts/<module>/` (6B-2 harnesses in `scripts/content/qualification/`) |

There is no transitional state left: legacy `app/domain`, `app/repositories`,
`app/services`, `app/api` and `app/workers` packages no longer exist.

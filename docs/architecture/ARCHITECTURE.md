# DeepLingo architecture constitution

Status: canonical direction established by 6B-0, 2026-09-27.
Audit result: PASS WITH DEBT. Product milestone completion is not public-release readiness.
6B-0 established the direction; the 6B-1B runtime-surface closure below is separately
authorized. No package migration, database change or provider qualification.

## Read this first

This is the high-level architecture, not a fictional description of today's folders.
[Audit](AUDIT_6B0.md) records current evidence, violations and proposed migration.
[Domain](DOMAIN_MODEL.md), [boundaries](BACKEND_BOUNDARIES.md),
[authority](DATA_AUTHORITY.md), [scaling](SCALING_STRATEGY.md) and
[ADRs](adr/README.md) specialize this constitution.
[Async reliability](ASYNC_RELIABILITY.md) records the 6B-2A failure model
and the development-deployed, live-proven 6B-2B Content delivery-intent
implementation adopted in [ADR-010](adr/010-durable-content-work-delivery.md).
[Frontend architecture](FRONTEND_ARCHITECTURE.md) covers both active clients,
their current gaps and React-specific governance (6B-0A).
[Root governance](../../AGENTS.md) defines agent precedence.

Per-round implementation records and live-run evidence were removed from the tree
on 2026-10-06; they remain in git history (last present at commit `12eeee3`) and are
linked from canonical documents by permalink. Operational procedures that still
apply live in [docs/runbooks](../runbooks/).
Do not treat a round's old next-step recommendation as authorization.
The pre-5L-4 Concept collapse finding and pre-6A-4 substring-only occurrence
findings are superseded by sense identity and exact-span hardening.

## Current architecture

One FastAPI deployment and independently running Celery workers share PostgreSQL.
Supabase Auth supplies identity; service-role repositories use Supabase/PostgREST.
Redis is the broker, not the authoritative learning database.
No canonical V3 ORM layer was found: SQL migrations define persistence;
Pydantic models are used as database values, domain values and transport DTOs.

Backend package organization (ADR-015, 2026-10-06):

- `app/main.py` builds the app via `bootstrap/api.create_app()`; only V3 routers are
  mounted. Legacy features/*, the non-V3 content GETs, Neo4j and legacy AI analyzers
  are deleted.
- `app/modules/{identity,content,learner,assessment,learning,review}` each hold
  `contracts.py`, `domain/`, `application/` (use cases, `ports.py`),
  `infrastructure/` and `api/` (content also `worker/`).
- `app/platform` holds technical capabilities; `app/kernel` holds only `ActivityType`;
  `app/bootstrap/wiring` is the only place concrete objects are composed.
- Boundaries (privacy, layers, purity, value DAG) are enforced by import-linter in
  the normal test suite, with no exceptions.
- `deeplingo_app` is the active Flutter V2 mobile presentation client.
- `deeplingo_web` is the active React/TypeScript web presentation client, with
  feature-first workflows, JWT API adapters and browser-specific media/design.
- `mobile_app` remains read-only legacy reference. Neither active frontend depends
  on the other; 6B-0A adds coverage, not redesign or public-release certification.

These are bounded modules inside one monolith deployment; dependency isolation is
checked by `backend/.importlinter`, not inferred from passing behavior tests.
The [6B-1B record](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/legacy-authority-surface-v6b1b.md)
closes A01/A03. [6B-1C implementation and dated live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) introduces immutable UUID-keyed submission and durable client recovery. Authorized development migration, PostgreSQL concurrency and native Android process-death proof passed: A02 and Android 6A-8 are CLOSED. [6B-1C-R real React browser-process proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) closes A10 on the same development project with strict write-before-network storage and principal isolation. No other-environment deployment is certified; [6B-0B agent-toolchain audit](AGENT_TOOLCHAIN.md) is complete without a runtime dependency. This is the owner-authorized exception to preserving the old mutable/unnumbered HTTP contracts.

## Approved target

A modular monolith, with Clean Architecture *inside business-owned modules*:
This is the backend target. Both independent frontends remain feature-first,
with thin safe transport contracts and server-owned pedagogy, not backend layering.

```text
app/
  bootstrap/                    concrete assembly, settings, process lifecycle
  core/                         minimal technical support, no pedagogical rules
  modules/
    identity/
    content/                    includes learner Library
    learning/
    assessment/
    learner/
    review/
```

Each module may use `domain/`, `application/`, `ports/`,
`infrastructure/` and `api/` when useful. This is a target, not a mandate
to create empty folders or to move the code in 6B-0.
Ports are owned by the consuming application capability.
A pure rule is domain; a use case loading/saving or coordinating is application.
HTTP/JWT/DB/vendor integration is infrastructure or API, never domain.
Validated vendor-neutral models may use Pydantic; API response/request DTOs are
still transport even if their file currently says domain.

## Dependency graph

```text
HTTP / Celery entry point
        -> owning application use case
             -> pure domain policies/values
             -> abstract persistence/provider/module ports
Infrastructure -------- implements those ports
Bootstrap ------------- injects implementations/settings

Learning   -> Content read contract + Learner snapshot contract
Review     -> Content + Learner read contracts
Review     -> Learning materialize/progression contract
Review     -> Assessment completion/read contract
Assessment -> Learning authorized execution/context read contract
Assessment -> Content trusted-context read contract
Assessment -> Learner target-proposal contract
Assessment -> Review scheduling-proposal contract
Assessment -> atomic application-commit port
```

Arrows denote application contracts, not domain imports or table access.
Assessment and Review have a use-case-level interaction cycle today. Break
implementation/import cycles through consumer-owned ports and bootstrap wiring;
do not pretend these business interactions disappear by moving folders.
No recursive coordination: Review requests completion/materialization; only
Assessment owns applying evidence effects. Learning does not call Review to grade.
Identity is the shared principal boundary; modules receive a verified principal.
Library is content-owned association policy, not a separate module.

Internal synchronous calls are appropriate. Narrow internal facts may support
non-critical projections after commit, but are not implemented or required here.
Mastery/skill/review application must not become independently delivered events.

## Product and authority paths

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

Attempt, Assessment and state application are distinct durable boundaries.
A stored Assessment alone does not prove its effects were applied.
Client submits interaction, never scores, ratings or learner-state targets.
The LLM proposes/assesses structured information, never owns learner state.

## External integration ownership

| System | Current boundary | Target owner |
|---|---|---|
| Supabase Auth | `modules/identity/infrastructure/jwt_verifier.py` behind `TokenVerifier` port; `modules/identity/api/dependencies.py` | identity (done) |
| PostgreSQL/Supabase | `platform/supabase.py` clients; each module's `infrastructure/` repositories; RPC SQL | each owner's persistence adapters; bootstrap clients (done) |
| Redis/Celery | `platform/celery.py`; `bootstrap/worker.py` entrypoint; `modules/content/worker/` tasks and dispatch | content worker; process infrastructure (done) |
| YouTube/transcript | `modules/content/infrastructure/{youtube,sources}.py` behind content source ports | content source ports/adapters (done) |
| LLM gateway | `platform/llm/port.py` (LLMProvider), `platform/llm/openai_compatible.py`; prompts in each consuming module | consumer-owned structured port; reusable transport adapter (done) |
| Speech (ADR-014) | `modules/learning/infrastructure/speech/`; LLM audio transcription | learning-owned PronunciationAssessor/structured audio ports; practice only |
| FSRS package | `modules/review/infrastructure/fsrs_adapter.py` behind `SchedulingAlgorithm` port | review FSRSAdapter infrastructure (done) |
| Flutter | JWT API adapters, BLoCs, shared renderer | separate presentation client, no backend domain dependency |
| React web | Bearer API adapters, TanStack read cache, local reducers, shared renderers | separate feature-first presentation client, same backend authority |

No new Neo4j, microservice, broker or external agent dependency is approved.
Server-side speech is approved only for non-evidential speaking practice as scoped by
[ADR-014](adr/014-speaking-practice.md).
The monolith scales first through query efficiency and process/workload isolation.
See [scaling and extraction gates](SCALING_STRATEGY.md).

## Change and evidence policy

Keep current URLs, JSON contracts, IDs, thresholds and transaction semantics during
boundary extraction. Record exceptions instead of normalizing them as valid rules.
6B-1 is a proposed sequence only; 6B-2 owns later job/reliability improvements.
Review release blockers independently from this documentation milestone.

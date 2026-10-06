# Known debt register

Current status of every architecture (A), operations (O) and async-reliability (B2)
debt item, as of 2026-10-06. React web items (W01–W09) are tracked in
[frontend architecture](FRONTEND_ARCHITECTURE.md#react-debt-register).

"CLOSED (dev)" means closed with real evidence **only** on the authorized Supabase
development project `sqlcckgdfxyrepqawahn`; no staging/production deployment or
public-release readiness is implied. Evidence for historical closures lives in git
history; the original 6B-0 audit (2026-09-27) with its full reasoning is
[preserved at commit 12eeee3](https://github.com/sown101/DeepLingo/blob/12eeee3/docs/architecture/AUDIT_6B0.md).

Classes: **MUST** fix before major feature expansion or public exposure; **SHOULD**
fix when the area is next touched; **DEFER** safe to postpone; **SCALE** only when a
measured trigger appears.

## Architecture

| ID | Status | Current state | Next step |
|---|---|---|---|
| A01 | CLOSED | Caller-ID/fallback/unauthenticated legacy routes retired (6B-1B); all legacy routers and `features/*` deleted (ADR-015). | — |
| A02 | CLOSED (dev) | Immutable UUID-keyed Attempt submission via the sole `create_or_reconcile_attempt` RPC ([ADR-009](adr/009-immutable-attempt-submission.md)). | Deploy and verify per environment. |
| A03 | CLOSED | Legacy vocabulary FSRS/rating path removed; only `FSRSAdapter` calls the FSRS SDK. | — |
| A04 | CLOSED | Domain/application purity enforced by import-linter (ADR-015). | — |
| A05 | CLOSED | Mixed routers/models split per owning module (ADR-015). | — |
| A06 | SHOULD (partial) | Learner owns mastery/skill target computation as pure functions; assessment coordinates the atomic application RPC. `MasteryEvidenceService` still keeps a non-atomic fallback branch used when no application store is wired (tests only; production wiring always supplies it). | Remove the fallback in a separately scoped, behavior-sensitive task. |
| A07 | CLOSED | `FSRSAdapter` is review infrastructure behind the `SchedulingAlgorithm` port. | — |
| A08 | CLOSED | Non-atomic `SessionAssembler` proof path retired (Beta-0/A13); Practice uses the atomic start-or-resume RPC. | — |
| A09 | CLOSED (dev) | Activity payload materialization uses CAS + canonical winner readback (6B-2D). | Deploy and verify per environment. |
| A10 | CLOSED (dev) | React/Flutter durable pending-Attempt recovery proven across process death (6B-1C, 6B-1C-R). | — |
| A11 | SHOULD | Auth-server verification mode rebuilds claims without `app_metadata`, so trusted-ingestor authorization fails closed in that mode. | Capability parity or a documented mode restriction. |
| A12 | SHOULD (partial) | Cross-owner concrete repositories replaced by consumer-owned ports (ADR-015). Review session completion still issues per-activity Attempt/Assessment/application reads (N+1). | Bounded completion projection. |
| A13 | CLOSED | Broad proof/foundation generation/validation/planner routes retired (Beta-0/A13). | — |
| A14 | DEFER | Legacy UUID-backed sense keys and ambiguous null-span occurrences remain excluded, not curated. | Curate only with trusted evidence; never guess sense or span. |
| A15 | DEFER | General `PlannerService.plan` is intentionally unimplemented; bounded video Practice planning works. | Separate product specification first. |
| A16 | CLOSED | Neo4j integration deleted; stale root README replaced. | — |
| A17 | CLOSED | Prompts/versions live in each consuming module; retry/limit configuration is injected by wiring. | — |
| A18 | CLOSED | Executable dependency enforcement: `backend/.importlinter`, run in the test suite. | — |

## Operations

| ID | Status | Current state | Next step |
|---|---|---|---|
| O01 | CLOSED (dev) | Durable Content work intents + reconciler ([ADR-010](adr/010-durable-content-work-delivery.md)); same as B2-01. | Per-environment cutover. |
| O02 | CLOSED (dev) | Worker lease/fencing/expired-claim recovery ([ADR-011](adr/011-content-worker-lease-fencing.md)); same as B2-02. | Per-environment cutover. |
| O03 | MUST | Development uses free/development provider routes; no funded production model is qualified per workload. | Qualify explicit funded models per [AI provider policy](AI_PROVIDER_POLICY.md). |
| O04 | SHOULD | Async routes call synchronous auth/PostgREST/LLM code; some flows issue serial reads and can exceed client budgets. | Measured batching and bounded offloading (see [scaling](SCALING_STRATEGY.md)). |
| O05 | SCALE | One Celery queue for transcript and AI preparation; same as B2-07. | Split only on measured contention. |
| O06 | MUST | Hosted migration ledger does not contain local migrations 001–029; duplicate `030` prefix. | Audited baseline/forward procedure; see [runbook](../runbooks/supabase-security-and-migration-ledger.md). Never replay. |
| O07 | MUST | Redis TLS, Auth protection settings and account recovery/deep links not verified for a public deployment. | Environment-specific security and recovery gates. |
| O08 | SHOULD | Request lifecycle logs and provider failure categories exist; no tracing/metrics/SLOs; rate limiting only on speaking endpoints; `/health` is not a readiness check. | Correlation IDs, metrics, per-use-case limits, real readiness. |
| O09 | DEFER | One configured support language per prepared Video. | Explicit additional-language preparation policy when needed. |
| O10 | SCALE | No cache/sharding/extraction need demonstrated. | Benchmark first. |

## Async reliability (Content worker)

See [async reliability](ASYNC_RELIABILITY.md) for the current model.

| ID | Status | Current state |
|---|---|---|
| B2-01 | CLOSED (dev) | Atomic admission/handoff with durable intents and reconciler republication (ADR-010). |
| B2-02 | CLOSED (dev) | Claim token/epoch lease, fenced effects, expired-running recovery (ADR-011). |
| B2-03 | SHOULD | Fenced async occurrence allocation/enrichment proven; broader synchronous content concurrency and partial visibility not certified. |
| B2-04 | CLOSED (dev) | Bounded claim budgets, typed retry/backoff, poison termination, 50-intent admission cap (ADR-012). |
| B2-05 | CLOSED (dev) | Linux Celery prefork topology with child hard-kill replacement (ADR-013). Windows threads are not reliability-qualified. |
| B2-06 | CLOSED | Dormant legacy `video_processor` tasks deleted (ADR-015); workers register only the three `deeplingo.*` Content tasks. |
| B2-07 | SCALE | Single queue, concurrency 2/prefetch 1 and cap 50 are safety policy, not measured capacity. |

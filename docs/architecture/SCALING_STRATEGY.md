# Modular-monolith scaling strategy

Canonical strategy: scale the monolith first, measure before distributing, and
extract only with evidence and an ADR. No capacity numbers or production readiness are
asserted without measurements. Open items are in the [debt register](DEBT_REGISTER.md);
the Content worker model is in [async reliability](ASYNC_RELIABILITY.md).

## Measure before adding distribution

Establish request/worker/provider SLOs and workload baselines with the owner.
Measure p50/p95/p99 latency, error classes, DB round trips and lock/CAS conflicts,
broker wait age, task duration, stranded processing count and AI quota/timeout rates.
Capture correlation IDs across HTTP -> job -> database operation without recording
tokens, prompts, hidden answers or raw learner responses.
Existing HTTP lifecycle/provider-category logs are useful but not distributed traces.
Historical >15-second Practice/Review observations are debt, not measured current load.

## Scale the current processes first

| Concern | Current finding | Recommended next capability | Proof before claiming improvement |
|---|---|---|---|
| stateless FastAPI | persistent learner/content state in PostgreSQL; global in-process clients/settings | multiple API replicas behind controlled ingress; process-safe client lifecycle and graceful shutdown | concurrent owner-scoped tests, no in-memory completion authority, latency/error comparison |
| blocking I/O | several async routes call synchronous PostgREST/provider/auth code | bound/offload sync workloads or use suitable async adapters behind existing ports | event-loop lag/load test; unchanged auth, timeout and transaction contracts |
| DB connection management | API/worker use Supabase/PostgREST, not a new direct driver per request | budget aggregate Data API/DB demand, HTTP client reuse/timeouts; if direct PG is later introduced, bounded pools compatible with transaction usage | observe connections/resource saturation across replica+worker count; do not blindly tune a nonexistent local SQL pool |
| query strategy | Library loops video reads; progression loops Attempts/Assessment/Application; preparation/planning re-read context | bounded owner-scoped batch projections; pagination and selective reads | round-trip count plus query plans on representative data; preserve security and stable ordering |
| indexes | constraints and 028/5L-1 indexes already exist; hosted performance not reprofiled here | inspect real predicates/joins with authorized plans before adding indexes | plan/latency evidence and write/index cost, no generic index-everything change |
| worker scaling | global-ID conditional claims; default queue shared by tasks | bounded worker concurrency matched to DB/source/provider budgets | duplicate/crash/retry proof and queue age under load |
| content isolation | transcript download/normalization and enrichment have different costs | separate routing/worker pools for content acquisition and AI preparation when contention is measured | broker/process proof, no starvation, safe retry statuses |
| AI isolation | synchronous grading/materialization and preparation share capacity dependencies | separate capacity budgets/concurrency admission for assessment vs bulk enrichment/generation | positive/negative/injection schema gates plus quota/latency evidence |
| cache policy | no canonical application cache was found; Redis broker is not automatically a cache | optional bounded versioned public-content/reference cache | invalidation/readiness/span fidelity; user-scoped projections keyed by subject/language/version |
| rate limiting | no centralized authenticated per-use-case limiter was found | ingress + per-subject expensive-use-case limits; trusted worker budgets | cross-user isolation, 429 policy and retry behavior; no client-supplied identity bucket |
| observability | request duration and categorized provider failures | metrics/tracing for RPC conflicts, apply/reuse, queue/claims, stranded jobs and provider costs | end-to-end correlation with secret/PII redaction checks |
| command idempotency | assessment application/reservation strong; Attempt and old assembler weak | durable receipts/reconciliation and explicit atomic assembly design | unknown-outcome, concurrent duplicate and process-restart tests |
| background recovery | development durable delivery 6B-2B and lease/fencing/recovery 6B-2C verified | separately qualify managed topology and other environments | real worker death, stale success/failure and intermediate-write fencing passed; no release-capacity claim |
| release operations | free development provider and historical Redis TLS/password recovery debt | funded qualified model, secret/TLS management, deployment/readiness checks | real authorized release gates; config eligibility is not capacity proof |

No provider or cache may bypass grounding, leakage, Evidence, owner checks or CAS.
The absent canonical backend cache is distinct from React's existing TanStack read
cache. Client caching does not make the API stateful; identity/language isolation
and auth-change cancellation/disposal are correctness gates (web W01), not optional
Redis scaling work. Browser routing never replaces backend ownership checks.
A larger timeout alone is not reliability. Bound total request budget including retries.
Do not hold database transactions while waiting on YouTube/LLM/network work.

Supabase exposes managed connection pooling and limits; budget them for the chosen
deployment rather than assuming unlimited connections or equating application replicas
with direct PostgreSQL connections.
[Official pooling guidance](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits).
Use safe EXPLAIN first; EXPLAIN ANALYZE executes the statement and needs authorization
for mutations or expensive work. This audit runs neither hosted load nor query analysis.

## Content worker capacity policy

The supported Content runtime is Linux Celery prefork, concurrency 2, prefetch 1, one
queue, separate Beat ([ADR-013](adr/013-linux-prefork-worker-execution-topology.md)).
The 50-active-intent admission cap is a safety policy sized to one reconciler batch,
not measured throughput ([ADR-012](adr/012-bounded-content-retry-policy.md)). Multiple
pools/replicas multiply capacity; no distributed provider budget or latency fairness
is claimed. Queue split, per-principal fairness, cap tuning and Data API capacity are
scale-triggered decisions that need measured contention and matching monitoring.
Re-qualify providers per workload before release claims; a free/router model is never
a production gate.

## Microservice extraction criteria

Extraction requires an accepted ADR and evidence of a specific constraint that cannot
be met adequately by monolith replicas, queues, batching or bounded adapters.
Growth alone is insufficient.

A candidate should demonstrate a material trigger such as:

- independently dominant sustained workload needing a distinct resource/runtime;
- measured fault isolation requirement not met by separate worker/API pools;
- deployment cadence independence with stable versioned contract;
- real security/data-access boundary requiring separately limited credentials;
- separate operational team/ownership and ability to run incidents independently.

Before approval also demonstrate:

- a stable business owner and explicit versioned API/event contract;
- no direct cross-service repository/table access;
- preserved or deliberately redesigned consistency/idempotency semantics;
- delivery/reconciliation plan for newly distributed state;
- observability, on-call, cost and rollback readiness;
- a quantitative comparison against a simpler monolith solution.

Content acquisition/preparation or AI transport *could* eventually be candidates if
those triggers arise; none is recommended for immediate extraction.
Assessment/learner/review's atomic application is a strong reason to keep them together
unless a separately approved consistency design proves equivalent safety.
Do not split them and casually replace one transaction with independently consumed events.

## Tooling independence

External agent tools, skills and plugins are never architecture or runtime
dependencies (see [agent toolchain](AGENT_TOOLCHAIN.md)).

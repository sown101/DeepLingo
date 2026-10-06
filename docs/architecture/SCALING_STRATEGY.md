# Modular-monolith scaling strategy

Status: canonical strategy; actions below are recommendations, not 6B-0 deployments.
No capacity numbers or production readiness are asserted without measurements.
See [audit debt](AUDIT_6B0.md) and [async boundaries](DATA_AUTHORITY.md).
The [async reliability record](ASYNC_RELIABILITY.md) distinguishes the
pre-6B-2B dispatch/claim baseline, development-deployed and live-proven delivery
intent, development-qualified worker recovery and still-proposed queue isolation. Hosted proof scope
is recorded in [ADR-010](adr/010-durable-content-work-delivery.md).
Active Flutter and React clients share API semantics, not learner authority or
runtime dependencies; see [frontend boundaries](FRONTEND_ARCHITECTURE.md).

## Measure before adding distribution

6B-2F current finding: all-slot Windows threads starvation is a **confirmed async
release blocker**, not merely an operational/provider-cost limit. B2-05 OPEN;
Async Reliability NOT COMPLETE. 6B-2F-C has audited process/client risks but awaits
owner selection at its historical reconnaissance checkpoint. The owner has now
finalized Linux + Celery prefork as supported Content runtime in6B-2F-C2;
Windows-native threads are NOT RELIABILITY QUALIFIED. Local lifecycle correction
and isolated P0/P1/P2/budget qualification PASS; no hosted rollout,
queue split or schema change. Ordinary scale debt remains separate.
[Corrective reconnaissance and decision gate](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/worker-execution-isolation-recon-v6b2fc.md).
[Current Linux prefork qualification/runtime](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/linux-prefork-corrective-report-v6b2fc2.md).

6B-2C lease/fencing and bounded expired-running recovery are deployed/live-qualified
ONLY on development sqlcckgdfxyrepqawahn. See [accepted ADR-011](adr/011-content-worker-lease-fencing.md).
Other environments require their own drained cutover/live gates; never mix old/new
Content workers. Proof-owned recovery services were stopped after cleanup.
Provider-cost/capacity and unsupported-pool time limits remain operational limits.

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

## Reliability sequencing

1. Preserve existing unique IDs/CAS/RPC application contracts during 6B-1.
2. 6B-2 separately designs DB-to-broker reconciliation/outbox and worker leases.
3. Test loss, duplicate delivery and recovery on real development Redis/workers.
4. Add queue/capacity separation only with matching operational monitoring.
5. Requalify providers per workload; never label openrouter/free as an attributable
   explicit-model production gate.
6. Validate SLOs on representative workloads before public-release claims.

These are proposals, not a broker/result-store/event-sourcing rewrite.
PostgreSQL remains product truth. Task status/return values are not completion authority.

## 6B-2E development safety policy (2026-10-01)

The original migration compile failure was rolled back. The separately authorized
corrective is now deployed only on development sqlcckgdfxyrepqawahn; 6B-2E-R real
cap race/worker/retry proofs and cleanup PASS. B2-04 CLOSED, ADR-012 ACCEPTED scoped.
[Current qualification and debt](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/admission-redis-recovery-report-v6b2er.md).

Keep the single queue without measured starvation; local defaults bound each pool
to concurrency 2/prefetch 1. Only a controlled supported time-limit pool bounds
stage calls as documented; multiple pools/replicas multiply capacity. No distributed
provider budget or guaranteed latency fairness is claimed. The deployed development PostgreSQL
admission cap of 50 active intents is one reconciler-batch safety policy, not measured
production throughput; reuse/handoff preserve already accepted work. Short serialized
count/admission never holds a transaction over external work. Real last-slot
concurrency proof passed; this is not a throughput/load or production release test.
[2E report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-report-v6b2e.md).
Queue split, per-principal fairness, cap tuning and Data API capacity remain measured
scale-triggered decisions. Source-metadata ingress before admission is operations debt.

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

Implementation/debugging, architecture/security review, release QA and UI review
capabilities may later help. Select optional tools in 6B-0B after architecture approval.
Do not make any external agent repository, skill convention or plugin an architecture
dependency. None is installed, cloned or added to requirements by 6B-0.

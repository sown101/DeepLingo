# ADR-012 — Bounded Content Retry and Admission Policy

## Status

ACCEPTED, 2026-10-01, scoped to authorized development sqlcckgdfxyrepqawahn.
6B-2E-R completed the remaining real admission/retry/poison/worker/broker gates;
B2-04 CLOSED there only. Not a public-release or infrastructure-uptime guarantee.
[Current qualification and residual debt](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/admission-redis-recovery-report-v6b2er.md).
Specializes [ADR-010](010-durable-content-work-delivery.md) and
[ADR-011](011-content-worker-lease-fencing.md), without replacing their contracts.

## Context

Celery retry headers reset on durable redispatch. Bounding self.retry alone does
not bound a generation; expired leases previously allowed unlimited reacquisition.
Broad exception retry and nested provider retries can repeatedly charge poison work.
One queue exists; no measured starvation or capacity supports additional topology.

## Decision

PostgreSQL owns a total claim budget per existing stage/generation: transcript 4,
preparation 3, including worker loss. Typed transient errors retry with DB-clock
60/120/240 or 60/120 delays; permanent and unknown errors terminate immediately.
No jitter absent synchronized-load evidence. Terminal intent/product projection
and safe metadata commit under current token/epoch fencing. Unknown write outcomes
reconcile rather than invoking an unkeyed fallback. Explicit authenticated eligible
retry creates a fresh generation; old terminal history remains unchanged.

Existing Beat republishes due intent IDs. Disable active-task Celery execution
retries and async nested extraction retries; preserve transport delivery retries.
Separate next_retry_at gates pending AND dispatched claims even after delayed ACK.
No schema, confidence, grounding or injection weakening and no provider fallback.

Keep one queue, explicit concurrency 2/prefetch 1, existing ACK/time limits.
Deployment must account for all pools and use supported hard-limit enforcement;
Windows solo is not such proof. Legacy dormant tasks remain outside the qualified
hot path. No distributed provider semaphore or exactly-once billing guarantee.

Use a service-wide 50-active-intent admission safety cap, based on one existing
reconciler batch rather than measured throughput. One short transaction advisory
lock precedes Video locks and serializes count/admission; no external call inside.
Reuse at cap is allowed. Atomic handoff cannot increase active count. New admission
at capacity rolls back Library/intent writes and returns safe 503. Source metadata
ingress before admission and replica-wide budgets remain separately scoped.

## Consequences

New forward-only nullable failure/due fields and private invoker RPC changes need
quiescent cutover: old executors must stop; zero running intents before migration.
Do not deploy new workers on old schema or restore the old failure writer afterward.
Static source tests are not PostgreSQL, security, Redis or process evidence.
Real due/exhaustion/explicit-retry/poison/broker/worker/cap-race/role gates passed on
the authorized development project. Other environments remain unqualified.
6B-2E-R isolated immediate publication with default 2s per-I/O socket/connect
bounds and no per-send retry; global Worker/Beat transport policy is unchanged.
This is not a total HTTP/DNS/DB deadline. Response-projection/network resilience
and supported hard-time-limit enforcement remain debt for separate qualification.
No workflow platform, DLQ, new scheduler, distributed module messaging or learner
pipeline change. Queue split, fairness and cap tuning require measured scale triggers.


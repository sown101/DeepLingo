# Async reliability and failure model

Current model for the Content background pipeline (video transcript ingestion and
learning-content preparation). Decisions: [ADR-008](adr/008-celery-postgresql-source-of-truth.md),
[ADR-010](adr/010-durable-content-work-delivery.md), [ADR-011](adr/011-content-worker-lease-fencing.md),
[ADR-012](adr/012-bounded-content-retry-policy.md), [ADR-013](adr/013-linux-prefork-worker-execution-topology.md).
Open items: [debt register](DEBT_REGISTER.md#async-reliability-content-worker).

Qualification scope: the full model was proven with real PostgreSQL, Redis, Celery
workers, Beat and fault injection **only** on the authorized development project
`sqlcckgdfxyrepqawahn` (6B-2B..6B-2F, completed 2026-10-02). Other environments need
their own cutover and gates. The original 6B-2A failure analysis (pre-fix state
machines, failure windows F1–F8, idempotency inventory) is
[preserved at commit 12eeee3](https://github.com/sown101/DeepLingo/blob/12eeee3/docs/architecture/ASYNC_RELIABILITY.md).

## Principles

- PostgreSQL holds product truth and durable work; Redis/Celery only transport
  intent UUIDs. Task return values and Celery task IDs are never product status.
- Delivery is at least once. Duplicate messages are expected and resolved by claims.
- External source/AI/broker calls run outside database transactions.
- Every async mutable effect and terminal result verifies current claim ownership in
  the same short transaction as the write.
- No exactly-once claim, no inter-module event bus, no generic workflow engine.
  Learner-state effects (Assessment application) are synchronous and not Celery work.

## Work intents

`v3.video_work_intents` holds one intent per Video, stage (`transcript`,
`learning_preparation`) and logical generation. States:
`pending -> dispatched -> running -> completed | failed`.

| Step | Mechanism |
|---|---|
| Admission | Library import/retry and the transcript intent commit in one service-only invoker RPC (`VideoWorkIntentRepository.admit`). |
| Admission cap | One advisory lock serializes count + admission; at 50 active intents a new admission rolls back and returns a safe 503. Reusing existing work is allowed at cap. |
| Immediate publication | After commit the API publishes the intent ID with per-I/O 2 s connect/socket bounds and no per-send retry (`modules/content/worker/dispatch.py`). Failure only records dispatch metadata. |
| Reconciliation | Celery Beat runs `deeplingo.reconcile_content_work_intents` every 60 s: recover up to 50 expired running intents, then republish up to 50 due pending/dispatched intents. |
| Claim | Worker claims with a server-generated token + monotonic epoch and a DB-clock lease (default 2100 s > 1800 s hard limit). |
| Handoff | Transcript completion and the preparation intent commit together (`complete_transcript`). |
| Explicit retry | An authenticated eligible learner retry creates a new generation; old terminal history is unchanged. |

## Retry and failure policy

- Total claim budget per stage/generation, counting worker loss: transcript 4,
  preparation 3. Recovery of an expired claim consumes an epoch.
- Transient typed failures are rescheduled with DB-clock backoff `60 * 2^(epoch-1)`
  seconds through `next_retry_at`; permanent and unknown failures terminate at once
  (`modules/content/worker/failure_classification.py`).
- Celery task-level retries and nested async extraction retries are disabled; durable
  redispatch is the only retry path.
- Unknown write outcomes are reconciled from authoritative state, never retried with
  an unkeyed fallback. Stale (expired or superseded) commits fail closed.
- Valid-owner intermediate content is reused on retry; stale work may repeat external
  cost but cannot become authoritative.

## Product status projections

`v3.videos.processing_status` (`pending`, `processing`, `transcript_ready`,
`learning_objects_ready`, `failed`) and `learning_status` (`not_started`,
`processing`, `ready`, `no_content`, `failed`) are learner-facing projections written
under the same claim fencing. `pending` or `not_started` alone does not prove broker
acceptance; the intent row does. Library maps both ready values to client `ready`.

## Execution topology

Supported Content runtime: Linux + Celery prefork, concurrency 2, prefetch multiplier 1,
one `celery` queue, early ACK, soft 1500 s / hard 1800 s, Beat as a separate process.
Child hard-kill replacement by the billiard parent bounds execution; network clients
are created per child after fork. Windows-native threads/solo are **not** reliability
qualified (API and unit-test development on Windows is fine). Commands and resource
lifecycle: [content worker runbook](../runbooks/content-worker.md).

## Remaining limits

- B2-03: broader synchronous content concurrency and partial visibility are not certified.
- B2-07: single queue and the 50-intent cap are safety policy, not measured capacity;
  replica-wide provider budgets and fairness are unmeasured.
- Parent/Beat crash supervision is deployment operations work. The development cloud
  deployment restarts crashed containers through Compose (`restart: unless-stopped`,
  `backend/deploy/compose.yaml`); no stronger supervision is qualified.
- Source metadata fetch happens before admission and is not bounded by the cap.
- Readiness, tracing and queue-age metrics are open (O08).

## Region preparation (M1 S2, 2026-10-19)

A third intent stage, `region_preparation`, prepares one study region and records readiness on
its `v3.video_region_preparations` row, never on the Video. It reuses claims, fencing, retry
budgets and recovery unchanged; see the "Region preparation stage" sections of ADR-010, ADR-011
and ADR-012. Development-qualified only at the database level (rolled-back transaction); no real
broker/worker proof yet.

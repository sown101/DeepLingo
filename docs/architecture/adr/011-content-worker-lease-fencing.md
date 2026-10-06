# ADR-011 — Content Worker Lease and Fencing

## Status

Accepted, 2026-09-30, after owner-authorized development qualification on
sqlcckgdfxyrepqawahn (unchanged migration, hosted version 20260930045104).
Real PostgreSQL/Redis/process gates, security, cleanup and regression passed.
B2-02 CLOSED on this development evidence only; no other environment or managed
deployment is certified. This specializes, not replaces,
[ADR-010](010-durable-content-work-delivery.md) and [ADR-008](008-celery-postgresql-source-of-truth.md).
See the [implementation and cutover/proof plan](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-v6b2c.md)
and [exact live report/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-report-v6b2c.md).

## Context

A durable dispatched intent can become permanently running after worker loss.
Resetting status alone lets a paused old process overwrite a successor. Transcript,
occurrence and enrichment writes happen before terminal readiness, so only fencing
the final status is insufficient. External work must remain outside transactions.

## Decision

Use Content-owned PostgreSQL claim UUID token + monotonic epoch, DB claimed/expiry
timestamps and a conservative static lease. Every active async mutable effect and
terminal success/failure verifies current nonexpired ownership inside the SAME short
transaction as the write. Lock Video then intent then content consistently. No task
ID, Redis lock, process kill or client field confers ownership.

The existing Beat reconciler recovers expired running intents in bounded batches,
retaining UUID/stage/generation and product processing. Recovery clears the old
token and makes the same intent pending/due; the existing dispatcher republishes.
Each delivery reacquires a new token/epoch. Early ACK and the durable dispatch path
remain unchanged. No heartbeat, generic workflow engine or second delivery authority.
PostgreSQL time is authoritative after lock acquisition. Lease expiry permits
recovery but does not prove worker death; stale commits fail closed.

Default lease 2100 seconds exceeds the explicit 1800-second hard execution limit
by 300 seconds. Shorter leases require explicit development/test proof configuration.
Unsupported pools can exceed task time limits; fencing still rejects expired writes.
This does not certify provider cost bounds or a managed recovery deployment.

## Consequences

Valid-owner intermediate content is reusable. Stale work may duplicate external
computation/cost but must not become authoritative. Claim-scoped occurrence allocation
and enrichment merge are transactional; broader synchronous content mutation races,
A09 activity materialization, poison policy, queue isolation and capacity remain debt.

Cutover must stop/drain old workers before migration and require no running intents.
The migration rejects a running-row cutover rather than inventing ownership. Old
unkeyed RPCs fail closed; rollback cannot reintroduce an unfenced worker. Hosted
stale transcript/preparation overlap and worker-death/Beat recovery proof passed
on authorized development. Proof TTL was process-only 15 seconds; fresh default
remains 2100 seconds, proof mode disabled. Proof-owned services were stopped.

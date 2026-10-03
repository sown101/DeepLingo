# 6B-2B hosted development live gate — 2026-09-30

## A. Verdict

**PASS WITH DEBT. B2-01 CLOSED on development evidence; B2-02 OPEN.**
The reviewed migration is deployed only to `sqlcckgdfxyrepqawahn`.
Real HTTP/PostgreSQL/Redis/Celery Worker/Beat gates passed. Proof-owned services
were stopped after cleanup. Source/AI adapters used explicit deterministic
fixtures; this does not qualify a live provider or a release deployment.

Evidence: [migration/cutover](durable-content-work-intents-migration-v6b2b.json),
[successful process proof](durable-content-work-intents-live-v6b2b.json),
[independent SQL/security verification](durable-content-work-intents-verification-v6b2b.json),
[exact broker cleanup](durable-content-work-intents-broker-cleanup-v6b2b.json).
The earlier [blocked preflight](durable-content-work-intents-live-preflight-v6b2b.json)
remains historical evidence.

## B. Pre-change Content async flow

Library admission preceded transcript publish; transcript readiness preceded
preparation publish. Both commit→publish gaps could lose accepted delivery.

## C. Durable work-intent design

Content-owned PostgreSQL intents commit with business admission and handoff.
Immediate publication follows commit; Beat automatically reconciles due work.

## D. Work-intent identity

Server UUID plus `video_id / stage / generation`; Celery task ID is operational.
The successful concurrent admission reconciled two requests to
`7953f2a4-4de4-4363-a52f-8021ce743782`.

## E. Generation semantics

Hosted transcript retry produced generations 1 (failed) and 2 (completed).
Hosted preparation retry produced generations 1 (failed) and 2 (completed),
reusing the existing exact LearningObject ID. Internal retry keeps its intent.

## F. Work-intent state machine

`pending → dispatched → running → completed/failed`. Publication/ACK failure
keeps pending/dispatched work recoverable. Running recovery is outside this round.

## G. Product-state vs execution-state separation

Video processing/learning readiness remains product truth. Lost publication
did not revert accepted work to business failure. Delivery state is separate.

## H. Database schema/constraints

Live schema verifies UUID primary key, Video FK, stage/state checks,
positive generation, unique Video/stage/generation, one active Video/stage,
and due partial index. Invalid stage/generation rejected with SQLSTATE 23514;
duplicate generation and second active generation rejected with 23505.

## I. Atomic admission implementation

Real concurrent PostgREST RPCs used two separate connections and a barrier:
one Library membership and one canonical intent. Both returned the same UUID.
A fixture with maximum historical generation forced integer overflow after
membership upsert; SQLSTATE 22003 rolled back the membership to zero.
The production import API returned 202 with membership plus persisted intent.

## J. Transcript→preparation atomic handoff

For Video `1f124015-23a1-4c42-8b51-d39f4c99fd79`, transcript intent completed and
preparation intent `3d665bd1-cda0-4e09-afd2-b65d31317aba` was created in the
same RPC transaction. Both timestamps equal `03:02:57.937398 UTC`.
Before recovery: transcript_ready, one transcript/segment, preparation pending,
no preparation dispatch receipt, no LearningObject.

## K. Immediate dispatch design

After-commit fast publication retained. Guarded faults were limited to declared
disposable UUIDs in a smoke process; production dispatch semantics were unchanged.

## L. Dispatcher implementation

One existing Content publication path sends intent UUIDs. It records operational
metadata after broker acceptance; missing receipt allows at-least-once re-publication.

## M. Reconciler implementation

Real hosted due filtering excluded a future intent. A limit-1 query returned
at most one row; production worker invocations scanned 2, 0, 1, 1, 0 rows,
all within the configured 50-row bound. Terminal intents were excluded.

## N. Automatic recovery scheduling

A real Beat process scheduled the production reconciler at approximately
60-second intervals. Worker starts occurred at 03:02:30, 03:03:27, 03:04:27,
03:05:27 and 03:06:27 UTC. The second tick skipped not-yet-due handoff work.
No manual enqueue was used for the successful recovery gates.

## O. Celery message contract

Before migration: no responding workers, no local Python/Celery/FastAPI service
processes, no queued or unacked messages across two broker inventories.
The final quiet-broker check had only its inspection connection. No old V3
Video-ID message existed to drain, so contract cutover was safe.
All proof messages carried intent UUIDs. No dual-contract adapter was added.

## P. At-least-once / duplicate-dispatch semantics

Intent `6c88b8d7-e242-416c-a8ba-17d6063bf42a` was published as two distinct
task IDs: `cefae432-8e11-4b79-ab4a-2be6fa44f43a` and
`ee5ead2a-ef79-4b2a-81e3-c860dd52b828`.
One claim succeeded; the held delivery later returned not_claimed.
One transcript, one segment and one LearningObject remained, with no regression.
This certifies the current claim boundary, not stale-worker fencing.

## Q. API behavior on broker failure

Lost initial publication returned accepted HTTP 202 and retained pending work.
The API process was then terminated and restarted; PostgreSQL intent survived.
No broker message existed before starting Beat recovery.

## R. Retry behavior

Both authenticated transcript and preparation retry endpoints passed against
hosted DB. A new explicit generation was admitted atomically; previous failed
intent became terminal. Wrong-owner retry was rejected with 404.

## S. Historical data/cutover behavior

The migration created zero historical intents. Full-row fingerprints for Video,
Transcript, Segment, Concept, LearningObject and Library matched before apply,
after apply and after all fixture cleanup. Historical counts remained
4 Videos, 4 transcripts, 504 segments, 28 Concepts, 28 LearningObjects and
3 Library memberships. No blanket pending/not_started backfill occurred.
Delivery guarantees start with admission under the new contract after cutover.

## T. Security/RLS/grants

RLS is enabled. All four RPCs are SECURITY INVOKER with an empty search_path.
Anon/authenticated have no intent mutation or RPC execution privileges;
service_role has the required narrow grants. Function body hashes match the
reviewed source. Anonymous API-key-only requests return 401/SQLSTATE 42501;
authenticated direct table/RPC requests return 403.
User B could neither read nor retry User A's Library item (404).
Intent DTOs were not added to product APIs.

Security advisor INFO for RLS with no policies is intentional deny-client
access. Existing pg_trgm placement, public.mv_video_stats and Auth password
protection warnings remain outside this round.

## U. Backend production changes

No additional production code or configuration changes during live proof.
The exact existing migration was applied. Source, AI and fault instrumentation
exist only in guarded smoke scripts.

## V. Frontend changes

None. Flutter/React production contracts and authority were unchanged.

## W. Database migration

Source: `20260929110100_durable_content_work_intents_v6b2b.sql`.
Unchanged SHA256:
`0eb4e285038d7fad8ad60fd980fdfe54a7a8ab3cbd1c4cc1c2a6b984808aa663`.
Applied only on development `sqlcckgdfxyrepqawahn`.
The migration tool assigned hosted history version `20260930023920`,
name `durable_content_work_intents_v6b2b`; the local reviewed file was not renamed
or rewritten. Schema, constraints, indexes, functions, grants, RLS and history
were verified directly on hosted PostgreSQL.

## X. Files created

Three guarded backend scripts: broker inventory, live process proof and exact
fixture-retry cleanup. Redacted JSON evidence includes migration, successful
proof, two failed diagnostic attempts, independent verification and broker
cleanup. [ADR-010](../../../../docs/architecture/adr/010-durable-content-work-delivery.md)
was created after the gates passed.

## Y. Files modified

This report, the existing implementation/runbook, ADR index and canonical
Architecture/Data Authority/Scaling/Async Reliability/Audit records.
No unrelated dirty-worktree changes were overwritten.

## Z. Focused tests

After live proof and cleanup: **148 passed, 16 warnings in 4.61s**.
Included durable intent/dispatcher, Library, ingestion/preparation, V3 auth
and legacy-authority tests.

## AA. Full backend regression

`venv/Scripts/python.exe -m pytest test -q -rs`:
**1197 passed, 6 skipped, 16 warnings in 10.83s**.
The six skips are opt-in live semantic-provider tests, outside this workload.
Existing pytest-asyncio fixture-scope, Pydantic/gotrue/FastAPI deprecations remain.
No frontend full regression was required.

## AB. DB concurrency proof

PASS. Two actual concurrent connections/RPCs, one canonical intent/membership,
same UUID returned. Transaction rollback after membership mutation was also
proved, along with hosted uniqueness and active-generation rejection.

## AC. Lost-initial-dispatch proof

PASS. Video `59e38184-1ef2-43da-9a90-4c1a6c306a59`:
admission at 03:01:05.471576 UTC; post-commit publish suppressed, no broker message;
API exited. Beat/reconciler published intent
`1ca3f25d-6617-4894-93b2-5fc6042e461b` at 03:02:32 UTC.
By 03:02:47 UTC, transcript/preparation intents completed and learning was ready
with one exact persisted occurrence.

## AD. Transcript→preparation lost-handoff proof

PASS. The atomic handoff in J committed at 03:02:57.937398 UTC.
Publication was deliberately suppressed at 03:02:59, and prep stayed pending
with no successful broker receipt. Beat/reconciler republished at
03:04:28.224483 UTC as task `f205a776-ff0e-4f26-8e0a-c10cbbc51c32`.
Preparation reached ready at 03:04:49.869592 UTC. No manual publish.

## AE. Duplicate-publication proof

PASS. Redis publication at 03:04:59.844959 UTC succeeded; API exited with code 86
at 03:05:00.457275 before durable dispatch ACK. Intent remained pending.
The first delivery was held before the production claim.
Beat republished at 03:05:28.935114; the second delivery completed one claim.
Learning reached ready by 03:05:40; released first delivery got not_claimed
at 03:05:41.443030. No second canonical content/admission was created.

## AF. Hosted Redis/Celery proof

PASS on the originally verified broker:
`redis-12876.c1.ap-southeast-1-1.ec2.cloud.redislabs.com:12876/0`.
Environment and URL fingerprint matched earlier development preflight;
DNS resolved 54.179.161.166 and authenticated PING succeeded outside sandbox.
FastAPI, worker and Beat were separate proof-owned processes importing the
same 6B-2B production contract.

Two earlier smoke attempts recorded concurrent HTTP ReadError while using a
shared PostgREST session in a threaded harness. Both failed and were cleaned;
their evidence is retained. The successful harness serialized business execution
to match the documented Windows solo worker, with two delivery threads solely
to hold one pre-claim message. External source/AI ports were deterministic.
Arbitrary threaded-worker safety and live provider availability are not certified.

## AG. Cleanup

PASS. All three attempts were cleaned: six Auth learners, eighteen exclusive
Videos with their Library/transcript/segment/LearningObject/intent rows, and
three exclusively created Concepts. Independent hosted SQL found zero fixture
residue, zero work intents and unchanged shared-content fingerprints.
Only recorded proof-owned processes were stopped.

Four pending retry receipts from failed diagnostic attempts were individually
matched by task UUID and deleted fixture intent, restored using the broker
transport, then drained by a proof-owned worker to not_claimed.
Remaining queued/unacked counts are zero; no queue purge, global visibility
change, migration revert or shared-content deletion occurred.
This receipt drain was cleanup after the successful gates, not manual recovery
publication used as evidence.

## AH. Documentation changes

Canonical documents now distinguish the development-deployed contract from
historical 6B-2A inventory and next 6B-2C targets. The operational runbook states
that Beat must run alongside workers and future cutover must inspect old messages.
Proof-owned services are stopped; managed deployment elsewhere remains unverified.

## AI. ADR-010 status

**ACCEPTED.** PostgreSQL durable Content intent, atomic admission/handoff,
post-commit Celery dispatch, at-least-once transport and automatic reconciler.
Worker lease/fencing remains 6B-2C.

## AJ. B2-01 status

**CLOSED on authorized development evidence.** All ten live closure conditions
passed, including both loss windows, real Beat/Redis/worker recovery,
duplicate delivery, historical preservation, security and clean cleanup.

## AK. B2-02 status

**OPEN.** No worker lease, heartbeat, expiry, stale-worker fencing or
stranded-running recovery was implemented or claimed.

## AL. Remaining reliability debt

Worker death after running and stale completion/content-write races remain.
Beat availability is an operational prerequisite. Provider qualification,
arbitrary worker concurrency, capacity, queue isolation, TLS/backpressure,
legacy startup/security-advisor warnings and other previously scoped debts
are unchanged. Staging/production rollout is not certified by development proof.

## AM. Recommended next task

**6B-2C — Worker Lease, Fencing & Stranded-Processing Recovery.**
Recommended only; not begun. B2-01 CLOSED, B2-02 OPEN.

# 6B-2C — Content worker lease and fencing

Status 2026-09-30: **PASS on authorized hosted development**.
The unchanged reviewed migration is deployed only on sqlcckgdfxyrepqawahn;
real claim/recovery races, worker death, Beat recovery, stale success/failure
overlap, retry, security and cleanup passed. B2-01 and B2-02 CLOSED on this
environment-specific evidence. Proof-owned services were stopped; no release
or other-environment deployment claim.
See the [A-AQ report](content-worker-lease-fencing-report-v6b2c.md).

## Historical 6B-2B boundary and change

The pre-6B-2C development contract was pending/dispatched → running → completed/failed.
`claim_video_content_work` locks Video then intent and moves product state into
processing, but originally returned only intent identity. The original completion
RPC, direct intent finish, transcript/segment upserts and JSONB enrichment did not
verify a worker token. A running intent was excluded from dispatch indefinitely.
Internal Celery retry reset the same intent/generation; explicit authorized retry
admitted a new generation. Task payload remains one intent UUID, never Video ID.

The development-qualified 6B-2C implementation gives each claim a DB-generated UUID token and a
monotonic bigint epoch. Epoch also counts execution claims; a second execution-attempt
column would be redundant. Claimed_at and lease_expires_at use PostgreSQL
clock_timestamp(), including after waiting for locks. A recovery_count records
expired-running recovery, distinct from handled provider retries.

Default static lease: 2100 seconds, explicit task hard/soft limits: 1800/1500 seconds.
This leaves 300 seconds beyond the supported hard-limit execution window. No heartbeat.
Celery solo/threads/unsupported platforms cannot be assumed to enforce time limits;
an overlong process still loses write authority at expiry. Safety therefore does NOT
depend on the process actually dying. Deployment must select a time-limit-capable
pool for execution/cost bounds, or accept overlapping compute after expiry; no
unmeasured maximum provider workload or arbitrary-threaded-client safety is claimed.
See [Celery time-limit documentation](https://docs.celeryq.dev/en/v5.4.0/userguide/workers.html#time-limits).

`CONTENT_WORK_LEASE_SECONDS` defaults to 2100 and cannot be lower without
`CONTENT_WORK_SHORT_LEASE_PROOF=true`, allowed only in development/test. Proof TTL
will be explicitly 15 seconds in task-owned subprocess environment, never .env.
The service-only claim RPC accepts that TTL; clients have no EXECUTE privilege.
There is no runtime environment guess inside PostgreSQL: deployment config owns TTL.

## Short transactions and write audit

All execution mutations acquire Video → intent → content locks. Ownership checks
require running, expected stage, matching non-null token/epoch and unexpired DB time.
An expired token fails even before a reconciler takes ownership. SQLSTATE DL001 maps
to StaleContentClaim. Workers return stale_claim without trying unfenced failure.
Recovery and claim serialize on the same Video/intent locks; no lock spans HTTP/AI.
Each intermediate commit is fenced, NOT a single minutes-long stage transaction.

| Effect | Active worker path | Protection |
|---|---|---|
| Product processing transition | claim_leased_content_work | Video/intent lock + new identity, atomic |
| Transcript track | write_claimed_transcript_track | fenced same-Video/original-language write |
| Segment batch | write_claimed_transcript_segments | fenced same-Video batch; existing span/text triggers retained |
| Romanization batch | write_claimed_segment_romanizations | fenced source chain |
| Translation | not requested by async worker | async execution rejects target_language; synchronous path unchanged |
| Channel/Video metadata | API prepare_video before admission | not a worker execution effect; unchanged |
| Dictionary reference | NoopDictionaryProvider, existing reads | async adapter rejects new dictionary writes |
| Shared Concept | resolve_claimed_concept | fenced insert-or-reuse; no overwrite on semantic identity conflict |
| Concept/reference link | link_claimed_concept_reference | fenced insert-or-reuse, no mutable relation overwrite |
| Occurrence | resolve_claimed_occurrence | fenced Video/segment lock; recheck span; allocate ordinal from current DB; reuse exact ID |
| Enrichment | enrich_claimed_occurrence | fenced LO lock + merge only incoming language into current JSONB |
| Transcript success/handoff | complete_claimed_transcript | fenced Video + terminal intent + prep admission in one transaction |
| Preparation success | complete_claimed_preparation | fenced product readiness + terminal intent in one transaction |
| Either-stage failure/retry | fail_claimed_content_work | fenced product + failed OR pending intent; never status-only failure |

Valid-owner partial content remains durable and can be reused by its successor.
Content committed before ownership loss is not rolled back merely because the
worker later dies. No stale mutable write after ownership loss is permitted by
the new worker path. A09 activity materialization is unchanged. Concurrent trusted
synchronous content writes and legacy task invocation are NOT certified by this
claim-scoped slice: do not run competing unfenced mutation workflows on fixtures.
Their broader consistency/capacity debt is not silently closed.

## Recovery, retry and security

The existing Beat task now calls recover_expired_content_work(limit=50), then
the existing dispatcher reconcile_due(limit=50). Recovery discovers running leases
using DB time, skips busy Video locks, rechecks current intent under lock, clears
token/lease, increments recovery_count and sets pending/due. UUID, stage, generation
and product processing are retained. Reclaim creates a new token and increments
epoch. Two scanners can discover the same row, but only one transition succeeds.
No second publisher, client recovery scan, Redis lock or generic workflow engine.

Handled internal failure uses the same fenced transaction to release ownership
and set the original intent pending with a DB due time. Celery self.retry remains
60/120/240 or 60/120 seconds according to the existing stage retry limit. Every
delivery reacquires a claim; no old token travels in a Celery retry payload.
If retry publication fails, Beat finds pending work. Dispatched next_dispatch_at
is a republication timer, NOT a delivery eligibility lock. Early ACK is unchanged.
Repeated worker death has no new poison/DLQ policy; duplicate external cost remains.

All 13 new functions are SECURITY INVOKER, empty search_path, explicit service_role
EXECUTE only. Existing intent RLS/client-deny grants are not weakened. The three old
unkeyed execution RPCs retain fail-closed bodies and lose service-role EXECUTE.
Privileges follow [Supabase function guidance](https://supabase.com/docs/guides/database/functions).
No claim fields are added to frontend DTOs. Intent UUID alone cannot commit effects.

## Migration and cutover preflight — executed on authorized development

Forward-only source: `20260930040000_content_worker_lease_fencing_v6b2c.sql`.
SHA256: `4413c98a2a84b3be80191f7a37bc1be59749d79ca4bde18c97233c6f0a6705db`.
Adds claim_token UUID, claim_epoch bigint default 0, claimed_at timestamptz,
lease_expires_at timestamptz, recovery_count bigint default 0; nonnegative counters,
running ownership CHECK, running-lease partial index. No historical UPDATE/backfill,
no new intent state, no changed content ID/generation or learner relationship.
Existing admission RPC remains unchanged. Applied 6B-2B source hash stays
`0eb4e285038d7fad8ad60fd980fdfe54a7a8ab3cbd1c4cc1c2a6b984808aa663`.

The Supabase CLI is not installed/cached, so this file was authored directly using
the repository timestamped forward-only convention; no dependency was installed.
Docker daemon/local PostgreSQL/SQL parser are unavailable. SQL structure guards
are NOT a PostgreSQL compilation/execution check. Hosted verification is required.

After explicit owner approval for 6B-2C, only development sqlcckgdfxyrepqawahn:

1. Recheck exact project/environment, broker endpoint/fingerprint, migration hash
   and absent migration history. Capture schema/grants and full-row fingerprints.
2. Inspect all active/reserved/scheduled/retry/queued/unacked Content messages.
   Coordinate approved quiescence of Content producers, old workers and Beat.
   Do not kill unrelated services or purge queues. Complete controlled drain first.
3. Require ZERO running intents. The migration itself fails if one exists rather
   than fabricating worker ownership. Any existing stranded running row is an
   explicit blocker requiring owner-approved remediation, not an automatic rewrite.
   Also verify no transcript/preparation Video is processing through an unfenced
   synchronous/legacy workflow before resuming accepted work.
4. Pending/dispatched UUID messages can remain durable only after all old executors
   are stopped; they are same-intent payloads. Deploy the leased worker and Beat
   together. Never operate mixed old/new Content workers. Verify nullable claim
   fields on historical terminal rows and zero-token pending rows remain valid.
5. Apply unchanged reviewed file only, verify all signatures/bodies/grants/RLS,
   indexes/checks and original content/history fingerprints. Stop/report on failure.
6. Do not downgrade to an unfenced worker after apply. Forward-fix or pause Content
   execution, retaining durable pending work. An old claimed process could still
   have direct repository writes; RPC revocation alone does not make mixed rollout safe.

## Exact hosted fault procedure and cleanup plan — authorized and executed

The guarded [worker actors](../../../scripts/content_lease_fault_harness_v6b2c.py)
provide process-death and pause/resume instrumentation, not authorization or fixture
provisioning. A controller must create exclusive IDs, retain their manifest, perform
all SQL audits and stop only its own Popen processes. Harness requires the exact
project ref, development environment, authorized_round=6B-2C, matching broker URL
SHA256 and explicit proof TTL. Config contains no keys/tokens.

Use two independent PostgREST connections and a barrier for single-claim race;
exactly one claim succeeds. After real expiry, race two recovery RPC callers:
exactly one recovery transition, same generation, then new token/epoch on reclaim.
Before expiry, duplicate message must not get a second owner. Try every new RPC as
anon/authenticated, null/random/wrong old token, wrong epoch and cross-Video object.
Clients must be denied; owner mismatch must not alter persistent content.

For each transcript/preparation stage, create fresh exclusive Video/Library/intent
through canonical admission. Preparation fixture must already have a trusted track
and exact segment. Start only Worker A first, then start B and Beat AFTER A's hook
and durable claim are audited. Worker commands, in task-owned hidden subprocesses:

```text
venv/Scripts/python.exe scripts/content_lease_fault_harness_v6b2c.py worker A config.json
venv/Scripts/python.exe scripts/content_lease_fault_harness_v6b2c.py worker B config.json
venv/Scripts/python.exe scripts/content_lease_fault_harness_v6b2c.py beat B config.json
```

Config: project_ref, authorized_round, broker_fingerprint, lease_seconds=15,
video_id, intent_id, fixture_nonce UUID, unique alphabetic word, fault, optional fault_rpc.
Video metadata must match fixture_round=6B-2C and fixture_nonce before actors start. Env only
for these children: CONTENT_WORK_LEASE_SECONDS=15, CONTENT_WORK_SHORT_LEASE_PROOF=true.
Beat stays at the production 60-second interval. Use separate solo processes
with separate clients; no threads/shared-session assumption. Hooks are fixture-only.

| Gate | Fault/hook | Required real persisted result |
|---|---|---|
| W1/W2 | after_claim_death → os._exit(86) | running and product processing committed; PID dead; Beat expiry/republication; B new epoch completes |
| W3 | external_death | death inside deterministic source/extraction call; same automatic recovery |
| W4 | before_write_death, target segments/enrichment RPC | computed result lost before fenced DB effect; B completes |
| W5 transcript | before_write_pause + write_claimed_transcript_segments | A waits after external work; Beat/B completes different text; release-A; A gets DL001; B segment/track/status/handoff unchanged |
| W5 preparation | before_write_pause + enrich_claimed_occurrence | A computes A meaning; B commits B meaning; release-A; A DL001; enrichment/LO IDs/readiness unchanged |
| stale failure, both stages | late_failure_pause at same RPC | after B completion release-A raises guarded exception; failure RPC itself reaches DB and is rejected; no success→failed regression |
| W6 | two independent recovery callers + two claim callers | repeat-safe transition, one new owner, no duplicated intent/generation |

For W1/W2 claim and processing are ONE transaction, not separate death windows.
No manual DB timestamp/reset/requeue, operator dispatcher call or shortened Beat
tick counts as automatic recovery. Record DB timestamps, epoch, token fingerprints,
generation, lease/recovery counts, actual PIDs, task IDs and final counts before cleanup.
Paused A has a 600-second release deadline; controller must release only after B's
authoritative result is verified. Capture every rejection. Re-run 6B-2B publication
loss regression as part of live acceptance if its harness is adapted to the new
claim contract; the historical 6B-2B harness alone is not a 6B-2C proof runner.

Audit all own Videos/intents/transcripts/segments/romanizations/Concepts/LOs/Library
rows, exact occurrence IDs and per-language diagnostics. Expect one logical intent
per stage/generation, one winning content identity and one downstream admission.
Capture shared-content fingerprints before/after. Delete only manifest-owned learner
associations/auth fixtures and exclusive fixture content; never delete a shared
Concept unless reference audit proves it is exclusive. Revoke sessions before Auth
user deletion. Drain only exact own residual task IDs to no-op after intent cleanup,
never purge a queue. Stop only recorded own PIDs; independently verify DB/broker
residue and unchanged shared fingerprints, then rerun focused/full backend tests.

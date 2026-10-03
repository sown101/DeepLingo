# 6B-2E — Development qualification and historical live runbook

CURRENT 6B-2E-R: **PASS WITH DEBT**, development sqlcckgdfxyrepqawahn only.
Corrective already installed, history20261001053159; DO NOT replay either migration.
Remaining live gates and final DB/Auth/Redis cleanup PASS; B2-04 CLOSED and ADR-012
ACCEPTED scoped. [Current timings, gates and residual debt](admission-redis-recovery-report-v6b2er.md).
The readiness/approval statements and planned steps below are historical checkpoints,
not current deployment instructions or authorization for another environment.
6B-2F is recommended, NOT STARTED.

## Historical preparation and interrupted checkpoints

HISTORICAL 6B-2E-C CANDIDATE: [corrective compile/requalification report](content-retry-corrective-report-v6b2e.md).
New artifact 20261001115831_content_retry_policy_v6b2e_corrective.sql, FINAL SHA256
2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7.
Isolated PostgreSQL compile/behavior/race PASS; READY FOR HOSTED RE-APPLY, not deployed.
NEW filename/hash approval required. For the planned cutover below substitute ONLY
this corrective file; never execute historical failed file or unfiltered db push.
Host schema still pre-2E; B2-04 OPEN and ADR-012 PROPOSED. Original failure remains history.

UPDATE: subsequent owner-authorized unchanged apply failed SQLSTATE 42601 and
fully rolled back; [current live report](content-retry-policy-live-report-v6b2e.md).
The original file below must NEVER be reapplied; use the separately reviewed
corrective artifact only after new approval. Historical local checkpoint and planned gates follow.

2026-10-01. **BLOCKED AT LIVE GATE.** No hosted read/write, migration apply,
fixture provisioning, Redis operation, live provider invocation or service startup
was performed for 6B-2E. Earlier approvals do not carry forward. Code must NOT be
started against the older hosted schema or mixed with 6B-2C executors.

## Reconfirmed baseline

| Active task | Actual pre-change execution retry | Durable counter / failure gaps |
|---|---|---|
| transcript | bind task max_retries=3; self.retry 60/120/240; no autoretry or jitter; soft/hard 1500/1800 | claim_epoch and recovery_count persisted, but Celery retries header alone bounded handled failures. Beat redispatch resets header to zero; recovery unlimited. ContentIngestionError retryability + broad unexpected exceptions retried. |
| preparation | max_retries=2; self.retry 60/120; no autoretry/jitter; same limits | all exceptions and failed outcomes retried; extraction also retries provider internally. Enrichment/provider causes can be reduced to generic failed outcome. |
| reconciler | every 60 seconds, recover 50 then dispatch 50 | no independent execution retry policy; delivery repair scans pending/dispatched and excludes terminal rows. |

Both product statuses were projected atomically through fenced failure RPC. Redis
publish failure retains durable eligibility; dispatch receipt retries are delivery,
not executions. Default transport publish retries are distinct from stage retries.
Five legacy tasks remain registered: process_video_async (3, exponential),
process_video_v3_async (3, exponential), analyze_subtitle_ondemand (2, 10 seconds),
prewarm_video_analysis (catches batch failures), sync_channel_videos_task (stub).
Two dormant legacy services still call .delay, but no mounted HTTP producer reaches
them. External/manual callers cannot be ruled out; registration/business code retained.

## Minimum selected policy

- One total execution budget per existing intent/generation: transcript **4 claims**,
  preparation **3 claims**, matching existing initial execution + retry allowance.
  Durable `claim_epoch` includes worker death and every reacquisition; no second
  attempt counter or generation bump on infrastructure retry.
- Transient typed timeout/network, known provider 429/temporary HTTP errors and
  known temporary SQLSTATE/Data API errors: bounded 60/120/240 (transcript) or
  60/120 (preparation). No jitter until synchronized-retry load justifies it.
- Permanent trusted validation/source/invariant/configuration failures: terminal
  immediately; unknown: terminal immediately, not guessed transient. Unknown and
  exhausted transient work permit existing owner-authorized explicit product retry;
  known permanent failures do not. Old terminal generation stays unchanged.
- Sole execution scheduling authority: PostgreSQL budget + due time. Celery task
  retries disabled for these two stages; no ETA/countdown survival dependency.
  Existing Beat discovers due same-generation work; leases recover lost owners.
- `next_dispatch_at` is the existing publication timer. Separate nullable
  `next_retry_at` gates **pending and dispatched** claims, preventing an old/duplicate
  message or delayed ACK from executing before backoff. A stale dispatch ACK may
  delay rediscovery up to the existing 300-second republication timer, but cannot
  erase eligibility, overwrite terminal state, or bypass the retry due time.
- Terminal failure atomically updates intent + existing product `failed` state.
  Intent records safe allowlisted failure_class/code, last_error_at, counts and due
  time. Public processing code remains processing_failed; learning preparation code
  preparation_failed. No full errors/provider bodies/claim tokens in client DTOs.
- Async factory propagates typed provider failures, sets extraction inner retries
  to zero and keeps strict provider/grounding/schema validation. Synchronous consumers
  retain their existing behavior. Valid partial effects remain fenced and reusable.
  Structured schemas, thresholds, prompts, learner assessment/review and A09 unchanged.

## Queue and pressure decision

**KEEP SINGLE QUEUE**, with explicit bounded defaults: worker concurrency 2,
prefetch multiplier 1, unchanged early ACK and task time limits. One current claim
per intent means one poison job cannot occupy both slots on a supported time-limit
pool; between failed attempts it occupies neither. This does not promise latency
fairness across an entire AI backlog or cap aggregate concurrency across replicas.
Use one controlled Content worker pool for V1; deployment must account for every
pool/process. Do not run dormant legacy workloads in the qualified hot path.

Admission safety cap: **50 active intents service-wide**, based on one existing
reconciler batch, not measured production throughput or account tiers. Service-only
admission acquires one short transaction advisory lock **before Video locks**;
count + original admission/business write stay atomic. Existing/reused accepted work
is allowed at the cap. Atomic transcript handoff replaces a running transcript with
at most one preparation (net active count non-increasing), so does not consume a new
slot or reject already-accepted work. No provider/network call inside this lock.
Concurrent admission must prove exactly one remaining slot; cap errors roll back
Library/new-intent writes and return safe HTTP **503 / content_backlog_full**.
Global Video/source metadata may have been prepared before admission; those rows are
not proof of accepted work. Ingress/source-metadata request pressure remains 6B-4.

No Redis queue-length authority, distributed provider semaphore, DLQ, new scheduler,
autoscaling platform, pricing tiers or exactly-once billing. Preparation makes serial
provider calls per execution; two process slots bound their simultaneous calls in
the documented single-pool deployment. Data API use scales with replicas × worker
slots and per-segment/object reads. Sustainable DB/provider capacity is unknown and
must be measured in 6B-5. Solo/threads do not certify hard-limit enforcement;
supported prefork/time-limit-capable deployment is required before cost/capacity claims.
Separate queues are scale-triggered if queue age/runtime measurements demonstrate
transcript starvation; task counts alone are not evidence to split them.

## Prepared migration — not executed or PostgreSQL-compiled

[20261001041627_content_retry_policy_v6b2e.sql](../../../supabase/migrations/20261001041627_content_retry_policy_v6b2e.sql).
SHA256 `81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e`.
Four nullable columns: failure_class, failure_code, last_error_at, next_retry_at;
one safe metadata CHECK. Replaces claim/recovery/admission RPC bodies, adds
record_content_work_failure, and retires the old retry-delay failure writer with
fail-closed body and service-role revocation. Existing claim token/epoch/lease,
intermediate-write fencing, generation constraints, dispatch architecture and A09
are preserved. No historical rewrite/backfill, new index or learner policy.

Supabase CLI and local PostgreSQL/parser are unavailable. The migration uses the
repository timestamped forward-only convention as in 6B-2C; no dependency installed.
Source-structure guards are **not** SQL compilation, permission or concurrency proof.
Supabase skills informed narrow invoker privileges and short transactions, not live
authorization or ad-hoc schema iteration. Proposed ADR-012 is pending live qualification.

## Exact future preflight/cutover (requires new owner permission)

1. Obtain explicit approval for the exact migration/hash, ONLY development
   sqlcckgdfxyrepqawahn, learner + exclusively-created content fixtures and real
   broker/worker/Beat fault proof. No prior task approval is reused.
2. Independently verify environment/ref and intended development Redis endpoint,
   TLS/auth/fingerprint without printing credentials. Inspect active/reserved/
   scheduled/retry/queued/unacked tasks and old countdown messages. No blind purge.
3. Coordinate approved producer/worker/Beat quiescence; do not kill external PIDs.
   Require zero running intents and no unfenced processing workflow. Existing
   pending/dispatched UUID messages can remain only after every old executor stops.
   Confirm active count and historical claim epochs; do not normalize old rows.
4. Run [read-only schema preflight](../../../scripts/preflight_content_retry_policy_v6b2e.sql).
   Verify 2B/2C/2D histories, reviewed function signatures/hash/grants, intent schema,
   generation/due/lease constraints, RLS, READ COMMITTED and migration absence.
   Capture all historical relationship counts/full-row shared-content fingerprints.
   Stop on assumption mismatch. Snapshot full current function bodies for comparison.
5. Apply unchanged reviewed file only after approval. On failure stop, preserve
   evidence; no ad-hoc fix/rewrite. Verify four columns/CHECK, five function bodies,
   invoker/empty search_path, RLS/private grants, old RPC denial and history/hash.
6. Deploy new API+worker+Beat together; never run mixed versions. No rollback to the
   old budget writer. Forward-fix or pause execution while durable work remains.
   Use deterministic source/provider ports in proof-process composition only.
   Real API/JWT/PostgreSQL/Redis/Celery/Beat, unchanged 60-second Beat tick.

## Proportional live gates — not run

Use temporary learners and exclusively tagged Video fixtures, IDs/nonces recorded
before mutation. No external LLM needed. Fixture providers return valid existing
schemas or inject typed failures; don't fake persistence or completion. Audits contain
only IDs/statuses/counters/timestamps/hash/PIDs, never full hidden outputs/tokens.

| Gate | Injection / observable proof |
|---|---|
| E1 transient | 429 or timeout on first actual transcript/preparation execution, then valid result. Same intent/generation, epoch 1→2, new token, next_retry_at >= last_error+60. Actual Beat re-publication, one canonical effect. Inject duplicate while dispatched and not-yet-due: no claim. |
| E2 permanent / unknown | Malformed structured output / trusted validation or unexpected bug. First execution terminal; safe intent metadata/product failed; several Beat ticks produce no new execution. |
| E3 exhaustion | Always transient through 4 transcript / 3 preparation claims. Exact epochs, original generation, terminal product+intent, no running residue or further automatic execution. Include repeated worker-loss exhaustion. |
| E4 explicit retry | Existing authenticated owner retry after exhausted/unknown failure → new UUID/generation, epoch 0 before acquisition; old failed row full hash unchanged. Wrong-owner 404; permanent retry ineligible. |
| E5 poison vs healthy | Admit poison and healthy fixtures concurrently; poison yields capacity between due attempts, healthy finishes before poison exhaustion. Capture actual worker timeline, not model-only simulation. |
| E6 broker loss during retry | Commit pending/due failure; controlled fixture publisher raises temporary broker error, no accepted receipt. Process restarts; real Beat later publishes same intent and succeeds. Do not shut down shared Redis or edit DB due times. |
| E7 worker loss during retry | After a handled transient retry, kill ONLY proof-owned actor after claim epoch 2 commits; use existing explicit development-only short lease process config. Natural expiry + Beat recovery preserves identity, spends same budget, new token; stale write rejected. No manual requeue/timestamp/reset. |
| E8 admission race | With 49 fixture-only active intents and producer/Beat/worker quiesced, barrier two independent authenticated connections admitting distinct new jobs: one accepted, one 503; total 50, rejected membership/intent absent. Same accepted resource reuse at 50 succeeds. Wrong-owner/extra-field authority rejected. Do not fill a shared live backlog without approval. |
| E9 security | Real anon/authenticated RPC/table calls denied; old fail_claimed_content_work denied even service role. Current-token failure works; stale/null/wrong-epoch failure cannot write. Failure metadata remains client inaccessible. |

E8 can be done without processing those 50 jobs: exclusively admitted fixture rows
are audited and deleted only after the cap proof, not counted as successful execution.
Do not reduce production cap/budget/backoff for a quicker test. E7 short lease is the
existing explicit development proof capability, not a new production lease policy.
Queue routing topology unchanged; verify production names/default routing but no
queue-isolation certification is claimed. One supported pool's hard-limit/fairness
proof and combined startup matrix remain 6B-2F, not silently certified by Windows solo.

## Audit / cleanup / regression

Save full redacted durable audits before cleanup: Video + intent UUID/stage/generation,
state, claim_epoch/recovery_count, token fingerprints, due/error/completion timestamps,
failure_class/code, product projection, provider calls, canonical rows/effect hashes,
task IDs and exact actor PIDs. Check no duplicates, no old-generation mutation and
no pedagogical rows. Preserve full-row shared fingerprints before/after.
Cleanup ONLY manifest-owned learners/associations/intents and exclusive fixture
content; check Concept references before deletion. Shared content untouched. Revoke
fixture Auth sessions before deletion; verify all residue zero. Stop only owned PIDs,
drain only exact residual fixture messages as no-op if necessary, never purge.
Migration stays installed. Re-run focused + full backend after live cleanup.

## Remaining debt / closure rule

6B-2E/B2-04 **OPEN until these real gates pass**. B2-01/B2-02/A09 keep their
prior development closures, not new 2E deployment certification. MUST FIX IN 6B-2F:
combined restart/fault/side-effect matrix, qualified worker topology/time limits,
effective concurrent capacity/fairness and live pressure/security regression.
SCALE-TRIGGERED: separate queues, per-principal fairness, distributed provider budget,
measured cap tuning and Data API/DB capacity. OPERATIONS / 6B-4: managed Beat uptime,
secret/TLS policy, redacted diagnosis/alerts and review of dormant task invocation.
Broader synchronous content races B2-03 remain separately scoped.
Next step now is **authorize/complete the 6B-2E live gate**, not 6B-2F.

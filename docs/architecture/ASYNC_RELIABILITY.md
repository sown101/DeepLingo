# Async reliability and failure model (6B-2A)

Current final checkpoint2026-10-02: **6B-2F PASS; 6B-2 Async Reliability
COMPLETE — DEVELOPMENT QUALIFIED** on sqlcckgdfxyrepqawahn only.
B2-01/B2-02/A09/B2-04/B2-05 CLOSED; ADR-013 ACCEPTED. All35 F/S/C gates and
I1–I10 PASS from validated retained/new hosted evidence. Final F24 canonical
service baseline,34 actual anon/auth role denials, per-probe unchanged state and
authorized service reuse PASS; independent DB/Auth/queue/process0, fingerprints
unchanged. Fresh post-cleanup365 focused/1423 full passed,6 unchanged opt-in skips.
No production/schema/RPC/topology change. Supported Linux/prefork2/prefetch1,
single queue/separate Beat; Windows-native threads NOT RELIABILITY QUALIFIED.
No staging/production/scale certification. Remaining debt:6B-4 OPERATIONS,
6B-5 SCALE-TRIGGERED or SAFE DEFER. Roadmap Review recommended, not started.
[Final A–AM evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/phase2-f24-final-report-v6b2f.md).
Checkpoint entries below are history, not the current qualification status.

Current checkpoint2026-10-02: **B2-05 CLOSED — development evidence; ADR-013
ACCEPTED; 6B-2F Phase1 PASS. Async Reliability NOT COMPLETE; Phase2 NOT STARTED.**
Remaining Linux/prefork gates passed transcript4/preparation3 SIGKILLs, automatic
replacement/durable recovery, two later completed cycles without resurrection and
healthy-after-kills. Independent DB/Auth/Redis/actors0, fingerprints unchanged;
final149 focused/1377 full passed,6 opt-in skips. No production/schema change.
[Current A–AA proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/remaining-b205-report.md).
The interrupted/thread/local checkpoints below are history. Phase2 needs separate
authorization and was not started by this qualification.

Latest checkpoint2026-10-01: owner-authorized hosted Linux-prefork B2-05 recorded
P0/P1/P2/fencing PASS checkpoints but unexpected WSL exit1/private-journal loss
interrupted repeated-hang4/3 completion. Manifest-only cleanup and fresh regression
PASS. **B2-05 OPEN, ADR-013 PROPOSED, Async NOT COMPLETE; Phase2 NOT STARTED.**
[Exact hosted A–AL evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/prefork-hosted-report-v6b2f.md).

Status: **6B-2A historical audit; 6B-2B/6B-2C development DB deployed and live-proven**, 2026-09-30. Product
Flow V1 development evidence is not public-release certification. This document
retains the 6B-2A checkout inventory as history and records the separately
authorized 6B-2B development live proof below. Future runtime changes require
their own task scope. [ADR-008](adr/008-celery-postgresql-source-of-truth.md)
fixes PostgreSQL as product truth and Celery/Redis as transport. Root
[governance](../../AGENTS.md), [data authority](DATA_AUTHORITY.md), and
[scaling strategy](SCALING_STRATEGY.md) still apply.

## 6B-2F current certification — BLOCKED (2026-10-01)

6B-2F-C2 owner decision: **SUPPORTED CONTENT WORKER: Linux + Celery prefork**.
Windows threads are unqualified development convenience, never equally supported
production topology. PID-owned lazy Supabase/native resource lifecycle and canonical
Linux worker launcher implemented; isolated Ubuntu P0/P1/P2/repeated-hang4/3 PASS.
Actual parent1114 survives12 child hard kills; replacements execute reserved
reconcilers and real local PG intents complete under fresh epochs, no manual
worker restart. Fresh final Linux255 focused/full1350 passed,6 opt-in skips;
Windows294 focused/full1349 passed with one additional Linux-only fork skip.
**READY FOR B2-05 HOSTED LIVE QUALIFICATION**, not hosted closure.
No hosted mutation/schema change. ADR013 remains PROPOSED conservatively until
hosted qualification; B2-05 OPEN, NOT COMPLETE. Historical C reconnaissance is
superseded by the runtime decision, not promoted to qualification evidence.
[Runtime inventory/commands/gates](../runbooks/content-worker.md).
[Exact A–AR corrective proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/linux-prefork-corrective-report-v6b2fc2.md).

**NOT COMPLETE — all-slot threads starvation prevents automatic recovery.**
Authorized development-only live P1 PASS: remaining slot executes healthy Content
and Beat/lease recovery. Mandatory P2 FAIL: actual threads/concurrency2/prefetch1,
single queue; two Content source calls indefinitely block after hosted claim.
Proof-message soft5/hard10 fails to release slots (production1500/1800 unchanged).
Two real Beat publications remain reserved/unacked; expired claimed work remains
running and newly accepted due work pending epoch0. B2-05 is a **CONFIRMED ASYNC
RELEASE BLOCKER**, not operations/scale-only debt. Further F01–F24/S01–S05 stopped;
no topology/schema/migration fix or next phase started.
Independent cleanup DB/Auth/test Redis0, shared fingerprints unchanged; fresh
269 focused passed; full1335 passed,6 existing opt-in skips,16 warnings.
B2-01/B2-02/A09/B2-04 retain prior scoped development closures, not a guarantee
of automatic recovery under full-slot saturation.
[Exact A–AL live evidence and corrective proposals only](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/async-certification-live-report-v6b2f.md).

## 6B-2E-R historical scoped development qualification — 2026-10-01

**PASS WITH DEBT; B2-04 CLOSED on sqlcckgdfxyrepqawahn only; ADR-012 ACCEPTED.**
Already-installed corrective history 20261001053159 was not replayed. Remaining
real cap49/concurrent last-slot race, finite 4/3 claims, explicit retry/history,
poison/healthy progress, retry publication loss, worker death/fencing and Beat
recovery passed. Prior hosted security/restart proof preserved, not rerun by claim.
Single queue, concurrency2/prefetch1 qualified for scoped development threads pool,
not hard-time-limit enforcement. Producer now has isolated default2s per-I/O bounds;
not a whole HTTP/DNS/DB deadline. Intermittent network/response-projection debt remains.
Final fixture DB/Auth and test queued/unacked residue0; shared fingerprints unchanged.
Fresh post-cleanup 245 focused passed; full1311 passed, 6 skipped, 16 warnings.
[Exact timings, evidence and limitations](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/admission-redis-recovery-report-v6b2er.md).
B2-01/B2-02/A09 prior development closures preserved; 6B-2F had not started at this checkpoint.

## 6B-2E historical policy checkpoints — 2026-10-01

HISTORICAL 6B-2E-C: **READY FOR HOSTED RE-APPLY**, not deployed or 2E PASS then.
Historical original file preserved. Self-contained corrective
20261001115831_content_retry_policy_v6b2e_corrective.sql, SHA256
2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7,
parenthesizes three CASE guards and adds strict preconditions. Real isolated
PostgreSQL 16.15 original-failure repro, corrected compile, both-stage budget/due/
failure/recovery, claim/admission races and local privilege checks PASS.
Fresh 212 focused; 1298 full passed, 6 skipped, 16 warnings. Read-only hosted check
confirms old schema/hashes unchanged. New exact-file/hash approval needed; B2-04
OPEN, ADR-012 PROPOSED. [Corrective report/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-corrective-report-v6b2e.md).
Existing failure/local checkpoint entries below are history, not current readiness.

HISTORICAL ORIGINAL HOSTED ATTEMPT: owner authorized exact reviewed hash on development only.
Read-only schema/history/Redis/quiet-cutover preflight passed. Unchanged migration
failed PostgreSQL compilation, SQLSTATE 42601, in claim_leased_content_work;
rollback verified (no history/new columns/RPC, old function hashes unchanged).
Shared full-row fingerprints unchanged; no fixtures or services created.
[Exact failure/rollback report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-live-report-v6b2e.md).
Fresh post-failure 208 focused passed; full 1294 passed, 6 skipped, 16 warnings.
B2-04 OPEN, ADR-012 PROPOSED. Corrective artifact/compile regression and new exact-hash
approval required before retry; no 2F. The following local checkpoint is historical.

**BLOCKED AT LIVE GATE; not deployed.** Local retry authority moves from resettable
Celery headers to durable claim_epoch budgets (4 transcript / 3 preparation), with
typed transient/permanent/unknown failures, DB due-time gates for pending/dispatched,
finite worker-loss recovery and fenced terminal product projection. Active-task
execution retry/nested provider retry disabled; Beat/transport/fencing unchanged.
Explicit eligible owner retry creates a fresh generation, preserving old history.

KEEP SINGLE QUEUE, concurrency 2/prefetch 1; prepared global admission safety cap 50
with short serialized count/admission transaction. Not measured throughput, aggregate
replica/provider capacity or certified hard-limit deployment. Four nullable fields
and private invoker RPC migration prepared only; no hosted or Redis operation here.
Fresh tests: 319 focused; 1294 full passed, 6 skipped, 16 warnings.
[Local A–AU report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-report-v6b2e.md),
[cutover/live gates](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-runbook-v6b2e.md)
and [proposed ADR-012](adr/012-bounded-content-retry-policy.md) distinguish local
models from mandatory real PostgreSQL/Redis/worker evidence. B2-04 remains OPEN.
Prior B2-01/B2-02/A09 development closures preserved; no new environment certified.
Next: new owner approval and 2E live gate, not 2F.

## 6B-2B development implementation and live proof

The inventory and failure analysis below describe the **pre-6B-2B** flow.
The local backend now admits learner Library membership and a versioned,
stage-specific `v3.video_work_intents` row in one PostgreSQL invoker RPC.
Transcript completion and preparation-intent admission also share one RPC
transaction. Celery messages carry the intent UUID; a bounded Beat-triggered
reconciler republishes due pending/dispatched intents. PostgreSQL retains
accepted work when Redis publication fails. Dispatch is at least once and
conditional worker claim suppresses simultaneous duplicate execution.

The owner authorized the unchanged reviewed migration on development
`sqlcckgdfxyrepqawahn`; it was applied and verified on 2026-09-30. Real
FastAPI/PostgreSQL/Redis/worker/Beat proof passed initial publish loss,
transcript-to-preparation publish loss, post-publish process death before
acknowledgement, duplicate claim suppression, admission concurrency/rollback,
grants, and cleanup. External source/AI adapters were deterministic fixtures;
canonical persistence and process/broker paths were real. Proof-owned services
were stopped; this does not assert an always-running release deployment.
Migration and runbook: [backend 6B-2B record](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-v6b2b.md).
[Exact evidence and updated report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-live-report-v6b2b.md)
support **B2-01 CLOSED on development evidence** and
[ADR-010](adr/010-durable-content-work-delivery.md). At the 6B-2B checkpoint,
B2-02 remained OPEN; lease/fencing/running-intent recovery was separately
qualified in 6B-2C below. No heartbeat was introduced.

## 6B-2C development execution ownership — deployed and live-qualified

The owner-scoped 6B-2C implementation adds a DB-generated claim UUID and monotonic
epoch, DB-clock expiry, a static 2100-second default lease, fenced intermediate
Content writes and terminal success/failure, and bounded expired-running recovery
before the existing Beat dispatcher. Recovery retains intent UUID/stage/generation
and product processing; each new claim replaces ownership. No heartbeat or ACK
change. Default lease exceeds explicit 1800-second hard limit; unsupported pools
still require fencing when execution exceeds its allowed window.

Transcript/segment/romanization mutations are claim-scoped. Preparation Concept/link
insert-or-reuse, exact occurrence allocation and current-row JSONB enrichment merge
are also fenced. No worker-local status-only write is used for async failure.
Synchronous trusted paths remain outside this certification; A09 and broader retry,
provider-cost, queue/capacity policies are unchanged.

Owner-authorized unchanged migration applied ONLY on sqlcckgdfxyrepqawahn as
hosted version 20260930045104. Real concurrent claim/recoverer races, DB-clock
expiry, worker death, Beat/dispatcher/Redis/B recovery, stale success and failure
for BOTH stages, intermediate-write hashes, duplicate delivery, Celery countdown
retry and actual role calls passed. Manifest cleanup/shared fingerprints passed;
exact orphaned receipts were consumed without purge. Post-cleanup focused 188
passed; backend 1237 passed, 6 opt-in semantic-provider skips. Default TTL 2100
remains above hard limit 1800; process-only proof TTL was 15. Proof-owned services
were stopped. B2-01 retains its 6B-2B closure; **B2-02 CLOSED**. The accepted
[ADR-011](adr/011-content-worker-lease-fencing.md) and
[implementation/cutover/fault plan](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-v6b2c.md)
and [exact live report/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-report-v6b2c.md)
record environment-specific qualification. Other environments/managed operation
still require their own authorization and cutover; no public-release claim.

## Historical 6B-2A boundary and inventory

The only mounted HTTP producers of Celery work are the V3 learner Library
import/retry endpoints in `backend/app/modules/content/api/library.py`. The trusted
`POST /v3/videos/ingest` in `v3_content.py` calls ingestion **synchronously**;
it does not publish. Direct synchronous AI also exists in candidate/enrichment
use cases when invoked outside a task, plus request-time activity generation,
semantic assessment, and Review materialization; none is a queued workload.
`rg` found no FastAPI BackgroundTasks, `asyncio.create_task`, scheduler/beat,
maintenance publisher, or other mounted task producer in `backend/app`.

| Job / status | Entrypoint and durable state before publish | Claim, external work, terminal DB state | Reachability / identity |
|---|---|---|---|
| V3 video transcript ingestion, `deeplingo.process_prepared_video_v3` | `LearnerLibraryService.import_video`: `prepare_video` creates/deduplicates global `v3.videos(pending)` after source metadata; then separate `learner_videos` upsert; created/retryable failed -> `.delay(video_id)`. `retry_video` resets failed -> pending before publish. | Conditional `pending -> processing` by Video ID; YouTube transcript fetch, normalization and sequential transcript/segment/romanization upserts; `transcript_ready` or coded `failed`, then publishes preparation. | **Mounted**. Shared global Video ID, not learner or Celery task ID. Initial metadata/channel writes and Library association are separate PostgREST requests. |
| V3 learning preparation, `deeplingo.prepare_video_learning_content` | In ingestion worker, `transcript_ready` is persisted before `.delay(video_id)`; also import of already-ready Video and authorized learning retry dispatch it. Retry resets `failed -> not_started`; initial `not_started` is default on all videos, not proof that preparation was requested. | Conditional `not_started + transcript_ready/learning_objects_ready -> processing`; bounded segments; structured candidate LLM, grounded Concept/occurrence resolution, enrichment LLM; `ready`, `no_content`, or `failed`. | **Mounted through V3 flow**. Global Video ID and prompt-version field; per-language LearningObject enrichment is an effect, not a separate task. |
| Legacy `process_video_async` | Historical `VideoService.import_video` inserts `public.videos(pending)` then publishes, falling back to inline processing on caught publish error. | No conditional claim; transcript/optional AI translation, per-subtitle inserts; triggers may mark transcript ready; `failed` on errors. | Task **registered** in imported `video_processor.py`, but producer is unreachable from currently mounted GET-only legacy router. No new reliability design should revive it. |
| Legacy `process_video_v3_async` | URL-payload task; no current `.delay` call found. | Calls synchronous `ingest_video`, unguarded status update and V3 upserts; returns failed or retries. | Registered only; no mounted producer found. URL is not durable work identity. |
| Legacy `analyze_subtitle_ondemand` | `SubtitleService.trigger_analysis` publishes subtitle ID without durable intent. | Cache check then GrammarAnalyzer AI and unguarded `public.subtitles` update, with DB trigger `ai_ready`. | Registered; trigger method is not mounted by the retained GET-only subtitle router. |
| Legacy `prewarm_video_analysis` | No producer found. | Batch AI plus per-subtitle writes; catches batch errors and returns partial result. | Registered, dormant in current HTTP surface. |
| Legacy `sync_channel_videos_task` | No producer found. | Stub returns configuration error; no sync. | Registered, dormant. |

Code anchors: `app/modules/content/worker/dispatch.py`, `app/modules/content/worker/tasks.py`,
`app/modules/content/application/library.py`,
`app/modules/content/application/ingestion.py`, `app/modules/content/application/preparation.py`,
`app/modules/content/infrastructure/repositories/videos.py`, and `app/bootstrap/worker.py`. The legacy
`video_processor` tasks in the table above were deleted with `features/*` by ADR-015
(2026-10-05); workers now register only the three `deeplingo.*` Content tasks. Scripts such as `scripts/content/smoke_real_broker_learning_import.py` are
explicit test producers, not product admission paths.

Current configured-Redis topology is `HTTP -> separate PostgREST Video/Library
writes -> Celery .delay -> Redis default queue -> worker -> PostgREST conditional Video claim ->
YouTube/LLM + incremental content writes -> Video terminal update -> second
.delay -> Redis -> preparation worker`. There is no transactional DB+broker
boundary, durable job receipt, outbox, delivery scanner, worker lease, task-to-
logical-job mapping, or automatic startup recovery in inspected code. Celery
return dictionaries and task IDs are not consumed as product truth. The public
legacy read handlers and synchronous trusted V3 ingest do not imply a Celery
producer. Existing `videos_source_external_unique`, `learner_videos_unique_membership`,
and occurrence constraints limit duplicates but do not prove whole-workflow
exactly-once effects.

## State machines and claims: current, not desired

`v3.videos.processing_status` is DB enum `pending`, `processing` (added by 6A-1),
`transcript_ready`, `learning_objects_ready`, `failed`. Library maps the two
ready values to one client `ready`. `pending` means Video row exists, **not**
broker acceptance. `processing` means a conditional claim succeeded or the
trusted synchronous ingest set it; it is not proof of a live worker. `failed`
carries a safe failure code and retryable flag; `transcript_ready` means the
ingestion service finished trusted transcript/romanization persistence, not
learning readiness. `learning_objects_ready` is a historical enum/readiness
value accepted by consumers; the current preparation worker does not set it.

| State | Current writer and transition | Terminal / retry / recovery |
|---|---|---|
| `pending` | create; failed+retryable -> pending from Library or task retry reset | Claimable. No scanner; an orphan pending row stays pending. |
| `processing` | V3 worker CAS `pending -> processing`; synchronous trusted ingestion uses unguarded `update_status` | Not terminal; no expiry/heartbeat/token. Only worker success/failure can advance it. |
| `transcript_ready` / `learning_objects_ready` | ingestion `processing -> transcript_ready` via **unguarded** ID update; old value remains readable | Playback-ready; preparation may be queued; neither state proves a broker message exists. |
| `failed` | ingestion failure or caught dispatch failure | Retry only if `processing_retryable`; Library owner can reset/publish. No automatic failed-row scanner. |

`v3.videos.learning_status` is checked text `not_started`, `processing`,
`ready`, `no_content`, `failed` (6A-6 migration). `not_started` is a default
for historical as well as new rows; it does not encode accepted work. It is
claimable only when transcript is ready. `processing` is set by conditional
PostgREST update with a prompt-version and `learning_started_at`; no lease or
worker ID. `ready` needs positive usable count and support language in Python;
`no_content` means zero grounded usable content without counted failures;
`failed` has `learning_failure_code` and `learning_retryable`. The worker
finalizes only if status is still `processing`, but **not** if its original
claim token matches (there is none). `failed+retryable -> not_started` is the
only app retry reset. `ready`/`no_content` are terminal for current automatic
processing; version changes do not themselves schedule re-preparation.

Claims are atomic conditional single-row UPDATEs through PostgREST, not a
long-lived row lock. At most one worker can claim a Video in the same `pending`
or `not_started` epoch. An old queued task **can** claim a later reset epoch;
no task/attempt/version token distinguishes it. A worker can hold `processing`
forever after process loss. Ingestion completion/failure uses `update_status`
filtered only by Video ID; preparation completion filters ID+`processing` only.
If future recovery resets an expired claim without fencing, a late old worker
may overwrite the new run. `processing_started_at`/`learning_started_at` are
timestamps for diagnosis, not live timeout enforcement. For 20 bounded
preparation segments and 1500/1800-second Celery limits, a static conservative
lease may suffice initially; heartbeat is a measured-duration decision, not
assumed necessary. Both V3 workers need leases/fenced completion before any
automatic reset; dormant legacy work should remain isolated or be retired.

## Failure windows for both mounted V3 flows

| Window | Observable state today | Retry / duplicate / business impact / recovery |
|---|---|---|
| F1 before DB commit | No new Video, or partial channel/Video/Library writes because separate requests; existing Video may remain. | Re-import deduplicates source and association, but a crash after Video insert before association leaves global pending with no producer. User retry can attach yet `created=False` and will **not** publish pending. Manual repair needed. |
| F2 DB committed, publish absent | New/retried Video `pending`, or transcript-ready Video with learning `not_started`; Library may exist. | Caught publish errors mark video failed/retryable or learning `dispatch_unavailable`, but producer death/unknown publish outcome bypasses that handler. No automatic scanner; retry import of pending is a no-op. Loss of accepted work is possible. |
| F3 broker accepted, never consumed/lost/misrouted | `pending` or `not_started`; API can display waiting forever. | No beat/scanner/visibility policy in app; Celery config cannot recover a lost broker message from DB. Manual retrigger/status repair. |
| F4 worker receives then dies before claim | Same preclaim state. | A merely reserved, unacknowledged message may be redelivered; once execution begins, default early ACK makes process-loss redelivery unreliable. No DB scanner. A duplicate message could later claim once. |
| F5 claim `processing`, worker dies/hard timeout/DB failure | `processing` with started timestamp; partial transcript or content rows may exist. | No lease, reset or recovery path. Duplicate task returns `not_claimed`; learner cannot use failed-only retry. Permanent stranding without operator intervention. |
| F6 provider/YouTube completes, DB update not committed | `processing`, possibly incremental DB effects; provider cost repeats if recovered. | Upsert keys and enrichment reuse mitigate duplicates, but AI can diverge, and enrichment read-then-write is not CAS. No automated recovery today. |
| F7 DB terminal commit, ACK lost / duplicate delivery | `transcript_ready`, `ready`, `no_content`, or `failed`. | With current early ACK, a post-commit ACK failure is normally **not** this task's window; it becomes relevant if late ACK is adopted. Duplicate publication/redelivery can still occur, and same-epoch duplicate task normally fails preclaim. Ingestion's second publish may fail **after** transcript terminal commit; a new retry epoch can admit an old message. No exactly-once guarantee. |
| F8 poison / permanent failure | Ingestion `failed` with safe code if handled; preparation `failed` often `preparation_incomplete`/`preparation_failed`; unhandled errors may leave `processing`. | Retries bounded only on selected paths. No DLQ or operator work registry; permanent conditions may be retried as generic preparation failures, while nonretryable ingestion stays failed. Manual diagnosis/repair. |

The second transition has its own F2: `process_prepared_video_v3` commits
`transcript_ready`, then publishes preparation. A caught exception marks
`learning_status=failed/dispatch_unavailable`, but a process crash or ambiguous
publish receipt leaves `not_started` without an intentional rescan. A new
Library import of the ready Video can publish again, but that depends on an
external user action. Conversely, a caught publish error may mean Redis did
accept the message: marking failed causes the accepted task's conditional
`not_started` claim to fail. The same ambiguous-publish pattern applies to
first-stage dispatch. During a Celery retry, code resets `failed -> pending`
or `failed -> not_started` **before** calling `self.retry`; if retry publication
fails, work can be stranded in the preclaim state.

## Idempotency and external effects

| Unit / key | Repeat execution evidence | Remaining risk |
|---|---|---|
| V3 Video ingest / `(source, external_video_id)` and Video UUID | Unique Video and transcript/segment/translation/romanization upsert keys; conditional pending claim blocks same-epoch double work. | Crash leaves partial content; unguarded status finalization; old task can claim later epoch; unique rows may be overwritten by a different source result. No real broker crash proof. |
| V3 preparation / Video UUID + current preparation version | Conditional `not_started` claim; existing trusted LearningObjects read; per-language enrichment reused if present. | Version is recorded, not fenced. Multiple segment/provider attempts cost and may diverge; partial content can be visible before terminal status; no whole-stage transaction. |
| Candidate extraction / segment ID, grounded span and sense | Strict structured/bounded provider attempt, span validation, Concept semantic identity and LO occurrence uniqueness. | Repeated LLM call can yield different candidates; `occurrence_index=max+1` is read-then-write, so concurrent runs can conflict/race despite unique constraints. No deterministic winner for different candidates. |
| Enrichment / LO ID + target language | Reuses valid existing per-language enrichment; no second provider call on a sequential cache hit. | Concurrent read-miss can call provider twice and last-write `raw_ai_diagnostics` JSONB without CAS, losing another language's update. Provider spend is not bounded per global workflow by task ID alone. |
| Legacy import / public Video ID | No claim; subtitle inserts are not proven deduplicated. | Dormant registered task; duplicate delivery may duplicate/overwrite public data or AI cost. Not a Product V1 design precedent. |
| Legacy subtitle analysis/prewarm / subtitle ID | Cache check only; no lock; public subtitle update by ID. | Two workers can call AI and last-write; optional prewarm swallows per-batch errors; no durable intent. Dormant producer in current mount. |
| Assessment/Review application / Assessment ID | DB unique marker/CAS already protects committed learning effects. | Synchronous, **not** a Celery recovery target. A02/A10/6A-8 remain closed on their stated development evidence. |

The provider's structured-result/leakage/grounding contract remains required.
External LLM and YouTube calls happen outside SQL transactions. A retry may
only duplicate cost if no DB write occurred, but after partial writes it can
also select different content or overwrite enrichment; classify it as
conflict-safety debt, not just spend. No evidence that providers support an
idempotency key for charged calls. No provider outage justifies weakening
content or semantic schemas.

## Celery, poison, capacity and observation

`app/bootstrap/worker.py` imports the Content task module; JSON only, UTC,
`task_track_started=True`, soft limit 1500s, hard limit 1800s, no configured
result backend. No explicit `task_acks_late`, `task_reject_on_worker_lost`,
`autoretry_for`, route/queue, beat schedule, worker concurrency, prefetch,
broker visibility timeout, jitter, task rate limit or dead-letter equivalent.
The local venv reports Celery **5.4.0**; requirements leave `celery` and
`redis` unpinned, and deployed versions/Redis durability/worker flags are not
certified. Celery 5.4 defaults to early acknowledgment unless overridden at
deployment; verify effective worker config in 6B-2F. Its documented Redis
visibility default is one hour, but the deployed effective value is unknown.
The visibility timeout is not a
substitute for durable DB intent or an application lease. Celery's official
[5.4 task ACK guidance](https://docs.celeryq.dev/en/v5.4.0/userguide/tasks.html) and
[5.4 Redis transport guidance](https://docs.celeryq.dev/en/v5.4.0/getting-started/backends-and-brokers/redis.html)
explain these distinctions.

V3 ingestion retries only retryable `ContentIngestionError` up to 3 times,
countdown 60/120/240s, after failed-to-pending reset. Unhandled claim/build/
dispatch-state errors are not automatically retried. V3 preparation catches
broad execution exceptions, writes generic retryable failed state, then
retries *any* `failed` result up to 2 times at 60/120s after reset; the
classification is too broad for poison/invalid trusted state. `no_content`
does not retry. Legacy import has 3 retries with exponential countdown,
legacy V3 URL task 3, legacy subtitle analysis 2 at 10s; prewarm swallows
batch errors and channel sync is a stub. A task that returns `failed` may be
ACKed as Celery success, because DB state, not return value, is product truth.
No operator-visible poison registry exists beyond Video failure fields; learner
Library exposes a safe ingestion failure but not equivalent preparation
diagnostics. A single poison job does not hold a DB row lock forever, but can
occupy a worker slot and provider budget; broad retry can repeat that harm.

All tasks use the default queue unless deployment overrides uninspected config.
`Celery(..., broker=settings.REDIS_URL or None)` also means that an empty
`REDIS_URL` does **not** prove a Redis connection; Celery can fall back to its
default broker. The effective deployment URL/queue must be verified without
printing credentials.
Long YouTube/translation work, LLM-heavy extraction/enrichment and lightweight
dispatch compete for one worker pool. There is no producer admission cap,
per-provider budget, task rate limit or Redis backlog threshold in app config.
Existing bounds: preparation uses `AI_PREPARATION_MAX_SEGMENTS` (default 20,
1..100) and candidate-per-segment bound (default 2); candidate and task retries
are finite; global Video/Library unique identities avoid new rows for repeat
imports. These are **work-size**, not system-wide backpressure. Provider HTTP
timeout is bounded in Settings, but multiplied by segments/retries/worker count.
Queue isolation should be considered after durable recovery: content acquisition,
AI preparation, and lightweight dispatch/reconciliation; legacy tasks should
not share the production hot path. Future speech/media is out of scope and
not a present queue.

FastAPI and workers each create module-level Supabase clients and use HTTP
PostgREST, not a direct `psycopg` pool per request. `N_api` replicas and
`N_worker` processes increase concurrent HTTP requests and Supabase Data API
database demand; preparation's per-segment/per-object reads can amplify it.
No live Supabase pool size, `max_connections`, effective Celery concurrency,
worker memory, Redis durability or traffic baseline was inspected. No numeric
capacity claim follows. Budget aggregate API+worker Data API demand, provider
concurrency and Supabase pool/DB limits before scaling workers; use
[official pooling guidance](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits).

Current logs identify Video and some segment/object IDs and safe ingestion
codes, but lack durable logical intent ID, dispatch attempt, Celery task ID
cross-link, claim token/worker identity, queue wait age, retry age and state
transition audit. Some dormant legacy paths log/return raw exception text;
do not promote them or copy that pattern. 6B-4 should add redacted correlation
from HTTP request -> work intent -> publish -> task -> claim -> terminal state,
metrics for oldest undelivered/claimed work, retry/poison counts, provider
quota/timeout classes, DB errors/connection pressure, and operator recovery
actions. Use stable resource IDs and privacy-safe learner correlation only;
never log secrets, raw learner answers, hidden answers or sensitive provider
payloads.

## Target invariants and design options — proposed, not approved implementation

R1 accepted async work has durable authoritative DB state **and intent**;
R2 lost/ambiguous publication cannot permanently lose it; R3 worker death
cannot indefinitely retain `processing`; R4 duplicate/late execution is
idempotent or fenced; R5 Redis never solely owns accepted work; R6 terminal
failure is persisted with safe public/operator categories; R7 recovery cannot
duplicate pedagogical state or corrupt trusted content; R8 external retries
are bounded by failure class and budget. R1/R2 follow from producer crash
windows, R3/R4 from claims without leases, R5 from ADR-008, R6/R8 from poison
and provider cost, R7 from content grounding and atomic learning authority.

| Option | Consistency and recovery | Complexity/latency, duplicate/scaling cost |
|---|---|---|
| A. Transactional outbox / durable content work intent | Atomic business admission+intent closes F2; polling dispatcher retries publish. Still needs worker claim/lease and reconciliation after ambiguous delivery. | New migration, admission RPC/transaction, dispatcher; small poll latency; duplicate publishes expected and need fencing. |
| B. Scan existing `videos` states only | Can find old `pending`/`processing` by timestamps, cheap initial migration. | Cannot tell intentional `not_started` from 6A-6 historical default or a new accepted preparation request; status-only `processing` reset risks stale-worker overwrite. Global pending may lack Library association. Not sufficient alone. |
| C. Durable intent + reconciler | Explicit accepted work and owner; rescans undispatched/expired claims and reconciles terminal states. Survives broker/worker loss without treating publish ACK as completion. | Most moving parts; can start with one narrow content-owned table and scanner/dispatcher process, not a generic job bus. |
| D. Direct publish with stronger HTTP/Celery retry | Low change/latency for caught transient publish failures. | Cannot close producer death after DB commit, ambiguous publish, worker death after claim or Redis loss; not a release guarantee. |

**Recommendation for 6B-2B proof:** C in the smallest content-owned form:
one durable work-intent record per Video/stage/generation, committed with
accepted admission or stage transition; a bounded dispatcher scans due work
and publishes ID-only Celery messages. It never holds a DB transaction across
Redis/YouTube/LLM calls. A reconciler examines undispatched, old queued and
expired processing intents; worker claims carry an epoch/token and terminal
updates must match it. Use a DB-backed conditional claim (possibly `SKIP
LOCKED` when selecting batches) and short transactions, not a distributed
event bus or generic enterprise job framework. This recommendation is a
direction pending 6B-2B SQL/rollback and broker-fault proof; **no ADR-010 is
accepted here**. Plain outbox without post-publish reconciliation would leave
F3/F5 open. Scanning all `not_started` Video rows would silently backfill
historical content and is expressly rejected.

Data-model proposal, not a migration: content-owned `video_work_intents`
with UUID intent ID; `video_id`; stage (`ingest_transcript`, `prepare_learning`);
stage/version/generation uniqueness; safe status (`pending`, `queued`,
`running`, `succeeded`, `failed`); attempt/dispatch counts; `next_retry_at`;
`claimed_at`, `lease_expires_at`, claim token/epoch and optional worker/task
identity; redacted `last_error_code`; created/updated/terminal timestamps.
Index due nonterminal rows and expired leases only after representative query
plans. Keep `v3.videos.processing_status` and `learning_status` as product
readiness, not as Celery transport state. A task ID can change on republish;
never use it as the unique business identity. Prefer one content-specific
intent table over a global `async_work_items` abstraction because only two
mounted job stages are evidenced. Existing Video timestamps can supplement
diagnostics, but alone cannot fence a stale worker or express accepted intent.

Admission should atomically couple new/retried Video and Library association
with work intent, while preserving global dedup and owner checks. Source
metadata may be fetched before the short transaction; it is not transaction
authority. Transcript terminal commit and preparation intent must likewise be
atomic. Fencing is needed on *all* terminal Video/content writes, not just the
final status column; otherwise an expired worker could still modify shared
transcript/LO rows. The migration design must analyze partial existing content,
legacy rows and current unique constraints before choosing a safe backfill.
Service role remains a technical DB capability; RLS/grants and app ownership
checks remain required. A generic outbox or SQL grading/FSRS engine is not
approved.

Recovery ownership: content application defines eligibility and safe failure
classes; its persistence adapter commits intent/claims/fenced effects; a
separate infrastructure dispatcher/reconciler scans and publishes bounded
batches; Celery executes the application command; API only admits/retries
authorized work and reads status. Operators handle exhausted/invalid work by
explicit audited repair, never by editing shared global content casually.
Avoid a heartbeat until measured worst-case execution and provider timeout
show a static lease cannot safely cover the task; make `lease > bounded work`
and alert on expiry in the initial proposal. API requests should not run
recovery scans. No automatic broad backfill of historical `not_started` rows.

## Debt, release gate and staged implementation

| ID / class | Current behavior -> failure / impact | Owner / planned task |
|---|---|---|
| B2-01 **CLOSED on authorized development** | 6B-2B atomic admission/handoff and durable dispatch passed real F1/F2/F3 gates; 6B-2C retained the dispatcher and original intent/generation contracts. | Content application+persistence; dated 6B-2B and 6B-2C evidence above. |
| B2-02 **CLOSED on authorized development** | 6B-2C claim/lease/fencing, worker-death/Beat recovery and stale intermediate-effect proofs passed. Other environments/managed operation not certified. | Content worker+persistence; exact 6B-2C report/evidence above. |
| B2-03 **OPEN beyond scoped async qualification** | 6B-2C fenced async occurrence allocation/current-row enrichment and stale-effect proof passed. Broader synchronous content concurrency/partial visibility is not certified. | Content identity/enrichment; separate owner-approved scope, not silently closed by B2-02. |
| B2-04 **CLOSED on authorized development** | 6B-2E/2E-R real finite retry, due, exhaustion, explicit retry/history, poison, process/fencing, publication loss, cap race and hosted security proofs passed; final cleanup verified. Other environments not certified. | Content application+worker; current 6B-2E-R evidence above. |
| B2-05 **CLOSED — development evidence** | Retained Linux-prefork P0/P1/P2/fencing plus completed hard-kill exhaustion4/3, no resurrection, healthy replacements, independent cleanup and regression PASS. Windows threads remain unqualified. Combined Phase2 NOT STARTED; Async Reliability NOT COMPLETE. | Infrastructure+content integration; current remaining-hosted report above, ADR013 ACCEPTED; not staging/production certification. |
| B2-06 **SAFE DEVELOPMENT DEBT** | Legacy tasks still imported, no mounted producers; if directly invoked they lack V3 safety and may log raw errors. | Bootstrap/content compatibility review, 6B-2E; no revival. |
| B2-07 **SCALE-TRIGGERED** | One queue retained; development concurrency 2/prefetch 1 and deployed/proven cap 50 are safety policy, not measured production capacity. Replica-wide provider budget, contention/fairness and DB pressure unmeasured. | Infrastructure/operations, measured queue/capacity triggers; broader certification separate. |
| A09 **CLOSED on authorized development** | 6B-2D reviewed migration deployed only to sqlcckgdfxyrepqawahn; real PostgreSQL distinct/same races, immutable canonical readback, HTTP lost-receipt/process crash/restart, Practice/Review integration, security and cleanup passed. Not a Celery job; no outbox/lease/fencing redesign. Other environments not certified. | Learning/Review; [6B-2D dated live report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/activity-materialization-live-report-v6b2d.md). |

The following is the historical 6B-2A staged plan; B2-01/B2-02 now have the
development evidence above. Remaining rounds are proposals, not authorization.
6B-2B: narrow durable content admission/dispatch + atomic stage handoff;
requires forward-only migration, backward-compatible rollout/rollback and
real development DB/broker F1-F3 fault injection. 6B-2C: bounded lease,
generation fencing and recovery with content-effect conflict safety; migration
likely, crash/late-worker proof required. 6B-2D: A09 materialized-payload CAS
as an independent learning/review transaction gate; migration/RPC only if
the selected CAS contract requires it, real concurrent materialization proof.
6B-2E: classify retries/poison, bound provider spend, then isolate queues and
admission by measured load; config/possibly schema changes after compatibility
proof, rollout and rollback of worker routing. 6B-2F: real Redis/worker/Postgres
fault-injection certification including producer death after commit, ambiguous
publish, worker death after claim/side effects, late duplicate, permanent poison,
startup recovery and metrics/redaction; authorized non-production fixtures and
cleanup only. Sequence is proposed, not permission to run migrations/live tests.
The 6B-2B and 2C rollout must not make old deployed workers unsafe during
mixed-version operation; failure/rollback must leave durable intents
re-dispatchable, not silently mark them complete.

Audit evidence: focused unit suite `test_v6a1_content_library.py`,
`test_v6a6_learning_content_preparation.py`, `test_v3_content_ingestion.py`,
`test_v6b1b_legacy_authority.py`: **126 passed**, 16 dependency/deprecation
warnings, no live broker or DB. Existing tests cover dispatch, duplicate
fake-claim, retry reset and authorization, but not actual producer death,
broker loss, lease expiry, two-worker conflict or provider bill. No hosted
queries, release capacity measurement, dependency installation or runtime
mutation occurred in 6B-2A.

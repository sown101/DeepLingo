# 6B-2C — Worker Lease, Fencing & Stranded-Processing Recovery

## A. Verdict

**PASS on authorized development, 2026-09-30.** The unchanged reviewed migration and real PostgreSQL/Redis/FastAPI/Celery worker/Beat gates passed on `sqlcckgdfxyrepqawahn`. B2-01 remains CLOSED; B2-02 CLOSED for this development qualification. No staging/production deployment or always-running topology is claimed. See [implementation/write audit/cutover/fault plan](content-worker-lease-fencing-v6b2c.md).

## B. Pre-change worker ownership model

6B-2B claim locks Video/intent and changes pending/dispatched→running with product processing; no token/epoch/expiry. Task payload is intent UUID. Internal retry retains generation; explicit retry admits a new generation.

## C. Worker-death root cause

Running intents are excluded from due dispatch. Duplicate delivery cannot reclaim them. No expiry scanner existed; status-only completion and intermediate content upserts could not fence stale workers.

## D. Selected lease design

Static 2100-second default, 300 seconds beyond explicit 1800-second hard task limit. Development proof TTL 15 seconds requires explicit process-only configuration.

## E. Heartbeat decision

None. Supported time-limit-capable pools bound legitimate execution. Solo/threads may exceed time limits; DB fencing still protects state, not provider spend. No measured maximum workload claim.

## F. Clock authority

PostgreSQL clock_timestamp() after acquiring locks. No worker-clock lease/recovery decisions.

## G. Claim identity

Server-generated UUID token, bound to intent/stage/Video. Never client-supplied or exposed in frontend DTOs.

## H. Claim epoch/token semantics

Epoch increments on each successful claim and counts executions; token changes. Recovery_count counts expired-running recoveries. Intent UUID/stage/generation remain unchanged.

## I. Work-intent schema changes

claim_token UUID; claim_epoch bigint default 0; claimed_at/lease_expires_at timestamptz; recovery_count bigint default 0. Counter/running-ownership CHECKs and expiry partial index.

## J. Claim transaction

Video→intent locks; eligible pending/dispatched + product predicates; DB due check for pending; new ownership/product processing commit atomically. Dispatched republish timer does not block delivery.

## K. Lease-expiry transition

Expired running→pending/due; clear token/lease and increment recovery_count. Recheck after locking; repeat-safe.

## L. Automatic recovery implementation

Existing Beat task calls recover_expired_content_work(limit=50); skip-locked Video selection/current-row recheck. Real Beat at the unchanged 60-second interval recovered both stages after process death and pause, then the existing dispatcher/Redis/Worker B reached ready. No manual expiry editing, recovery or requeue supplied these six gates.

## M. Dispatcher integration

Recovery precedes existing reconcile_due(limit=50). Same publisher/intent-UUID payload; no second delivery authority.

## N. Celery retry/ACK interaction

Every delivery reacquires. Fenced failure/requeue commits original generation before self.retry. Real countdown retry used the same Celery task ID with retries 0→1, claim epoch 1→2 and different token fingerprints, generation 1 and recovery_count 0. No Beat supplied that retry. Existing retry counts/delays and early ACK retained. Abrupt death left two unacked receipts; exact-manifest cleanup restored/consumed them as not_claimed, without changing ACK/visibility policy.

## O. Transcript authoritative commit fencing

Track/segment/romanization RPCs verify claim in their write transaction. Fenced success commits Video readiness, terminal intent and downstream preparation admission atomically.

## P. Preparation authoritative commit fencing

Concept/reference insert-or-reuse, occurrence allocation and current-row JSONB enrichment merge are claim-scoped. Readiness/terminal intent commit together. Failure is separately fenced.

## Q. Intermediate-write audit

Table-by-table audit in implementation record. Async dictionary mutation rejected; async target-language translation not requested. Valid-owner partial content retained/reusable. Broader synchronous content races/A09 not certified.

## R. Stale-success behavior

SQLSTATE DL001→StaleContentClaim→stale_claim. No failure fallback/status-only write. Expired owner fails even before reclaim.

## S. Stale-failure behavior

Failure RPC rechecks token/epoch/expiry; stale exceptions cannot regress successful content/readiness.

## T. Product-state behavior during recovery

Processing remains processing during infrastructure recovery; clients receive no technical lease states.

## U. Security/RLS/grants

13 new SECURITY INVOKER functions, empty search_path, explicit service-only EXECUTE. Intent client-deny grants/RLS retained. Three old unkeyed execution RPCs revoked/fail closed. Actual hosted role calls: 32 anon/authenticated calls and 3 old service-role calls all rejected with SQLSTATE 42501. All 16 stored function bodies match reviewed source. See [migration/security evidence](content-worker-lease-fencing-migration-v6b2c.json).

## V. Backend production changes

Config, execution value, claim/intent adapters, Content factories, ingestion/preparation orchestration and V3 workers. No AI schema/prompt/threshold, dependency or .env changes.

## W. Frontend changes

None. Product contracts unchanged; no frontend full regression required.

## X. Database migration

[20260930040000_content_worker_lease_fencing_v6b2c.sql](../../../supabase/migrations/20260930040000_content_worker_lease_fencing_v6b2c.sql).
SHA256 `4413c98a2a84b3be80191f7a37bc1be59749d79ca4bde18c97233c6f0a6705db`. Applied unchanged ONLY on development `sqlcckgdfxyrepqawahn`, hosted history version `20260930045104`, name `content_worker_lease_fencing_v6b2c`. Columns/types/defaults, constraints, expiry/uniqueness indexes, RPC bodies, invoker/empty search paths, grants and RLS verified. No corrective SQL or migration replay. Intent table had zero historical rows at cutover; six existing shared-content table fingerprints remained identical after cleanup.

## Y. Cutover strategy

Owner authorization and exact development project/hash/history/schema preflight passed. Redis fingerprint matched 6B-2B. Active/reserved/scheduled inspect had no responding workers; independent queue/unacked/client and OS process inventories showed no existing executors/messages. Hosted intents and processing Videos were zero. No drain or purge needed before migration; no mixed executors, fake tokens or downgrade.

## Z. Files created

app/domain/models/content_execution.py; app/repositories/v3/content_claims.py; new migration; test/test_v6b2c_content_claims.py; scripts/content_lease_fault_harness_v6b2c.py; scripts/smoke_content_leases_v6b2c.py; scripts/cleanup_content_lease_receipts_v6b2c.py; implementation/runbook, this report and redacted evidence JSON; root docs/architecture/adr/011-content-worker-lease-fencing.md.

## AA. Files modified

app/core/config.py; app/repositories/v3/video_work_intents.py; app/services/content/{factory,learning_factory}.py; app/domain/services/{content_ingestion,learning_content_preparation}.py; app/workers/v3_content_processor.py; test/test_v6a6_learning_content_preparation.py; canonical ASYNC_RELIABILITY.md, DATA_AUTHORITY.md, SCALING_STRATEGY.md and ADR index. Unrelated pre-existing dirty changes preserved; old 6B-2B migration hash unchanged.

## AB. Focused tests

**188 passed, 16 warnings, 4.57s**, freshly rerun after live proofs and exact-receipt cleanup. 40 lease/fencing checks + 148 existing focused/authority checks.
Command: venv/Scripts/python.exe -m pytest test/test_v6b2c_content_claims.py test/test_v6b2b_content_work_intents.py test/test_v6a6_learning_content_preparation.py test/test_v3_content_ingestion.py test/test_v6a1_content_library.py test/test_v3_auth.py test/test_v6b1b_legacy_authority.py -q.

## AC. Full backend regression

venv/Scripts/python.exe -m pytest test -q -rs: **1237 passed, 6 skipped, 16 warnings** after live proof. Six skips are opt-in semantic-provider tests at lines 26/58. Existing Pydantic/gotrue/FastAPI deprecations and pytest-asyncio fixture-scope warning remain. Harness compileall passed; real actors separately qualified below. No Flutter/React production changes.

## AD. Local concurrency tests

Additional QA: all seven touched documentation files have valid relative links;
the report contains all 43 required sections. Whole-worktree git diff --check
reports whitespace/CRLF findings in the pre-existing dirty checkout; no unrelated
cleanup was performed.

PASS for lock-backed executable ownership MODEL with barriers: two claimants/recoverers, one owner/transition, new identity and stale success/failure rejection, both stages. NOT PostgreSQL or real Celery process evidence.

## AE. Hosted PostgreSQL concurrency proof

PASS. Two independent Supabase/PostgREST connections synchronized with threading.Barrier concurrently claim the same hosted intent: exactly one non-null owner and durable epoch 1. After natural expiry, two independent concurrent recovery calls sum to exactly 1; recovery_count 1, same intent/stage/generation. A second run repeats both races. Supplementary actual-stale-token calls reject transcript track/segment/romanization/terminal/failure RPCs with DL001 and unchanged persisted hash. Wrong-owner/context cases also remain covered by focused tests; they are not represented as newly run hosted cross-Video cases.

## AF. Live worker-death proof

PASS after-claim process death for BOTH stages: actual Worker A exits 86 after DB confirms epoch 1. Worker B acquires epoch 2 with a new token fingerprint and reaches ready. External/before-write death hooks exist but were not needed or run for this gate.

## AG. Live automatic-recovery proof

PASS in all six death/pause cases: real Beat→recovery RPC→existing dispatcher→Redis→B. Each recovered target has recovery_count 1 and unchanged UUID/stage/generation 1. B legitimately completes transcript/preparation; product exits processing. Two deliberately published duplicate messages per case cannot claim while A owns; only one successor after recovery. Concurrent-recoverer proof is separately operator-driven, not substituted for the automatic gates.

## AH. Live stale-worker-resume proof

PASS stale success AND stale failure for BOTH stages. A pauses before segment/enrichment write; after B completes, A resumes with its original identity. Success RPC or fail_claimed_content_work raises DL001; actual task returns stale_claim. Full business snapshot SHA256 remains identical before/after A resume. Preparation additionally probes all six stage-owned write surfaces using A's actual stale identity; every surface rejects before payload validation.

## AI. Transcript overlap proof

PASS real A/B transcript overlap. A's valid-owner track metadata precedes pause; B writes its distinguishable metadata/text. Track/segment IDs stay canonical, counts 1/1, and exactly one downstream preparation intent exists. Stale A cannot overwrite or regress them. English fixtures produce zero romanization rows by existing policy; actual stale romanization RPC rejection is separately exercised, not claimed as enabled romanization generation.

## AJ. Preparation overlap proof

PASS real A/B preparation overlap. A validly resolves Concept/occurrence before enrichment pause; B reuses the same canonical IDs, commits distinct B meaning and readiness. Stale A success/failure and Concept/link/occurrence/enrichment/terminal/failure surfaces reject; persisted snapshot stays unchanged. Each Video has exactly 1 Concept/LO, no duplicate occurrence, no stale JSONB snapshot overwrite. No dictionary links were generated by the existing no-op dictionary policy; stale link RPC was actually denied.

## AK. Persistence audit

Exact pre-cleanup snapshots include Video/work-intent IDs, both stages, generation, timestamps, epoch/token fingerprints, recovery count, transcript/segment/Concept/LO IDs and hashes, product readiness, downstream count, task IDs and actor timeline. Tokens/credentials are not persisted. Six successful pipeline cases each have 1 track, 1 segment, 1 Concept, 1 LO and exactly 2 stage intents. Shared-content before/after fingerprints match. See linked raw evidence and final verification below.

## AL. Cleanup

PASS. Only manifest-owned learners/associations/exclusive Videos/occurrences and unreferenced fixture-word Concepts removed; Auth sessions revoked and temporary learners deleted. No shared content deleted. Independent hosted query gives zero fixture Videos/intents/Library/transcripts/LOs/Concepts/profiles/Auth users; all intents and processing Videos zero. Two exact orphaned receipts restored and consumed as not_claimed, no purge. Independent Redis inventory: no queued lists, unacked 0, unacked_index 0, one inspector client. OS inventory contains no Python/Celery/API process after owned shutdown. Migration retained.

## AM. Documentation/ADR changes

Canonical development-qualified status updated; ADR-011 accepted after all live/security/cleanup/regression gates. ADR-010/6B-2B historical proof unchanged. Supabase skills informed grants/invoker/RLS and lock/partial-index checks without changing reviewed SQL or weakening project governance.

## AN. B2-01 status

**CLOSED.** Prior 6B-2B lost-publication/acknowledgement evidence remains intact; focused dispatch/admission/security tests pass and real Beat/dispatcher handoff/republication works under the new claim contract. The historical initial/handoff lost-publication fault suite was not rerun unchanged because its harness belongs to the retired claim API.

## AO. B2-02 status

**CLOSED on authorized development evidence.** All 16 closure conditions passed: migration, safe cutover, concurrent one-owner claim, DB time, death recovery, fresh identity, stale success/failure, both overlaps, duplicate delivery suppression, concurrent recovery, unstranding, role/grant checks, cleanup and regression.

## AP. Remaining 6B-2 debt

A09, broader synchronous content concurrency/partial visibility, retry/poison policy, duplicate provider cost, queue isolation, backpressure/capacity, managed topology/unsupported-pool bounds and observability remain open.

## AQ. Recommended next task

Recommend **6B-2D — Activity Materialization CAS / A09** for a separately authorized task. NOT begun.

## Exact live evidence

- [Migration, schema and actual-role security](content-worker-lease-fencing-migration-v6b2c.json).
- [Six actual death/pause/overlap cases and persistence audit](content-worker-lease-fencing-live-attempt2-v6b2c.json).
- [Real Celery retry, repeated races and stale transcript surfaces](content-worker-lease-fencing-live-retry-v6b2c.json).
- [Exact orphaned-receipt drain](content-worker-lease-fencing-broker-cleanup-v6b2c.json).
- [Independent cleanup/fingerprints and final closure](content-worker-lease-fencing-verification-v6b2c.json).

The [first run](content-worker-lease-fencing-live-v6b2c.json) stopped after races because the harness supplied fixture_finished, outside the existing processing-error enum (23514). Its fixture was cleaned; only the harness code was corrected to processing_failed/caption_track. Migration/schema unchanged. This was not counted as a successful pipeline gate.

Exact representative preparation overlap (UTC): Video `0b52f34e-d0e8-4fe6-bd4c-c91d70b64d2a`, intent `27163137-368a-488d-acac-1990e55a59ea`, generation 1. A claimed `05:12:02.797380`, lease expired `05:12:17.797380`, fingerprint `ab56c2a3930586d9`. B claimed epoch 2 at `05:13:23.700951`, fingerprint `9e2003a8cf2196c5`, recovery_count 1; terminal commit `05:13:30.155359`. A resumed and enrich_claimed_occurrence rejected at `05:13:34.943359`; task returned stale_claim. Business snapshot before/after stale resume SHA256 identical: `a4770eab3d9a2efead172273d13e3a6eaaf490be6db2fa4f3b261e90dd9621b9`. Five additional preparation surfaces rejected under A's same stale identity. All remaining cases and retry task IDs/timelines are in the linked JSON.

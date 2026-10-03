# 6B-2E — local implementation report (2026-10-01)

LATEST: 6B-2E-C isolated compile/requalification **READY FOR HOSTED RE-APPLY**.
[Corrective A–AA report and exact new hash](content-retry-corrective-report-v6b2e.md).
Hosted 2E remains unapplied; B2-04 OPEN. The failed original apply below is history.

Current checkpoint: owner authorized the hosted gate; unchanged migration failed
SQLSTATE 42601 and fully rolled back. [Dated live attempt/rollback report](content-retry-policy-live-report-v6b2e.md).
The policy inventory below remains local implementation, not hosted proof.

## A. Verdict

**BLOCKED: POSTGRESQL MIGRATION COMPILE FAILURE (42601).** Authorized unchanged apply failed and rollback verified. No fixtures/services started; do not deploy against old schema. [Reviewed cutover and proof plan](content-retry-policy-runbook-v6b2e.md).

## B. Pre-change retry behavior

Transcript Celery retries 3, preparation 2, exponential 60-second base; broad failures retried. Beat republishing resets Celery headers, and lease recovery was unlimited. Preparation also nested provider retries.

## C. Error taxonomy

Explicit transient/permanent/unknown vendor-neutral values; typed cause-chain classification, safe allowlisted codes, no raw-body/prose parsing.

## D. Transient failure policy

Same intent/generation, finite claims, DB-derived due time. Typed timeout/network, provider 429/temporary HTTP and known temporary SQLSTATE/Data API failures qualify.

## E. Permanent failure policy

Validation, known unavailable source, configuration and invariant failures terminate immediately; explicit retry disabled.

## F. Unknown failure policy

Terminate immediately rather than guessing transient. Existing authenticated explicit retry may start a fresh generation after repair.

## G. Retry authority model

PostgreSQL owns execution budget and schedule; Beat republishes due work. Active tasks max_retries=0; no countdown/ETA execution-retry authority. Delivery retry remains separate.

## H. Retry limits

Transcript 4 total claims; preparation 3. claim_epoch includes worker loss/reacquisition, not only handled failures. Duplicate unclaimed messages do not spend budget.

## I. Backoff/jitter policy

60/120/240 seconds transcript, 60/120 preparation, DB clock. No jitter without synchronized-load evidence. next_retry_at gates pending AND dispatched; delayed dispatch ACK may postpone publication but cannot bypass backoff.

## J. Durable failure semantics

Atomic fenced intent/product projection, safe failure metadata, terminal timestamps and cleared lease. Unknown failure-write outcomes remain reconciliation-pending; no unkeyed fallback.

## K. Poison-work handling

Permanent/unknown fail once; transient and lost-worker poison exhaust finite budget. Terminal intents excluded from dispatch. No DLQ/platform introduced.

## L. Explicit retry generation semantics

Preserve existing ownership/eligibility and admission RPC: new UUID/generation, old terminal history unchanged. Local model checks pass; hosted proof pending.

## M. Provider-error mapping

429 transient rate limit; 408/500/502/503/504 temporary; known 400/401/403/422 configuration permanent; refusal/invalid structured output permanent. Unexpected errors unknown. Async typed propagation removes nested retries without weakening schemas, prompts or thresholds.

## N. Duplicate-provider-cost policy

One current fenced owner plus finite claim budget; no exactly-once billing guarantee. Valid partial effects can be reused; crash recovery may repeat paid calls. No distributed lock/provider fallback.

## O. Queue-topology findings

One default queue; five registered legacy tasks, two dormant service producers, no mounted legacy HTTP producer. Fresh preflight found no responding workers or queued/unacked messages; no runtime starvation measurement.

## P. Queue-isolation decision

KEEP SINGLE QUEUE. Explicit concurrency 2/prefetch 1, unchanged ACK/time limits. Supported time-limit pool and controlled single-pool deployment required; replica-wide budgets and global latency fairness not claimed.

## Q. Legacy task decision

Retain registration/business code because external callers are unknown. Do not revive dormant tasks or mix them into the qualified V3 pool. Shared transcript helper log now emits only error type; broader legacy raw-error debt remains.

## R. Backpressure findings

Previously no durable admission/provider cap. Backlog, per-segment Data API pressure and sustainable throughput unmeasured.

## S. Admission-control decision

Prepared service-wide cap 50 active intents, one reconciler batch as a conservative safety policy, not measured capacity. Short advisory lock before Video lock; atomic count/admission, accepted reuse allowed at cap. Handoff cannot increase active count. Safe 503/content_backlog_full; rollback membership/intent.

## T. Provider-concurrency decision

Two worker slots bound serial stage-provider calls only in the documented single controlled pool. No distributed semaphore; account for all pools/replicas operationally.

## U. DB/Data API pressure findings

Bounded worker defaults and admission limit planned; per-object/segment calls remain. No hosted EXPLAIN/load measurement. Source-metadata ingress precedes admission and remains operations debt.

## V. Schema/migration changes

NOT DEPLOYED: 20261001041627_content_retry_policy_v6b2e.sql, SHA256 81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e. Intended four nullable metadata/due fields, CHECK and private RPC changes. Authorized actual PostgreSQL compile FAILED 42601; transaction rolled back. File unchanged; no corrective artifact applied.

## W. Security/grants

Prepared invoker/empty-search-path functions with explicit private service grants; old fail_claimed_content_work revoked even from service role. Existing RLS/current-owner/token checks retained. Actual role/RLS calls pending.

## X. Backend production changes

Typed policy/classifier, provider error status propagation, async extraction/enrichment propagation, DB-budget worker failure handling, fenced repository adapter, safe admission overload response and bounded Celery defaults. A09/assessment/review policy untouched.

## Y. Frontend changes

None. Existing Flutter/React failed-state presentation retained; no frontend regression claim.

## Z. Files created

app/domain/models/content_failure.py; app/services/content/failures.py; test/test_v6b2e_content_retry_policy.py; supabase/migrations/20261001041627_content_retry_policy_v6b2e.sql; scripts/preflight_content_retry_policy_v6b2e.sql; this report; content-retry-policy-runbook-v6b2e.md; root ADR-012.

## AA. Files modified

app/core/celery.py; app/services/ai/providers.py; app/services/ai/candidate_extraction.py; app/domain/services/learning_content_preparation.py; app/services/content/learning_factory.py; app/workers/v3_content_processor.py; app/repositories/v3/video_work_intents.py; app/domain/services/learner_library.py; app/services/video/youtube_service.py; test/test_v6b2c_content_claims.py; canonical ASYNC_RELIABILITY/SCALING_STRATEGY/AUDIT_6B0 and ADR index. Pre-existing unrelated work preserved.

## AB. Focused tests

Latest post-failure run: 208 passed, 16 warnings, 4.90s (2E/2C/2B/2D/auth/legacy-authority). Earlier broader local run: 319 passed, 16 warnings, 12.70s. 41 new 2E cases included. No live credentials/quota required; neither run compiled SQL.

## AC. Full backend regression

Latest post-failure venv/Scripts/python.exe -m pytest test -q -rs: 1294 passed, 6 skipped, 16 warnings, 10.47s. Six opt-in live-semantic-provider skips; existing Pydantic/gotrue/FastAPI warnings and pytest async-scope warning. No hosted fixture created.

## AD. Transient-failure proof

Local actual-task injected exceptions/typed propagation/scheduling tests pass. Real DB-clock + Beat proof E1 NOT RUN.

## AE. Permanent-failure proof

Local typed policy/worker terminal tests pass. Hosted terminal persistence/no-redelivery E2 NOT RUN.

## AF. Retry-exhaustion proof

Local 4/3 finite claim model/source guards pass, including crash budget. Real PostgreSQL exhaustion E3 NOT RUN.

## AG. Explicit-retry proof

Local fresh-generation model/history guards pass. Real authenticated new generation and old-row hash E4 NOT RUN.

## AH. Poison-vs-healthy-work proof

Local two-slot progress model passes; not a real worker fairness proof. E5 NOT RUN.

## AI. Broker-loss-during-retry proof

Local delivery-loss model preserves intent/budget. Real Redis + process + Beat E6 NOT RUN.

## AJ. Worker-loss-during-retry proof

Local stale-owner and finite recovery model pass; real actor death, expiry and new-owner E7 NOT RUN.

## AK. Queue-routing proof

Local configuration assertions pass; topology unchanged. Real preflight queue/unacked inventory empty, worker inspect null. No worker startup/runtime routing certification because migration failed.

## AL. Backpressure proof

Local locked admission model and safe 503 adapter pass. Independent real PostgreSQL last-slot race E8 NOT RUN; source text is not concurrency proof.

## AM. Hosted proof

New owner approval received for exact original hash ONLY development sqlcckgdfxyrepqawahn. Read-only preflight passed; one unchanged migration apply failed SQLSTATE 42601. Rollback/history/schema/fingerprints verified unchanged. E1–E9 NOT RUN. No fixture provisioning, queue purge or service startup; no hotfix/reapply. New corrective artifact needs review/exact-hash authorization.

## AN. B2-01 status

CLOSED on prior authorized development evidence; preserved locally, not newly certified for 2E deployment.

## AO. B2-02 status

CLOSED on prior authorized development evidence; fencing/lease retained. New finite recovery policy awaits live qualification.

## AP. A09 status

CLOSED on prior authorized development evidence; no A09 runtime/schema change. Focused regression included.

## AQ. Remaining async-reliability debt

B2-04 OPEN until 2E hosted gates pass. MUST FIX IN 6B-2F: combined startup/fault/side-effect matrix, qualified pool/time limits, effective concurrency/fairness and pressure/security regression. B2-03 broader synchronous races separately scoped.

## AR. Scale-triggered debt

Measured queue isolation, per-principal fairness, replica-wide provider budget, cap tuning and DB/Data API throughput. No blanket release blocker without measured trigger.

## AS. Operations/observability debt

6B-4: managed Beat/worker supervision, secret/TLS policy, redacted diagnosis/alerts, source ingress pressure and dormant-task invocation review.

## AT. Documentation/ADR changes

Canonical reliability/scaling/audit updated; proposed ADR-012 specializes ADR-010/011 without replacing them. Runbook covers exact cutover, E1–E9, security/audit/cleanup. Supabase skills informed short transactions and narrow invoker grants; no tool/runtime dependency installed.

## AU. Recommended next task

Prepare/review separate corrective migration with actual PostgreSQL compile coverage, then authorize its exact hash and resume 6B-2E. Do NOT begin 6B-2F or deploy new workers on old schema.

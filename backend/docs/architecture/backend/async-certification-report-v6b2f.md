# 6B-2F — Certification preparation report

Historical preparation checkpoint. Live authorization was subsequently granted;
the [current live report](async-certification-live-report-v6b2f.md) is **BLOCKED**:
mandatory P2 confirmed an async release blocker. Counts below are preparation-only.

2026-10-01. [Exact matrix, execution boundaries and approval scope](async-certification-runbook-v6b2f.md).
[Fresh redacted read-only preflight and regression](async-certification-preflight-v6b2f.json).
All live scenario results below are NOT RUN this round. Historical evidence is
referenced only for reuse/closure preservation, never recast as new certification.

## A. Verdict

**READY FOR 6B-2F LIVE CERTIFICATION — plan/preparation checkpoint.**
Final certification is **BLOCKED pending explicit 6B-2F live authorization**, not a
discovered hosted correctness failure. Section13 of the task expressly prohibits
carrying over 2E approval. No PASS/6B-2 closure claimed. New preparation comprises
offline 29-scenario catalog/coverage gate, read-only broker probe, 20 local guardrail
tests, reviewed harness reuse boundaries and exact fault/cleanup runbook. Live actor
adaptation is still required as documented; this is not an automated turnkey runner.

## B. Certification environment

Intended ONLY development sqlcckgdfxyrepqawahn. Current project ACTIVE_HEALTHY,
PostgreSQL17, environment/config and existing broker SHA match. Redis authenticated
PING PASS outside sandbox; queued0/unacked0. No other project accessed, no endpoint
replacement, no Worker/Beat/API certification services started.

## C. Fault matrix summary

F01–F24: all nine required planning fields populated in
[offline matrix source](../../../scripts/certification_plan_v6b2f.py), before any
fault execution. All statuses NOT RUN. Local tests enforce exactly24 fault plus5
restart IDs, required fields and refusal to promote old-round results.

## D. Startup/restart matrix

S01 API/pending, S02 worker/queued, S03 Beat/future-due, S04 claimed-worker restart,
S05 full service restart/pending mapped. All NOT RUN; fresh PIDs/exits, durable
snapshots and actual Beat delivery required. No manual enqueue as recovery proof.

## E. F01 lost initial publish

NOT RUN. Scoped post-commit publication loss then automatic Beat required.
[2B history](durable-content-work-intents-live-report-v6b2b.md) preserved.

## F. F02 broker unavailable

NOT RUN. Real owned producer connect failure through Kombu, default2s I/O bounds,
durable PostgreSQL admission and subsequent original-broker Beat recovery planned.
Existing local blackhole unit test passes, NOT hosted certification. No shared broker shutdown.

## G. F03/F04 worker death

NOT RUN. Both stages, actual after-claim exit and processing audit; those effects
commit together, not two artificial SQL windows. Natural expiry/new owner required.

## H. F05/F06 stale worker fencing

NOT RUN. Pause actual A; B commits; release A to current write/failure surfaces;
require business-table hashes unchanged. Historical 2C failure trap is revoked:
use current record_content_work_failure, not the old RPC as a stale-token test.

## I. F07/F08 duplicate publication

NOT RUN. Two real receipts and post-publish/pre-ACK producer exit; one logical
intent/downstream generation and canonical content. Redis dedup not assumed.

## J. F09/F10 transient retry/restart

NOT RUN. DB future due + same UUID/gen, restart Worker/Beat before due, epoch2
success; before-due duplicate cannot acquire. Unknown RuntimeError is NOT transient.

## K. F11 broker loss during retry

NOT RUN. Scoped publisher failure while due; epoch/budget unchanged until real
claim, later normal Beat succeeds. No due-time rewrite/manual delivery.

## L. F12 exhaustion

NOT RUN. Transcript4/preparation3 actual claims; at least two extra real Beat
executions after terminal, byte-equivalent terminal state/no resurrection.

## M. F13 permanent failure

NOT RUN. First claim terminal with product failure; actual later Beat exclusion.

## N. F14 unknown failure

NOT RUN. First claim terminal, safe allowlisted metadata; no automatic loop.

## O. F15 poison vs healthy

NOT RUN. Qualified two-slot/prefetch1/single queue; healthy finishes before poison
exhaustion. Deterministic adapters, no live AI quota dependency or queue split.

## P. F16 worker loss during retry

NOT RUN. Epoch1 transient then kill epoch2; natural expiry+Beat obtains fresh
epoch3/token under same UUID/gen/budget; stale failure/write reject.

## Q. F17/F18 admission capacity

NOT RUN. Exclusive49 active, independent barrier admissions yield202/503,
max50, loser membership/intent0. Current-owner terminal releases capacity.

## R. F19–F22 materialization races/crashes

NOT RUN. Reuse reviewed independent 2D HTTP actor mechanics, fresh owned activities:
X/Y convergence, lost receipt, exit71 before CAS/72 after CAS, fresh process retry.
Canonical prompt/expected hashes only, no hidden answer export or schema change.

## S. F23 explicit retry generation

NOT RUN. Eligible owner retry new gen/UUID, old terminal full-row hash unchanged;
wrong owner denied. Permanent retry remains ineligible per existing policy.

## T. F24 security bypass

NOT RUN. Actual hosted anon/authenticated table/RPC mutation attacks planned
only after approval. Fresh catalog ACL checks PASS but are NOT role-execution proof.

## U. Cross-scenario invariant audit

I1–I10 audit assigned to each scenario/group: no work loss/strand, stale rejection,
finite retries/terminal permanence, immutable old generation, duplicate canonical
suppression, one CAS winner, server authority, no manual repair. Live audit pending.

## V. Network/deadline assessment

Current source/config: JWT/JWKS5s, YouTube metadata requests10s, OpenAI structured
provider configured timeout/no SDK retries, producer socket/connect2s each.
Installed Supabase2.10.0/PostgREST default per-I/O timeout120s; app create_client
does not override it. Multiple auth/ownership/DB/projection calls add latency;
there is no unified whole-request deadline. DNS may exceed a nominal per-I/O
budget; incremental reads can extend total wall time. No new timeout measurement
over hosted learner mutation was authorized. Prior actual40.471s trace remains
[historical measured evidence](admission-redis-recovery-report-v6b2er.md).

YouTube transcript wrapper uses vendor fetch/list without an explicit app deadline;
its effective total bound is unqualified, not falsely called infinite by measurement.
Admission metadata before transaction/response projection can dominate latency.
Whole HTTP/DB latency tuning: **6B-4 OPERATIONS DEBT**, conditional on preservation
of durable identity/reconciliation. A latency failure causing unsafe recreation or
lost accepted work would instead be an async blocker. No global deadline implemented.

## W. Worker hard-limit/pool assessment

Static/current default lease2100 > hard1800 > soft1500; concurrency2, prefetch1,
single default queue/early ACK unchanged. Actual previous development pool was
threads; no current worker was started. Installed thread TaskPool has no timeout
handler. Config values do NOT establish enforcement. Official
[Celery5.4 time-limit guidance](https://docs.celeryq.dev/en/v5.4.0/userguide/workers.html#time-limits)
requires supported pool/platform; Windows threads is not that qualification.

Conditional unsupported-pool indefinite saturation preventing the reconciler from
running is **ASYNC RELEASE BLOCKER**, not merely scale debt. It has not been
injected live here and is not a newly demonstrated state violation. Do not claim
combined hung-slot correctness or hard-limit proof from ordinary process-kill tests.
Supported topology availability/proof must be resolved explicitly at certification;
no WSL/container/Linux tooling installed or new infrastructure assumed. Aggregate
multi-replica capacity ONLY is **6B-5 SCALE-TRIGGERED DEBT**.

## X. Data-integrity audit

Fresh hosted read-only counts: Videos4, transcripts4, segments504, Concepts28,
LOs28, activities8; Attempts/Assessments/Applications/ReviewStates/ReviewEvents4
each. All six shared full-row hashes match final2E-R evidence, intents0.
No new pedagogical, learner or content fixture mutation.

## Y. Security/grants audit

Current six inspected RPCs invoker/empty search_path; anon/auth execute false;
service current five true, obsolete failure false. Intent/activity RLS enabled;
anon/auth INSERT/UPDATE/DELETE false. Retry RPC hashes match deployed2E evidence.
Complete trigger/signature/intermediate-RPC/security-role live audit still required.
Skill guidance informed narrow catalog checks, not authorization or new SQL.
Supabase changelog Markdown fetch unsupported; no feature/schema implemented.

## Z. Cleanup

No 6B-2F hosted fixtures or services were created, so no hosted delete/service kill
needed or performed. Fresh broker inventory queued0/unacked0, intents0 and shared
hashes unchanged. Active/reserved/scheduled inspect NOT RUN; no false claim of
remote worker quiescence. Independent final live cleanup remains mandatory.

## AA. Focused regression

Fresh **265 passed,16 warnings,7.64s**: new20 plan guards plus previous245 publisher,
admission, retry/corrective, durable dispatch, lease, CAS, auth/legacy/security.
Initial command used wrong security filename and collected no tests; corrected to
test_v5l1_supabase_security.py. No suppressed test failure or new skip.

## AB. Full backend regression

Fresh `venv/Scripts/python.exe -m pytest test -q -rs`:
**1331 passed,6 skipped,16 warnings,12.73s**. Six preexisting opt-in semantic-provider
cases at lines26/58, no external quotas required. Existing asyncio/Pydantic/gotrue/
FastAPI deprecations retained. No frontend production change/test claim.

## AC. B2-01 status

CLOSED on prior authorized development evidence, preserved; not new live rerun.

## AD. B2-02 status

CLOSED on prior authorized development evidence, preserved; not new live rerun.

## AE. A09 status

CLOSED on prior authorized development evidence, preserved; not new live rerun.

## AF. B2-04 status

CLOSED on prior authorized development evidence, preserved; not new live rerun.

## AG. New release blockers

No observed new hosted correctness violation. Conditional unsupported-pool
indefinite saturation risk above is classified async release blocker for such a
deployment; supported pool proof not available here. Authorization is a process
gate, not evidence of broken architecture. B2-05 remains OPEN/unqualified.

## AH. 6B-4 operations debt

Network/DNS/TLS/secret operations, total HTTP/DB deadlines/response-projection
resilience, supervision and Beat liveness; metrics recommendations in runbook
only. No instrumentation platform implemented or debt falsely closed.

## AI. 6B-5 scale-triggered debt

Multi-replica concurrency/provider budget, fairness, sustainable Data API capacity,
cap tuning/queue split after measured pressure. No load testing or semaphores.

## AJ. Safe-defer debt

Existing deprecation warnings and dormant legacy registrations (not allowed into
qualified hot path). Historical harness adaptation is preparation work, not proof.
Broader synchronous content B2-03 remains outside this certification scope.

## AK. Async Reliability final status

**NOT COMPLETE — awaiting authorized combined live certification.**
Do NOT mark COMPLETE — DEVELOPMENT QUALIFIED until all29 gates, invariants,
supported topology assessment, security, cleanup and fresh regression pass.

## AL. Recommended next macro task

First obtain explicit6B-2F authorization using the exact runbook scope; finish
certification, not a new reliability phase. If PASS later: close6B-2 and perform
project-level roadmap review. No6B-2G/3/4/5/product implementation begun.

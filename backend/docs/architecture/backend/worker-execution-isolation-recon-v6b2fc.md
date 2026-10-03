# 6B-2F-C — Execution isolation reconnaissance / decision gate

2026-10-01. **BLOCKED on supported deployment-runtime selection.** No corrective
production code, installation, hosted mutation, worker process or migration in
this checkpoint. This report is not local P1/P2 qualification or hosted readiness.
Owner task requires actual intended deployment compatibility, not an assumption
that local Windows or a currently unavailable Linux container is the release runtime.

## A. Verdict

BLOCKED: deployment runtime/supervision contract is unspecified; local corrective
P1/P2 cannot yet run on a selected, configured environment. Await owner choice.

## B. Confirmed P2 root cause

[Exact prior live proof](async-certification-live-report-v6b2f.md), unchanged.
Celery thread TaskPool uses ThreadPoolExecutor.submit(apply_target, ...).
Its on_apply discards timeout callback/options via **kwargs; it has no process
timeout handler or forcible thread termination. A blocked Future remains occupied.
Both Content tasks block after hosted claim; parent worker stays alive, active2.
Reconciler delivery is reserved but executor has no free thread. Beat publishes
commands only; it cannot free execution capacity or recover PostgreSQL itself.
Configured soft/hard values alone do not enforce deadlines on this pool.
[Celery5.4 supported time-limit guidance](https://docs.celeryq.dev/en/v5.4.0/userguide/workers.html#time-limits).

## C. Current worker topology

Previously live-qualified development: Windows, Python3.13.1, Celery5.4.0,
`--pool=threads --concurrency=2 --prefetch-multiplier=1`, single celery queue;
separate Beat process,60s reconcile schedule. Task limits1500/1800, lease2100.
Own proof actors were launched by harness and stopped after cleanup, not a managed
deployment. Actual previous runtime proof is in the linked report. No new worker
started or runtime task publication this round.
Equivalent historical Windows command:
`venv/Scripts/celery.exe -A app.core.celery:celery_app worker --pool=threads --concurrency=2 --prefetch-multiplier=1 --loglevel=info`.
This command is NOT release-supported for the bounded-execution invariant.

## D. Deployment/runtime constraints

Repo discovery found no Dockerfile/Compose/systemd/deployment supervisor contract.
Intended deployment OS and supervision are not established by accepted ADR008/011/012.
Fresh read-only escalated checks: Docker client exists but daemon Linux engine pipe
`dockerDesktopLinuxEngine` not found. WSL distributions Ubuntu/docker-desktop exist.
Ubuntu is Linux/Python3.12.3, backend mount present. import probes: celery false,
redis false, pytest false, supabase true; redis-server command absent. No dependencies
installed, daemon launched or host broker used as a substitute isolated broker.
Question sent to owner: choose Linux/prefork, retain Windows native, or provide existing
deployment contract. Neither environment is claimed qualified.

## E. Candidate options considered

A: Linux Celery prefork is preferred candidate if deployment supports it: mature
child hard-kill/replacement, same queue/concurrency, no new business recovery.
B: bounded Windows execution via mature external process isolation/supervision
needs an actual supported runtime design; do not build a custom orchestration system.
C: independent recovery capacity alone insufficient: it cannot terminate all hung
Content threads or make Content replacement possible. No queue split proposed here.

## F. Selected corrective design

Not selected/implemented pending runtime decision. Provisional minimal candidate:
Linux prefork2/prefetch1/single queue; parent replaces hard-killed children; existing
PostgreSQL lease expiry, finite claim budget and Beat reconciliation recover work.
An actual deployable launcher/supervisor and isolated proof must precede support claims.

## G. Why selected design closes B2-05

Not proven. Candidate closes only if observed hard termination, replacement PIDs,
reconciler execution and legitimate Content completion occur automatically for P1/P2.
Parent loss/restart contract must also be specified, not assumed from shell launch.

## H. Worker/client process-safety audit

`app/db/supabase.py` constructs anon and service singleton clients at import;
`app/workers/v3_content_processor.py` imports service client as a module alias.
Forked children can inherit client/transport state; resetting only the DB module
global would leave worker aliases stale. Candidate implementation must ensure
child-local client construction and actual worker references use it. Existing
legacy tasks also import anon/service aliases and are not proof of fork safety.
Factories build YouTube/source, provider OpenAI/httpx and repositories per task;
no active V3 dependency on thread-local fixtures/global lock identified in inspected
factories/worker. Test harness thread-local behavior is not production authority.
Active V3 worker is synchronous; legacy worker creates event loops and remains
outside qualified V3 execution. Full connection/cache/import audit and child PID
client identity tests remain necessary once runtime selected. No reset code applied.

## I. ACK/recovery semantics

Fresh offline app configuration: task_acks_late=False,
task_reject_on_worker_lost=None (Celery default false behavior), no configured
broker visibility override (Kombu Redis default3600s; not delivery-recovery proof).
Task is acknowledged early. Hard-kill recovery must be durable PostgreSQL running
intent -> natural lease expiry -> reconciler -> same intent/new epoch, not presumed
broker redelivery. Do not enable late ACK/reject-on-loss to create a competing loop.

## J. Timeout/lease relationship

Preserve hard1800 < lease2100, margin300; soft1500 < hard1800.
Replacement needs to be observed before recovery work executes, not assumed.

## K. Production defaults

Unchanged1500/1800/2100, concurrency2/prefetch1/single queue, Beat60s, claim budgets4/3.
Celery configuration default worker_pool is prefork, but prior explicit CLI selected
threads; default configuration is not actual supported-runtime qualification.

## L. Test-only overrides

Not applied. Proposed guarded isolated proof soft5/hard10/lease15, hard hang ignores
soft signal deliberately to exercise forcible termination. Use isolated Redis and
local persistence, never silently connect to backend/.env hosted credentials.

## M. P1 one-slot proof

Corrective topology NOT RUN. Historical threads P1 does not prove hard termination.

## N. P2 all-slot proof

Corrective topology NOT RUN. Historical threads P2 remains FAIL.

## O. Capacity-replacement proof

NOT RUN. Require parent PID stability, two hung child PIDs, actual deaths, replacement
child PIDs/timestamps and successful tasks on replacement capacity.

## P. Reconciler-after-starvation proof

NOT RUN. Require automatic Beat receipt execution after replacement; no manual call.

## Q. Real Content work recovery proof

NOT RUN. At least one actual V3 intent through claim/hang/death/expiry/new claim/terminal.
Local isolated proof first; hosted needs separate explicit authorization.

## R. Repeated-hang/budget proof

NOT RUN. Existing ADR012 charges every claim including worker-loss recovery;
replacement increments epoch under same generation; repeated transcript4/preparation3
claims must terminal and stay terminal across further Beat cycles. No retry-policy change.

## S. Healthy-work proof

Corrective topology NOT RUN; require healthy progress both beside P1 and after P2.

## T. Fencing regression

Not newly run at reconnaissance gate; historical regression retained as historical only.

## U. Retry-policy regression

Not newly run; no policy/code change.

## V. Durable-dispatch regression

Not newly run; no dispatch change.

## W. Materialization regression

Not newly run; no CAS change.

## X. Security/authority impact

No auth/schema/grant/provider authority changes, no hosted query or mutation this round.
Supabase skill informed client-lifecycle audit; changelog Markdown fetch unavailable.

## Y. Database changes

NONE. No migration expected/authorized; no hosted fault injection.

## Z. Backend production changes

NONE. Do not add an unqualified production pool change before runtime selection.

## AA. Deployment/config changes

NONE. No dependency install, Docker startup, WSL provisioning or new supervisor.

## AB. Files created

This reconnaissance report only.

## AC. Files modified

Canonical ASYNC_RELIABILITY and SCALING_STRATEGY: pending-runtime correction status
only, not architectural acceptance. Pre-existing dirty worktree preserved.

## AD. Focused tests

NOT RUN this checkpoint: no production/test change. Prior2F269 passed is historical,
not corrective evidence. Required focused gates remain before hosted readiness.

## AE. Full backend regression

NOT RUN this checkpoint. Prior2F1335 passed/6 opt-in skips is historical only.

## AF. Documentation/ADR changes

Runtime options/evidence and exact blocker documented. No ADR accepted or new
runtime declared supported without owner decision and qualification.

## AG. B2-01 status

CLOSED on prior scoped development evidence; unchanged.

## AH. B2-02 status

CLOSED on prior scoped development evidence; unchanged.

## AI. B2-04 status

CLOSED on prior scoped development evidence; unchanged.

## AJ. A09 status

CLOSED on prior scoped development evidence; unchanged.

## AK. B2-05 status

OPEN — confirmed release blocker, not downgraded.

## AL. Async Reliability status

NOT COMPLETE — all-slot threads starvation prevents automatic recovery.

## AM. Hosted qualification status

NOT READY. Runtime selection and local corrective P1/P2/budget proof pending;
no hosted authorization inferred from prior2F approval.

## AN. Recommended next action

Owner specify intended worker runtime/supervisor: accept Linux/prefork candidate
and provisioning scope, or supply Windows-native deployment constraints. Then
implement smallest compatible correction, run isolated proof/regression and report
readiness before requesting hosted authorization. Do not begin another phase.

# 6B-2F-C2 — Linux prefork / post-fork lifecycle local qualification

2026-10-01. [Runtime inventory/reproduction/hosted plan](linux-prefork-runtime-v6b2fc2.md).
[Local live artifact](prefork-local-live-v6b2fc2.json);
[independent event/termination audit](prefork-local-independent-audit-v6b2fc2.json).
[Final cleanup/regression record](prefork-cleanup-regression-v6b2fc2.json).
All qualification below is isolated local Ubuntu WSL, not hosted Supabase proof.

## A. Verdict

**READY FOR B2-05 HOSTED LIVE QUALIFICATION.** Local P0/P1/P2, automatic child
replacement, real local PostgreSQL intent recovery, repeated-hang4/3, healthy
after kills and regression PASS. B2-05 remains OPEN; no hosted rollout/fault run.

## B. Runtime decision applied

Owner-final direction: **SUPPORTED CONTENT WORKER: Linux + Celery prefork**.
No equally supported Windows-thread production topology. Implementation and docs
reflect that direction without claiming staging/production certification.

## C. ADR-013 status

PROPOSED conservatively pending separate authorized hosted proof, despite local PASS.
[ADR-013](../../../../docs/architecture/adr/013-linux-prefork-worker-execution-topology.md).

## D. Current/previous thread topology

Previous Windows3.13.1/Celery5.4 threads2/prefetch1 P2 remains FAIL.
Windows API/unit/non-Celery development permitted. Windows threads/solo:
**NOT RELIABILITY QUALIFIED**, cannot close B2-05.

## E. Supported prefork topology

Linux, prefork2/prefetch multiplier1/single celery queue, separate Beat.
Actual local pool `celery.concurrency.prefork:TaskPool`, parent1114/two initial
children1120/1121, actual prefetch_count2. Parent automatically supervises child
replacement; no manual worker restart. External parent/Beat supervision remains
operations/deployment scope, not implemented by a generic custom manager.

## F. Pre-fork resource inventory

Full classified inventory in runtime document: Supabase/PostgREST/auth/session,
httpx/OpenAI, source/vendor wrapper, native tokenizer, Celery/Kombu producer pools,
cache mutexes, repositories/services, loops/thread locals and plain metadata.
Connected/native resources POST-FORK REQUIRED; configuration/definitions/plain
data SAFE PRE-FORK. No active module-owned connected provider/service found beyond
the corrected Supabase/native tokenizer lifecycle.

## G. Supabase lifecycle correction

Import no longer constructs clients. Lazy per-process cache + stable proxy aliases;
register_at_fork drops inherited references and replaces mutex, explicit PID check
also rejects inherited ownership. Each child creates/reuses its own SDK client.
The actual proof deliberately warms parent1114 SDK HTTP client before fork, then
records independent client construction in every executing/replacement child.
No vendor raw error/credential logging. Unconfigured proxy fails closed.

## H. HTTP/provider lifecycle correction

Active source/OpenAI factories already construct clients inside tasks, unchanged
provider interface/schema/validation/retry. No pre-fork connected provider retained.
Optional Cutlet engine now lazy PID-owned. Normal child shutdown closes initialized
Supabase auth/PostgREST clients; hard SIGKILL uses OS teardown. No global deadline
framework or new provider concurrency mechanism.

## I. Repository/service lifecycle correction

Stable proxy prevents old imports retaining parent SDK client. V3 task repositories
and claim-scoped factories constructed inside execution, no module-level cached
concrete repository/service introduced. Alias/repository PID transition tests PASS.

## J. Fork-safety tests

Actual Linux fork PASS: parent factory instance not reused, same-child reuse, two
independent child PIDs, inherited locked mutex replaced. PID transition, parallel
first access, shutdown, anon/service separation, repository alias, no network
creation on worker import, optional native engine and launcher guard covered.
Windows skips ONLY actual fork case; Linux executes it, no new Linux skip.

## K. WSL environment

Ubuntu Linux/Python3.12.3; Celery5.4.0, billiard4.3.0, Kombu5.6.2,
Supabase2.10.0/PostgREST0.18.0/httpx0.27.2, Redis server7.0.15.
Backend requirements source used, no Docker or unrelated toolchain install.
Owner-authorized python3.12-venv prerequisite installation also upgraded matching
Ubuntu Python packages; redis/PG binaries downloaded/extracted into task directories,
not system services. Reusable final venv `/var/tmp/deeplingo-prefork-v6b2fc2-env`.
Other resolved versions in independent audit; no complete dependency lock claimed.

## L. Canonical worker command

From Linux backend root: `python -m scripts.run_content_worker`.
Equivalent `celery -A app.core.celery:celery_app worker --pool=prefork --concurrency=2 --prefetch-multiplier=1 --queues=celery --loglevel=INFO`.
Beat separate: `celery -A app.core.celery:celery_app beat --loglevel=INFO`.
Launcher rejects non-Linux; no new Celery app.

## M. Production timeout/lease configuration

Unchanged soft1500 < hard1800 < lease2100; margin300, Beat60s, early ACK,
task_reject_on_worker_lost default false, claim budgets transcript4/preparation3.

## N. Test-only timeout/lease configuration

Guarded loopback-only test environment: soft5 < hard10 < lease15, Beat2s.
Producer message AND worker task limits overridden. Fixture hang ignores soft
SIGUSR1 specifically to require hard SIGKILL. DB retry60/120/240 never rewritten.
Runtime stats still report production defaults1500/1800; actual per-message hard10
verified by kill receipts. These are not production/default configuration changes.

## O. Prefork smoke proof

PASS: parent1114, children1120/1121; real SDK loopback REST -> service-role local
PostgreSQL claim/terminal RPC, deterministic Content task completes. Worker/Beat
actor source SHA matches current app+harness:
`1b8aa610eaa5add078d394935ed5d9129283e2212f400a7dce8c2189930f33f3`.

## P. P1 one-slot hang

PASS: child1120 hangs10:18:26.526425 UTC; other child1121 finishes healthy transcript
10:18:27.074181 UTC. Hard limit10s at10:18:36.505; SIGKILL exit1120 at10:18:36.613.
Replacement1226 starts10:18:36.756288. Parent1114 stays alive.

## Q. P2 all-slot hang

PASS: transcript child1226 hangs10:18:37.239260 UTC; preparation1121 hangs
10:18:37.234342. Both hard-killed10:18:47; replacements1263/1264 appear automatically.
Actual Beat publishes while both blocked; two reconciler receipts reserved, later
execute on replacements. No manual call/reset/restart.

## R. Child termination evidence

Independent audit correlates all12 hanging child PIDs with actual Celery hard10s
and SIGKILL receipts:1120,1121,1226,1263,1264,1881,1970,2005,2064,2631,2670,3835.
P2 SIGKILL exits1226 at10:18:47.374 UTC and1121 at10:18:47.384.
Worker logs use UTC+07; normalized times here UTC. Not mere timeout logging.

## S. Child replacement evidence

P2 replacements1263 at10:18:47.522032 UTC,1264 at10:18:47.621686, same parent1114.
Across14 total child starts, fresh SDK clients and subsequent successful/recovery
tasks recorded. No controller/shell restart as recovery.

## T. Reconciler-after-starvation proof

Reserved `ccf2098b-07a5-4b2d-8d40-a083f671b878` executes on1263 at10:18:47.675891,
recovered1. Reserved `5a24d5c0-1d01-44b7-970e-d3eb69dc836b` executes1264 at
10:18:47.688585. Beat remains publisher, not DB recovery executor.
Later natural lease expiry and durable backoff drive recovery of P2 intents.

## U. Real Content intent recovery

Existing production Content task/repository/dispatcher execute unchanged local
PostgreSQL claim/recovery/failure/completion functions. P1 intent
`846386ab-20ab-4664-8d79-d483aebfdd73`, P2 transcript
`55907ce2-e779-4332-9657-63c7c1c8d265`, P2 preparation
`e60f5065-72ef-4112-bed5-d062ce0223e1`: same UUID/generation1, epoch1 running
-> child death -> natural expiry/pending/due -> epoch2 completed, recovery_count1.
No manual state reset/enqueue. Fixture REST is a test bridge, not a real Supabase
Auth/PostgREST deployment. Deterministic work services do not certify full semantic
occurrence generation or hosted security; hosted gate must use complete fixture pipeline.

## V. Transcript-stage result

P2 epoch2 transcript terminal10:19:53.340646 UTC; original killed child cannot resume.
Repeated transcript hard hangs terminal epoch4/recovery4 at10:28:05.257465.

## W. Preparation-stage result

P2 epoch2 terminal10:19:53.435558 UTC. Repeated preparation hangs terminal
epoch3/recovery3 at10:23:51.220097. Shared prefork primitive exercised on both tasks,
including downstream preparation hangs and replacement SDK construction.

## X. ACK behavior

Early ACK configuration unchanged; Content is not recovered by assumed broker
redelivery. Original task and subsequent redispatch IDs are distinct; authoritative
path is persisted lease/backoff/new claim. Reserved reconcilers recorded ACKfalse;
the later active snapshot was empty after hard termination, not claimed as a
simultaneous active2 ACK snapshot. Duplicate transport remains claim-fenced.

## Y. Fencing regression

New epochs and distinct token fingerprints under same generation verified in local
events; killed PIDs physically gone, cannot later resume/write. Existing claim/stale
success/failure/intermediate-write regression PASS. No new hosted paused-stale attack
claimed; prior B2-02 scope retained and hosted corrective fencing gate still required.

## Z. Retry-budget interaction

Every hard-killed claim counts; process replacement never resets epoch/generation.
PostgreSQL recover_expired_content_work owns60/120/240 scheduling and finite terminal
failure, not Celery retries/supervisor policy. No retry/RPC change.

## AA. Repeated-hang exhaustion

PASS: transcript4 claims / preparation3 claims, terminal `transient/lease_lost`,
next_retry_at null, recovery4/3; row snapshots identical after extra Beat cycles.
Independent audit finds4 actual reconciliation completions after latest exhaustion;
no resurrection. Total final15 intents:13 completed,2 failed, no pending/running.

## AB. Healthy-work-after-kills proof

PASS: parent1114 persists; final healthy transcript intent
`9309e8b2-e926-4dea-8564-d818bf29cf0f` completes10:28:11.426095 UTC and downstream
preparation completes before graceful cleanup. No task-created manual restart.

## AC. Resource/client lifecycle observations

Parent plus14 child SDK factory PID records, one construction per PID, repeated
same-child use including hundreds of reconciliation operations. No observed closed
session/fork/socket/loop ownership or shutdown errors. Not full FD leak/load certification.
All owned actor/child processes stopped; independent OS inspection found no task
actors. Private PG cluster stopped and removed, including all exclusive fixtures;
no recoverable DB fixture remains, redacted evidence retained. No shared content
or shared Redis touched/purged. Final reusable venv retained, no service left running.

## AD. Database changes

No new migration, no deployed schema/RPC change. Existing local representative
fixture bootstrapped with current RPC SQL and missing existing Video columns for
completion coverage; this is local test schema, not a corrective production schema.

## AE. Hosted changes

NONE. No hosted connectivity/mutation/fault injection used; all SQL private UNIX
socket, HTTP127.0.0.1, Redis exclusive loopback. No previous authorization reused.

## AF. Backend production changes

Supabase lazy PID cache/proxy and shutdown lifecycle; optional native tokenizer
lazy PID cache; explicit prefork default and canonical Linux launcher. Semantic
schemas/providers/authority/lease/retry/CAS unchanged.

## AG. Deployment/config changes

Pin Celery5.4.0; pin FastAPI0.115.0 established baseline after initial fresh WSL
dependency resolution0.142.2 yielded7 route-inspection failures (1343 PASS/6 skips).
No softened tests; subsequent Linux full PASS. Celery/billiard/Kombu/Supabase hard
termination mechanism unchanged by FastAPI/Starlette pin. WSL /tmp venv vanished
after shutdown; setup moved to /var/tmp and fresh final regression repeated.

## AH. Files created

app/db/process_clients.py; scripts/run_content_worker.py; setup_prefork_wsl_v6b2fc2.sh;
setup_isolated_redis_v6b2fc2.sh; qualify_prefork_v6b2fc2.py;
verify_prefork_evidence_v6b2fc2.py; two test_v6b2fc2_* suites; runtime/report/evidence;
canonical ADR013. No alternate backend dependency manifest or new migrations.

## AI. Files modified

app/db/supabase.py, app/core/celery.py, app/services/content/providers.py,
requirements.txt; ASYNC_RELIABILITY/SCALING_STRATEGY/ADR index and historical6B-2F
runbook/report pointers; AGENT_TOOLCHAIN runtime clarification. ADR012 index label
aligned with its already-accepted development status, not a new decision.
Pre-existing dirty changes preserved.

## AJ. Focused regression

Fresh final Linux combined **255 PASS,0 skips,18 warnings,40.63s**, including real
fork, exit0. Windows broader **294 PASS,1 explicit Linux-only fork skip,16 warnings,
8.57s**, exit0. Both after isolated cluster cleanup; no hidden failed tests.

## AK. Full backend regression

Windows1349 PASS,7 skips (6 preexisting opt-in semantic +1 actual Linux fork),
16 warnings,13.97s, exit0. Final Linux after cleanup **1350 PASS,6 preexisting opt-in
semantic skips,18 warnings,46.55s**, exit0, from /var/tmp venv. No new Linux skips.

## AL. B2-01 status

CLOSED, prior scoped development durable dispatch closure preserved.

## AM. B2-02 status

CLOSED, prior scoped development lease/fencing closure preserved.

## AN. A09 status

CLOSED, prior scoped development materialization CAS closure preserved.

## AO. B2-04 status

CLOSED, prior scoped development retry/admission closure preserved.

## AP. B2-05 status

**OPEN** until actual authorized hosted development prefork qualification.

## AQ. Async Reliability status

**NOT COMPLETE** until B2-05 hosted closure and remaining original6B-2F matrix PASS.

## AR. Recommended next action

Request explicit authorization for hosted development prefork P0/P1/P2, repeated
hang/fencing/client lifecycle qualification on sqlcckgdfxyrepqawahn and intended
development broker, with exact runtime and manifest cleanup. No migration. Then
resume remaining6B-2F scenarios, not another phase. Do not start hosted automatically.

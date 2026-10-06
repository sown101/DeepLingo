# ADR-013 — Linux Prefork Worker Execution Topology

## Status

ACCEPTED — final development qualification2026-10-02: **6B-2F PASS;
6B-2 Async Reliability COMPLETE — DEVELOPMENT QUALIFIED** only on
sqlcckgdfxyrepqawahn. All35 retained/new hosted F/S/C scenarios and I1–I10 PASS,
independent cleanup0/fingerprints unchanged; fresh365 focused/1423 full passed,
6 unchanged opt-in skips. B2-01/B2-02/A09/B2-04/B2-05 CLOSED.
No production/staging/scale certification; topology decision unchanged.
Windows-native threads remain NOT RELIABILITY QUALIFIED.
[Final A–AM certification](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/phase2-f24-final-report-v6b2f.md).
The earlier status/qualification entries below are historical checkpoints.

ACCEPTED, 2026-10-02 — explicit owner authorization section8 granted acceptance
only after all B2-05 hosted gates PASS. That condition is now met on development
sqlcckgdfxyrepqawahn: retained P0/P1/P2/fencing, new transcript4/preparation3 actual
SIGKILL exhaustion/replacement, two completed no-resurrection cycles, healthy work,
independent cleanup and final149 focused/full1377 passed,6 opt-in skips.
B2-05 CLOSED — development evidence; Phase1 PASS; Async Reliability NOT COMPLETE;
Phase2 NOT STARTED. No staging/production claim.
Windows-native thread worker = NOT RELIABILITY QUALIFIED.
[Exact A–AA proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/remaining-b205-report.md).
Proposed/interrupted entries below are historical, not current ADR status.

Subsequent owner-authorized hosted Linux-prefork qualification recorded early
P0/P1/P2 and both-stage fencing PASS, but WSL execution exited1 and private /tmp
journal disappeared before repeated-hang terminal budgets/no-resurrection/final
healthy proof. Exact fixture cleanup and fresh Linux/Windows regression PASS.
**Still PROPOSED; B2-05 OPEN; conditional remaining6B-2F NOT STARTED.**
[Current hosted A–AL interruption report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/prefork-hosted-report-v6b2f.md).

PROPOSED, 2026-10-01. Owner finalized Linux/prefork direction in6B-2F-C2;
isolated local P0/P1/P2, hard-kill/replacement, Content RPC recovery and repeated
hang4/3 qualification PASS. Conservative acceptance requires hosted
development proof after separate explicit authorization. Not staging/production
certification; B2-05 OPEN, Async Reliability NOT COMPLETE.
[Exact A–AR report and fresh regressions](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/linux-prefork-corrective-report-v6b2fc2.md).

## Context

6B-2F actual Windows thread pool2/prefetch1 P1 retained remaining capacity, but
P2 all-slot source hangs prevented automatic recovery. Configured proof hard10
did not release threads; Beat published twice while reconciler remained reserved.
PostgreSQL fencing preserves authority but cannot itself create execution capacity.
[Exact confirmed blocker](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/async-certification-live-report-v6b2f.md).

## Decision

Owner-directed supported Content runtime is Linux + Celery prefork, concurrency2,
prefetch multiplier1, one celery queue; Beat separate process. Child hard-limit
termination and automatic replacement by Celery/billiard parent supply bounded
execution isolation. Keep soft1500/hard1800/lease2100 ordering, early ACK and
existing PostgreSQL claim/retry/lease recovery/CAS as business authority.

Network/native resources must be child-owned: lazy PID cache resets inherited
ownership/mutex after fork and on PID transition; stable Supabase import proxies
resolve child clients; tasks construct repositories/providers/source services.
No connected client at module import. Graceful child shutdown closes initialized
resources; hard kill uses OS teardown. Optional native tokenizer is lazy PID-owned.

Windows-native threads/solo are NOT RELIABILITY QUALIFIED and are not supported
production Content topology. Windows API/unit development remains permitted.
No queue split, new scheduler, custom process orchestration, database migration,
provider semaphore or changes to ADR010/011/012 and A09 semantics.

## Consequences

Early acknowledged killed work recovers by PostgreSQL lease expiry/backoff and
Beat/reconciler, not an assumed broker redelivery. Every claim still counts toward
transcript4/preparation3 budget; repeated hard hangs must terminal, not infinite
child restart loops. Parent must survive and replacement run healthy/recovery work.
External parent/Beat supervision remains deployment operations, not proof from shell
restart. Isolated WSL tests are not hosted security/full product certification.

[Inventory, canonical commands and local/hosted gates](../../runbooks/content-worker.md).
Require actual local P0/P1/P2, real PG Content recovery, finite budget, cleanup and
green regression before hosted readiness; do not close B2-05 until authorized hosted
qualification. Resume remaining6B-2F afterward, not a new implementation phase.

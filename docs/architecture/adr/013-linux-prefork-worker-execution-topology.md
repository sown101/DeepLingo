# ADR-013 — Linux Prefork Worker Execution Topology

## Status

ACCEPTED 2026-10-02 after the full 6B-2F certification passed (all 35 F/S/C
scenarios and I1–I10, independent cleanup, regression) **only** on development
`sqlcckgdfxyrepqawahn`; B2-01/B2-02/A09/B2-04/B2-05 closed there. No staging,
production or scale certification. Windows-native threads are not reliability
qualified. [Final certification](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/phase2-f24-final-report-v6b2f.md).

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
Each new environment needs its own local P0/P1/P2, real PostgreSQL Content recovery,
finite-budget, cleanup and regression gates before it is considered qualified.

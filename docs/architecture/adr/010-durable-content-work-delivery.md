# ADR-010 — Durable Content Work Delivery

## Status

Accepted 2026-09-30 after the owner-authorized 6B-2B development live gates.
Database deployment and process proof are limited to Supabase development
`sqlcckgdfxyrepqawahn` and its configured development Redis broker. No deployment
to another environment or managed always-running topology is implied.
See the [A-AM report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-live-report-v6b2b.md)
and [live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-live-v6b2b.json).
This specializes [ADR-008](008-celery-postgresql-source-of-truth.md).

## Context

Content V3 previously committed Library/Video admission before publishing a
transcript task, and transcript readiness before publishing preparation.
An application crash or broker failure in either interval could lose delivery
of accepted work. Video readiness defaults do not prove an accepted command.
Redis publication cannot be committed atomically with PostgreSQL state.

## Decision

Content owns a PostgreSQL `v3.video_work_intents` identity per Video, stage and
logical generation. Library admission/reset and required work intent commit
in one short service-only invoker transaction. Transcript readiness and its
preparation intent also commit together. External source, AI and broker calls
remain outside these transactions. PostgreSQL holds product truth and durable
work; Celery/Redis transport intent UUIDs to workers.

After commit, the application attempts immediate publication. A separate
Celery Beat process schedules a bounded reconciler every 60 seconds. It scans
at most 50 due pending/dispatched intents and republishes them. Dispatch
receipt metadata is operational evidence; publication is at least once.
Duplicate broker messages are expected. Workers resolve intent identity and
use the current transactional claim before invoking the existing content
pipeline. Explicit accepted retry distinguishes a new generation; automatic
retry of the same command retains the generation.

This is a Content-specific mechanism. It introduces no inter-module event bus
or generic workflow engine. Clients gain no stage, generation, execution or
pedagogical authority. Intent tables/RPCs remain service-role-only, with RLS
and explicit empty search paths on invoker functions.

## Consequences

Lost initial and handoff publication can be recovered automatically once
the broker and Beat/worker topology are available. A publication whose receipt
is lost can be repeated safely at the current claim boundary; exactly-once
processing is not asserted. The real proof used deterministic source/AI ports,
real canonical content persistence and real HTTP/PostgreSQL/Redis/Celery/Beat.
It is not a qualification of YouTube, model availability or arbitrary worker
concurrency.

B2-01 is CLOSED on the stated development evidence. Worker death after `running`,
expired leases, stale-worker fencing and stranded-processing recovery (B2-02) were
addressed by [ADR-011](011-content-worker-lease-fencing.md).
Late content-write races are not solved by durable publication identity.

Operators must deploy API and worker contract together, inspect/drain old
Video-ID messages before cutover, and run Beat alongside workers. No historical
pending/not_started rows are blanket-backfilled. The delivery guarantee starts
with work admitted under this contract after safe cutover. Readiness/provider
capacity, queue isolation, backpressure, TLS, and legacy tasks remain distinct
operational concerns.

## Region preparation stage (2026-10-19)

Extends this decision; does not supersede it. Migration `20261019120000_region_preparation_m1s2` (owner-approved 2026-10-19; applied to the development project `sqlcckgdfxyrepqawahn` only).

- A third stage, `region_preparation`, delivers learning preparation for one study region
  (M1 S2). Its intent references one row of `v3.video_region_preparations`, keyed by
  transcript, segment range, support language and preparation version.
- Video stages keep one active intent and one generation sequence per (Video, stage); the
  region stage has the same two guarantees per region, enforced by partial unique indexes.
- `v3.admit_region_preparation` admits at most one active intent per region and charges the
  learner's region budget only when the region is new. A region intent never changes Video
  readiness; region readiness lives on its region row.
- Dispatch, Beat reconciliation and the bounded publish path are unchanged; the dispatcher maps
  the stage to `deeplingo.prepare_video_region`.

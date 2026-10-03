# 6B-2B — Durable Content work intent (local implementation)

Current checkpoint, 2026-09-30: the authorized migration was applied only on
development `sqlcckgdfxyrepqawahn` after safe quiet-broker cutover. Real
PostgreSQL/Redis/Celery Worker/Beat proofs passed both publication-loss windows,
post-publication process exit before ACK, duplicate delivery, security and
cleanup. **B2-01 CLOSED on development evidence; B2-02 OPEN.** See the
[updated A-AM report](durable-content-work-intents-live-report-v6b2b.md) and
[live evidence](durable-content-work-intents-live-v6b2b.json). The
[earlier blocked preflight](durable-content-work-intents-live-preflight-v6b2b.json)
is historical. Proof-owned services were stopped after cleanup.
The paragraphs below retain the 2026-09-29 implementation checkpoint.

Status: implemented and unit-tested locally on 2026-09-29; **not deployed or
live-proven**. No hosted schema change is authorized by this record. B2-01 and
B2-02 remain OPEN. The 6B-2A failure inventory is in
[`ASYNC_RELIABILITY.md`](../../../../docs/architecture/ASYNC_RELIABILITY.md).

## Scope and authority

Only the mounted Content V3 Library import/retry flow and its two async stages
are changed. Trusted synchronous ingestion and dormant legacy tasks are not
converted. `v3.videos` still holds global product readiness. New
`v3.video_work_intents` rows hold server-owned delivery identity per Video,
stage, and generation. Learner Library membership and initial intent commit
atomically in `admit_video_content_work`; the service-role invoker RPC is
called only after CurrentUser and video/library authorization. The worker
completes transcript product status and admits preparation intent atomically
in `complete_transcript_content_work`. No provider call occurs in either RPC.

The API returns the accepted Library state even if the after-commit Redis
publish fails. A 60-second Celery Beat task scans at most 50 due pending or
dispatched intents per run and republishes their IDs. A successful `.delay`
is not product completion; dispatched rows become eligible again after five
minutes. Failed publication is retried after one minute. Duplicate messages
are normal; the worker's transactional claim permits only one active claim
at a time. There is no lease, heartbeat, fencing, or recovery of a row stuck
in `running` after worker death (B2-02, 6B-2C).

Explicit retries create the next generation for that stage. Internal Celery
retry of the same accepted command reuses the same generation. No migration
backfills historical `pending` or `not_started` defaults into work intents.
An explicit authorized import of an old pending Video can admit new work.

## Cutover runbook — completed on the authorized development project

The 2026-09-30 report above supersedes the earlier unexecuted checkpoint.
The following steps remain the runbook for future deployments; they do not
authorize another project/environment.

1. Preflight the exact development project reference, environment, active
   `v3.videos` and `v3.learner_videos` schema, constraints and grants. Check
   migration history. Do not infer deployment from this checkout.
2. Quiesce only this task's Content V3 producers/workers using an approved
   service-control plan. Old queued messages contain Video IDs, while the new
   task signatures interpret UUIDs as intent IDs. Inspect and handle any old
   pending messages and in-flight work before switching; **do not blindly
   purge a shared Redis queue or stop unrelated services**.
3. Apply only
   `supabase/migrations/20260929110100_durable_content_work_intents_v6b2b.sql`
   on the authorized development project. Verify table, partial indexes,
   `SECURITY INVOKER` RPCs, service-role-only EXECUTE, RLS, and historical
   data preservation. The migration is forward-only and not applied locally.
4. Deploy API and worker code together. Run a separate Celery Beat process:

   ```powershell
   venv/Scripts/celery.exe -A app.core.celery:celery_app worker --loglevel=info --pool=solo
   venv/Scripts/celery.exe -A app.core.celery:celery_app beat --loglevel=info
   ```

   These are operational examples, not commands run in this round. Use the
   deployment's process manager, one active Beat scheduler, and existing
   broker/credential configuration. No worker ack policy is changed.
5. Run authorized temporary fixture proof: concurrent admission for the
   same Video/stage, rejected/ambiguous initial publish with persisted intent,
   automatic reconciler publication and claim, transcript completion with
   committed prep intent despite simulated publish loss, duplicate delivery,
   and retry generation. Verify DB product and work state before cleanup.
   Clean only fixture-owned associations/intents and exclusive content;
   preserve shared Videos, transcripts, Concepts and LearningObjects.

Do not mark B2-01 CLOSED or write ADR-010 as an adopted decision until that
hosted PostgreSQL + Redis/Celery proof succeeds. B2-02 remains a separate
worker-death/fencing problem even after B2-01 closure.

## Local verification

Focused Content/worker/intent tests and the full backend suite pass locally:
1197 passed, 6 skipped, 16 warnings. This covers injected broker failures,
republication, worker claim guards and migration text guards, **not** real
PostgreSQL concurrency or hosted broker behavior. Neither a local PostgreSQL
server nor a running Docker daemon was available; no hosted project was
mutated. Re-run the suite after any later code change.

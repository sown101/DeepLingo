# 6B-2F — Combined fault certification plan

2026-10-02 current: [remaining hosted B2-05 gates PASS](remaining-b205-report.md).
B2-05 CLOSED on development sqlcckgdfxyrepqawahn; ADR-013 ACCEPTED; Phase1 PASS.
Async Reliability NOT COMPLETE. Phase2 NOT STARTED and requires separate owner
authorization. The C3/open-debt and matrix preparation checkpoints below are history.

2026-10-02 latest checkpoint: [6B-2F-C3 runtime stabilization](runtime-stabilization-report-v6b2fc3.md)
is READY TO RESUME B2-05 HOSTED QUALIFICATION after local controller-death/resume
and independent diagnostics. C3 did not run hosted gates. Retain scoped P0/P1/P2
and fencing; request authorization for remaining gates only. B2-05 OPEN,
ADR-013 PROPOSED, Async Reliability NOT COMPLETE; no Phase 2 execution.

Latest owner authorization granted hosted Linux-prefork B2-05 and conditional
Phase2. [Hosted run interrupted before repeated-hang completion](prefork-hosted-report-v6b2f.md):
early P0/P1/P2/fencing checkpoints PASS, exact cleanup/regression PASS, B2-05 OPEN,
ADR-013 PROPOSED, remaining matrix NOT STARTED. Authorization wording below is
historical preparation, not the current permission state or a completed certificate.

Current checkpoint: original threads P2 failed; owner subsequently selected Linux
prefork and [6B-2F-C2 local corrective qualification](linux-prefork-corrective-report-v6b2fc2.md)
passed. Hosted corrective gate requires new explicit authorization. B2-05 OPEN;
Async Reliability NOT COMPLETE. Below is the historical prepared matrix, not PASS.

2026-10-01. **READY FOR 6B-2F LIVE CERTIFICATION — authorization checkpoint.**
Not a certification PASS or closure of 6B-2. No hosted fixture/fault/service was
created in preparation. No migration, production change or new dependency.

## Matrix fixed before execution

[Executable offline catalog](../../../scripts/certification_plan_v6b2f.py) defines
all nine required fields for **F01–F24 / S01–S05**: ID, subsystem, fault, pre-recovery
state, recovery authority, terminal state, duplicate tolerance, integrity invariant,
evidence source. Every entry starts NOT RUN. It emits JSON without importing app
settings, reading secrets, starting processes or connecting to hosted services:

```text
venv/Scripts/python.exe -m scripts.certification_plan_v6b2f plan
```

The offline check-index mode checks coverage only, NEVER grants a live verdict.
Tests reject missing/duplicate scenarios and historical evidence round promotion.

| Group | Scenarios | Planned experiment |
|---|---|---|
| Admission/delivery | F01/F02/F07/F08, S01/S02/S05 | Lose publish, scoped actual connect failure, duplicate receipts, post-publish producer exit; whole service restart with same durable pending UUID |
| Lease/business writes | F03–F06, S04 | Actual owned actor death or pause/resume, successor through natural expiry/Beat, reject stale success AND failure for both stages; hash business tables |
| Retry/queue | F09–F16, S03 | Actual DB due times and unchanged 60s Beat, restart while future-due, lost due publication, finite exhaustion, permanent/unknown, healthy plus poison, death on epoch2 |
| Capacity | F17/F18 | Quiesced 49 exclusive intents, two independent barrier HTTP actors, 202/503 and zero loser business effects; current-owner terminal transition frees slot |
| Materialization | F19–F22 | Independent X/Y CAS, lost receipt, real before/after CAS process exits, fresh-process authenticated retry; canonical pair hashes only |
| Authority | F23/F24 | New eligible owner generation, old failed history unchanged; actual hosted anon/authenticated RPC/table calls fail closed |

F03/F04 are the same atomic claim/processing boundary but require distinct checks:
ownership persisted and product projection persisted. Do not invent a gap between
those SQL effects. For F05/F06 record valid partial writes BEFORE expiry separately
from rejected stale writes AFTER expiry. Duplicate computation is tolerated, not
duplicate canonical identities/downstream intents. I1–I10 must be audited per group.

## Existing harness reuse / compatibility review

Use proven mechanisms, not unmodified historic executors:

- [2B controller](../../../scripts/smoke_content_work_intents_v6b2b.py): reuse
  initial/handoff loss and dispatch-ACK process-exit hooks; retain real Redis receipts.
  It serializes execution for a historical pool and is NOT the current topology
  certificate. Port only these hooks into current thread-local 2E composition.
- [2C actors](../../../scripts/content_lease_fault_harness_v6b2c.py): reuse actual
  after-claim exit86, before-write pause/release and current business snapshot checks.
  Its stale-surface probes still call revoked `fail_claimed_content_work`; current
  certification MUST use `record_content_work_failure` for stale failure. Its
  retry_once RuntimeError is unknown-terminal under ADR-012, not a transient retry.
  Do not relabel the old round or run that outdated path as a 2F proof.
- [2E controller](../../../scripts/smoke_content_retry_v6b2e.py): reuse isolated
  per-thread clients, typed transient fixtures, exact cap50 barrier, claim4/3,
  current-token failure, explicit retry/history and worker-death checkpoints.
  Add guarded new-round hooks/checkpoints for S01–S05/F01/F02/F08; do not rewrite
  admission/lease/retry production policy. Preserve natural backoff timings.
- [2D HTTP/CAS actors](../../../scripts/smoke_activity_materialization_cas_v6b2d.py)
  and [fixture companion](../../../scripts/run_activity_materialization_live_v6b2d.py):
  reuse validated X/Y, before71/after72 process exits and winner/reuse readback.
  Fresh round-specific manifest/config guard required, not old approval inheritance.

These are reviewed reuse candidates, not an already automated 29-case live runner.
Only the offline catalog/coverage gate and read-only broker probe are new runnable
tools in this preparation. Round-specific actor/controller adaptation and local
guard verification precede hosted provisioning after approval. Do not start an old
proof script because a plan or CLI flag happens to say authorized.

## Exact authorization requested (not yet granted)

ONLY project sqlcckgdfxyrepqawahn, configured existing development Redis fingerprint
a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe.
No migration/RPC/grant/RLS changes or Redis replacement. Temporary two authenticated
learners; at most 51 cap Videos/intents, deleted before pipeline group; separate
exclusive pipeline Videos/nonces for each interfering fault; learner-owned CAS
sessions/activities against trusted shared content READ ONLY. Tag all owned content
fixture_round=6B-2F plus unpredictable manifest nonce; preallocate IDs before writes.

Approval must cover real scoped publication/connect/ACK failure, duplicate sends,
stopping/killing/restarting only owned API/Worker/Beat actors, real paused-A resume,
existing development proof lease15 in owned child env ONLY, all29 scenarios and
manifest-only cleanup. Default2100 lease, .env, 60s Beat, 4/3 budget, cap50 unchanged.
Short proof lease is never hard-limit qualification. A normal pool is two slots;
paused-A takeover may use a separately owned one-slot A and one-slot B (aggregate2).
Reconciler needs runnable capacity; record actual effective settings per experiment.

F02: change ONLY the fixture producer connection in its owned process to a local
refused-connect socket or blackhole, exercising real Kombu failure; never reconfigure
shared Redis/credentials or kill broker. Record injected endpoint as local fault,
not an alternate qualified provider/broker. Restore original connection for Beat.
No production timeout test override when measuring the default2s bounds. Bound
controller waits, but do not claim those kill deadlines as production HTTP limits.

F11: scoped due-intent publisher failure after DB next_retry_at; later normal Beat
must supply delivery. F10/S03 restart BOTH actors before due; S05 stop all owned
actors after independent pending snapshot with no initial publication. For F12
observe at least two actual additional Beat executions after terminal, not sleeps.
F17 consumer/Beat quiescence is owned-process only; reject unsafe shared backlog.

## Live preflight and stop conditions

Recheck exact project/environment/config, DB histories/schema/functions/hashes,
ACL/RLS/trigger/CAS, canonical counts/full-row fingerprints. Redis DNS/auth/PING,
priority lists/unacked and actual worker inspect active/reserved/scheduled/queues
must be collected. Inspect uses control publication and is deferred until approval.
Unknown remote workers/old Video-ID messages -> STOP, coordinate owner-controlled
cutover; never purge or terminate an unrelated PID. A read-only PING alone is not
proof of worker quiescence, topology or absence of active tasks.

Each scenario starts with independent DB snapshot/checkpoint, fault boundary and
expected recovery explicitly mapped. Failures/unknown writes reconcile exact UUIDs,
not new fixture recreation. No manual timestamps/requeue/status edits may establish
automatic recovery. A schema/model deficiency -> STOP/BLOCKED and corrective proposal,
no hotfix. Network failure -> retain bounded redacted diagnosis, don't force PASS.

## Evidence and cleanup

Private durable journal OUTSIDE source stores credentials/owned IDs and Popen handles.
Public evidence stores scenario ID, intent/stage/gen/epoch/token FINGERPRINT, due and
lease times, recovery counts, PIDs/exit codes/task receipts, HTTP status, business
counts/hash, safe failure class/code, canonical materialization hashes. Never raw
claim token/JWT/key/error body or hidden answer. Full I1–I10 audit before cleanup.

Delete only manifest-owned learner rows/sessions before exclusive content; reference
check Concept/LO ownership before deletion. Revoke Auth sessions then delete users.
Shared Video/Transcript/Concept/LO remain unchanged. Capture audit first. Inspect
own active/reserved/scheduled work while actors still observable; stop owned handles.
Drain/remove only exactly matched own orphaned receipts after owned DB deletion;
no purge/unrelated queue mutation. Independently verify DB/Auth residue0, own
queued/unacked0, no due retry, unchanged shared hashes; run fresh focused/full tests.
On interrupted failure, resume same journal or clean exact manifest, never broad scans
by prefix as deletion authority. Preserve all deployed migrations.

## Acceptance and debt classification

Required 29 scenarios + I1–I10 + cleanup + green regression must all pass to close
B2-05 and mark 6B-2 COMPLETE — DEVELOPMENT QUALIFIED. Prior B2-01/B2-02/A09/B2-04
closures remain historical development evidence until preserved by new certification.
Not production/staging capacity certification. No new phase automatically authorized.

Single-pool indefinite occupancy that prevents ANY reconciler progress is a
conditional **ASYNC RELEASE BLOCKER**, not a scale issue. Windows threads lack hard
limits: do not claim the configured1800 value enforces termination. A supported pool
needs explicit actual process behavior proof; if unavailable, report scope limitation
and do not pass an untested invariant. Multi-replica capacity only is 6B-5 debt.
Whole HTTP/DNS/DB deadline tuning and network operations are 6B-4 if work remains
recoverable; state loss/unsafe retry is an async blocker regardless of latency.

Observability recommendation only: oldest pending/due age, running lease age,
recovery count, exhaustion/failure categories, backlog cap, dispatcher errors and
Beat liveness. No monitoring implementation, queue split or provider semaphore.

Next after successful certification: close 6B-2 and project-level roadmap review,
NOT 6B-2G or automatic 6B-3/4/5 implementation.

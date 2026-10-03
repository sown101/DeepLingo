# 6B-2F-C3 — Linux qualification runtime and durable journal

2026-10-02. Certification infrastructure only. This report does not authorize or record new hosted qualification. Public artifacts are redacted; private journals/logs are Git-ignored under `.qualification_runs`.

## A. Verdict

READY TO RESUME B2-05 HOSTED QUALIFICATION. Local crash/diagnostic gates PASS; not a hosted B2-05 PASS.

## B. Prior interruption summary

Hosted run `7cb67ef380fc5e80` ended with WSL exit 1 before repeated-hang completion. Original private controller/Worker/Beat logs were lost. Preserved Linux journal boot `c808cda07f984b0fa76a2a9dfb78f137` ends on 2026-10-01 at 20:35:46 +07 with filesystem unmount, shutdown/poweroff targets, `Shutting down` and `Journal stopped`. This establishes distro shutdown, not the initiating caller or a Python exception.

## C. Prior evidence validity

[Independent saved-evidence validation](prior-evidence-validity-v6b2fc3.json) retains P0, P1, P2, transcript fencing and preparation fencing. Saved events, before-cleanup persistence and distinct claim-token fingerprints support those scoped results. Missing full private logs limit the evidence; incomplete gates are not promoted. Old fixtures were cleaned and cannot be resumed. No production runtime change in C3 invalidates these checkpoints.

## D. Exit provenance

Each owned Linux service records PID, PPID, boot ID, start ticks/time, actual waitpid return code, signal when negative, exit time, component and planned-exit marker. Independent monitors survive controller death. Windows outer launcher persists WSL return code; a whole-VM loss cannot truthfully supply Linux waitpid/signal and must remain unknown. Local resume-controller exit 0 has `expected=false`: no explicit planned-exit marker, not an execution failure.

## E. Root-cause classification

INDETERMINATE HISTORICAL INTERRUPTION. Windows System records WSL Store package installation starting at 20:35:38.2496299 +07 and successful at 20:35:39.7142142; Linux shutdown and Hyper-V teardown follow at 20:35:46–47. Update-related shutdown is a plausible inference, not proven causation. No direct requester record or controller traceback identifies the root cause.

## F. WSL/runtime findings

Historical kernel 6.18.33.2; current kernel 6.18.40.1-microsoft-standard-WSL2. Persistent environment `/var/tmp/deeplingo-prefork-v6b2fc2-env` survived; old `/tmp` hosted logs did not. No `.wslconfig` exists. No WSL settings, Windows update policy or unrelated service was modified/stopped. Launcher invokes WSL directly; no extra shell actor is invented in provenance.

## G. OOM/resource findings

Historical kernel journal has no OOM-kill evidence. Local final snapshot: MemAvailable 5,850,936 KiB; cgroup memory.events low/high/max/oom/oom_kill/oom_group_kill all 0; owned zombies 0. Absence of an OOM record is not proof of unlimited resources.

## H. Process-tree findings

Final local run `066016d8-2375-49fe-9cea-9a3ac208fe3f`: Windows WSL launcher 16540, Linux qualification controller 14804, faulted controller 14827, resumed controller 14878, Worker parent 14829 with children 14843/14844, Beat 14831, FastAPI 14833, Redis 14822, fault actor 14897. Independent monitors own waitpid. PID reuse is guarded by boot/start ticks, not numeric PID alone.

## I. Durable journal

Append-only JSONL on Windows-backed storage, per-record flush/fsync, cross-process lock, explicit allowed fields, secret-key/value rejection and 10 MiB bound. A torn last record is preserved/labeled, never trusted as a complete checkpoint. Final independent audit found 88 durable events. Journal and manifest were reopened from a fresh process after SIGKILL.

## J. Run manifest

Exclusive UUID directory with fsynced `manifest.json` identity/scope plus append-only owned-resource ledger. Fixture UUIDs and file/process ownership are registered before corresponding orchestration where possible. Private state is ignored by Git. Resource registration after a service start still requires authoritative observation; missing/foreign ownership fails closed.

## K. Scenario checkpoints

CREATED → PRECONDITION_VERIFIED → FAULT_ARMED → FAULT_OBSERVED → RECOVERY_STARTED → RECOVERY_VERIFIED → TERMINAL_VERIFIED → CLEANED → PASS. These are evidence checkpoints, not database authority. PASS is emitted only after normal successful completion and cleanup.

## L. Resume semantics

Fresh process reads actual PostgreSQL row/generation/epoch, Redis queued/unacked state, API health and exact live actor identities. Classifies ALREADY_COMPLETE only with separately verified terminal business evidence; otherwise SAFELY_RESUMABLE, CLEANUP_AND_RESTART_SCENARIO or EVIDENCE_INVALIDATED. It never repairs counters, leases, generations or terminal rows. Hosted `--inspect-resume RUN_DIR` is observe-only and checks development scope. It does not execute remaining gates. Selective remaining-gate orchestration still needs an authorized run; do not invoke the old whole hosted matrix automatically.

## M. Controller-crash proof

[Local evidence](runtime-local-v6b2fc3.json): real controller 14827 SIGKILL, waitpid -9/signal 9, independent services stayed alive. Fresh controller 14878 restored the durable run, re-observed actual infrastructure and classified SAFELY_RESUMABLE. PostgreSQL fixture remained pending, generation 1, epoch 0; no memory-only reconstruction or business-state reset.

## N. Worker-exit diagnostics

Actual owned Worker process group SIGKILL; parent 14829 exit -9/signal 9 recorded separately. This local diagnostic is not a new hosted hard-timeout/retry-budget certificate.

## O. Beat-exit diagnostics

Actual Beat 14831 received SIGTERM injection and exited 0 through its handler. Recorded signal is null because waitpid returned 0; the injected signal 15 is separately checkpointed. Fault subprocess 14897 exit 17 recorded unexpected, demonstrating non-signal failure provenance.

## P. Log persistence

Separate timestamped stdout/stderr for controller, FastAPI, Worker, Beat, Redis, fault and WSL launcher, flushed/fsynced, capped at 1 MiB per stream. Final files persisted after cleanup, zero bytes dropped. Empty streams are valid. Local proof uses dummy credentials only. Chunk-based log redaction is defense-in-depth, not a guarantee against arbitrary split secrets; commands must remain credential-free and production logging prohibitions apply. A whole-VM shutdown loses no already-fsynced Windows-backed bytes but cannot promise unflushed bytes.

## Q. Health sentinel

Observe-only snapshots of DB state, Redis/queue, prefork capacity, actor identities, API health, memory/cgroup counters and owned zombies. Local prefork capacity exactly 2, queue/unacked 0, API healthy before crash. Sentinel never restarts actors, publishes work, changes leases/counters or fabricates completion. Snapshot cadence follows bounded harness observation, not a new production observability subsystem.

## R. Cleanup determinism

Only manifest-owned actors receive stop markers; identity mismatch refuses broad kill. Final proof: owned live actors 0; exact local fixture rows 0; no queue purge. Independently stopped this task's PostgreSQL helper PID 439 after verifying exact cluster `/tmp/deeplingo-2ec-pg.8RurWy/cluster`; pg_ctl reported stopped, `/proc/439` and postmaster.pid absent. Runtime binaries/private diagnostics retained, not recursively removed. Hosted connections/mutations 0; shared hosted content untouched.

Earlier local attempts are not hidden: first failed a harness resource argument collision; second failed an incorrect expectation that Beat SIGTERM must produce -15. Its erroneous finally-PASS marker is explicitly INVALID and excluded. Both defects were corrected; only final successful run is cited. No hosted policy/schema hot-fix was made.

## S. Production code changes

NONE in C3. Existing dirty app/requirements/client changes predate this task and were preserved. No migration, dependency installation, schema/RLS/grant or retry/lease/CAS policy change.

## T. Harness changes

Independent durable monitors, private UUID manifest/journal, bounded logs, ownership-aware cleanup, local crash/resume proof, readonly hosted inspection and prior evidence validator. Hosted harness now uses durable service handles/paths, registers fixture ownership and checkpoints; hosted audit understands new log paths. No hosted execution in C3.

## U. Files created

Backend `.gitignore`; `scripts/qualification_runtime_v6b2fc3.py`, `scripts/qualify_runtime_v6b2fc3.py`, `scripts/launch_runtime_wsl_v6b2fc3.py`, `scripts/validate_prior_prefork_v6b2fc3.py`; `test/test_v6b2fc3_qualification_runtime.py`; this report, runtime runbook and redacted C3 evidence JSON files.

## V. Files modified

`scripts/qualify_hosted_prefork_v6b2f.py`, `scripts/audit_hosted_prefork_v6b2f.py`, backend certification runbook. No canonical ADR status promoted.

## W. Focused tests

Fresh Linux harness/lifecycle/fork-safety/hosted-harness/certification-plan suite: 56 passed, 0 skipped, 3 warnings, 6.64s. New Windows unit suite: 16 passed, 0.43s after escalated rerun; initial sandbox attempt hit temporary-directory PermissionError (3 passed/13 errors), not a product failure. See regression JSON for final full run.

## X. Full regression if applicable

Fresh full Linux offline regression after cleanup: 1371 passed, 6 skipped, 18 warnings, 23.44s, exit 0; skips are opt-in live semantic provider tests. Exact result is in [regression evidence](runtime-regression-v6b2fc3.json). Historical baselines are not represented as newly run.

## Y. B2-01

CLOSED, preserved.

## Z. B2-02

CLOSED, preserved.

## AA. A09

CLOSED, preserved.

## AB. B2-04

CLOSED, preserved.

## AC. B2-05

OPEN. Local infrastructure proof cannot close hosted execution isolation debt.

## AD. ADR-013

PROPOSED.

## AE. Async Reliability

NOT COMPLETE. Phase 2 NOT STARTED.

## AF. Remaining hosted gates

Transcript repeated hangs to durable budget 4; preparation repeated hangs to budget 3; additional Beat/reconciler cycles proving no resurrection; healthy work after hard-limit child replacements; manifest-owned cleanup/persistence audit and regression. Retained P0/P1/P2/fencing must not be rerun unless invalidated by actual evidence or production runtime changes.

## AG. Recommended next action

Request owner authorization to resume ONLY remaining hosted B2-05 gates on development `sqlcckgdfxyrepqawahn` using durable journals and fresh owned fixtures. Do not start hosted qualification or Phase 2 automatically. Runtime-local readiness does not grant broader operational authority.

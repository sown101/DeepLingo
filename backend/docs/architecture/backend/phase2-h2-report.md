# 6B-2F-H2 — Bounded Diagnostics & Journal Hardening

2026-10-02, Asia/Saigon. Offline-only correction and qualification. No hosted
qualification, hosted mutation, schema change or production reliability change.
Prior artifacts/journals remain unchanged. Current offline scope ends at preparing
the targeted resume; development project `sqlcckgdfxyrepqawahn` is NOT contacted.

## A. Verdict

**READY TO RESUME TARGETED 6B-2F PHASE 2 HOSTED CERTIFICATION.** All H2 offline
criteria PASS. This is not final async certification; separate authorization is
required before live execution.

## B. Journal-cap failure root cause

The old Phase2 `diagnose()` selected complete uppercase journal events, including
WAIT_OBSERVATION. Each observation embedded a last_observed_state containing the
previous observations and their diagnostic bodies. Limiting the list to12 events
did not limit the recursively embedded bytes. Different waits reset observation
cadence, accelerating growth. The old cap checked existing size only, allowing
one large append to overshoot. Failure logging/cleanup waits then used the same
exhausted journal, interrupting automatic cleanup. No business defect established.

## C. Growth/amplification measurements

[Exact on-disk measurements and pre-H2 anchors](phase2-h2-growth-baseline.json):
388 records,17,269,737 bytes, mean44,509.63 bytes; largest event8,205,675 bytes;
largest diagnostic8,205,193 bytes. WAIT_OBSERVATION record388 crossed10MiB at
13:53:21.545900 UTC+7. Before append9,064,062 bytes; after17,269,737,
overshoot6,783,977 bytes. Late events325,410→602,038→1,108,317→2,219,572→
4,265,561→8,205,675 bytes: roughly1.84–2.00x per affected observation.
The last three double over approximately9 seconds. Recursive duplication, not
just excessive flat logging. Earlier ~8.8MB diagnostic estimates used expanded
JSON serialization; these measurements are actual compact stored record bytes.

## D. Previous journal schema

Top-level allowlist existed, but unrestricted nested observations held full DB
snapshots, gates, prior journal events and diagnostics. No per-record limit or
pre-append byte accounting. A single malformed final line was preserved, but
continued append lacked an explicit recovery linkage.

## E. Corrected journal schema

Keep stable run/scenario/step/time/component/PID/identity/event/intent/gen/epoch/status
fields for C3 compatibility; add unique event_id. Observation inline limit1KiB;
larger snapshots become artifact receipts. Each encoded record including newline
must fit4KiB. No diagnostic file body appears in later journal events. Small fault
and lifecycle facts remain inline; complete persistence evidence stays in separate
round artifacts rather than being duplicated into lifecycle records.

## F. Diagnostic artifact design

Run-owned `diagnostics/<UUID>.json`: metadata includes artifact ID, relative path,
creation time, scenario, reason. DIAGNOSTIC_CAPTURE_STARTED precedes file creation;
DIAGNOSTIC_CAPTURED records SHA256, exact byte size and truncation flag.
Receipts reference contents, never embed them. Maximum32KiB/file,8MiB aggregate,
4096 files including incomplete files. Budget admission conservatively reserves
one maximum-size file. No logging platform or new dependency.

## G. Recursion prevention

Recent context is a12-event projection of IDs/types/timestamps/scenario/component/
intent/gen/epoch/status only, without observations or artifact bodies. Serializer
also projects embedded journal-shaped objects, detects object cycles, and limits
depth/nodes/collections/strings. No prior diagnostic artifact is reopened as
diagnostic input. Root recursion and cycle regression PASS.

## H. Size-accounting policy

Locked filesystem size checked on every append. Normal below6MiB; crossing emits
one JOURNAL_SIZE_WARNING. After6MiB suppress optional WAIT_OBSERVATION,
health_snapshot and evidence_checkpoint verbosity, retaining critical lifecycle,
fault/checkpoint, timeout and artifact integrity events. Periodic collection stops
at the warning threshold. Do not silently discard all history.

## I. Hard-cap behavior

**10MiB unchanged.** Check existing+prefix/recovery/warning/new-record bytes before
write. Nonessential events return explicit suppression status. At absolute
saturation, keep journal untouched and write one minimal journal-capacity.json
sidecar; return NOT_RECORDED_CAPACITY. Checkpoints raise JournalCapacityError,
so missing durable checkpoints cannot qualify PASS. Diagnostic appends cannot
overshoot; true exhaustion fails certification closed while cleanup can proceed
without appendable diagnostics. A finite journal cannot retain infinitely many
critical events; the reserved capacity and explicit stop are deliberate bounds.

## J. Truncation policy

Explicit original_count/captured_count and truncated metadata, not silent slicing.
Limits: depth6,nodes400,list16,dict24,string512 chars,context12. Owned stderr reads
last4096 bytes/12 lines from at most3 recorded local process logs, reporting
original/captured bytes/process counts. DB observations select manifest-owned
Video IDs; serializer limits captured rows with counts. Queue observations are
counts, not Redis dumps. Overflowed artifact bodies have explicit encoded-byte
omission metadata. Aggregate exhaustion emits DIAGNOSTIC_BUDGET_EXHAUSTED and an
OMITTED_BUDGET receipt; it never fabricates diagnostic completeness.

## K. Atomic append/recovery

Existing cross-process lock; one encoded record/newline per append, flush/fsync.
Real two-process200+200 append test:400 distinct IDs, ordered per writer, no torn
JSON. A truncated final line remains byte-for-byte; a subsequent recovery marker
links its SHA256 before the next complete record. Resume ignores only incomplete
final/recovered records; arbitrary interior corruption invalidates evidence.
No established history rewritten. Artifacts fsync a `.partial`, atomically rename,
and fsync directory on Linux.

## L. Rotation decision

NONE. One bounded journal plus bounded external artifacts solves the issue.
No segments, pruning or cap increase.

## M. Diagnostic-failure fallback

Collector/serialization/artifact-write failures produce one compact
DIAGNOSTIC_CAPTURE_FAILED with error class and attempted path; no raw error body.
Then stop with DiagnosticCaptureError. No recursive capture of that failure.
Three fallback variants PASS; cleanup checkpoint remains writable.

## N. Cleanup diagnostic correction

Service stopping no longer uses the diagnostic wait. Stop each owned service
independently with bounded process observation and collect concise failures before
refusing cleanup if writers remain alive. ServiceHandle can detect a departed
identity even without a persisted exit receipt (not treated as success evidence).
Final cleanup evidence and broker close are in finally paths around checkpoint
logging. Large cleanup snapshots externalize centrally; small residue/deleted/
not-found/owned-message facts remain compact. Future H2 output/cleanup/audit paths
are separate from the stopped run's immutable evidence.

## O. Audit of all diagnostic call sites

Phase2 wait startup/predicate/periodic/timeout paths now use external receipts;
main `diagnose()` uses scoped rows and projected context. Actor hold-ACK wait
uses the same helper. Controller-launch context was already a5-checkpoint
projection; it now externalizes. WSL timeout has compact PID/checkpoint facts.
Phase2 marks/admission/F03/F16/matrix/exception/cleanup snapshots externalize via
Run.event. C3 monitor lifecycle/resources/reconcile stay compact. Legacy qualified
Phase1 health/terminal/cleanup observations use the same centralized per-event
guard; no equivalent recursive capture found. Local C3 observations remain
bounded or externalized. Public round persistence reports may contain full
redacted fixture evidence; they are supporting files, not recursive journal data.
Readonly audit/index helpers do not append diagnostic history.

## P. Offline stress proof

[Fresh qualification record](phase2-h2-offline-qualification.json):4000 iterations
of checkpoints/faults/observations/cleanup plus diagnostic captures;15,765 persisted
events,7,063,459 journal bytes below10,485,760; largest record766 bytes.
171 artifacts,total1,774,980 bytes,largest10,380 below32,768.
52.34s, valid reopened manifest, final CLEANED checkpoint. Substantially beyond
the previous388-event failure and remaining matrix volume; no cap crash/growth recursion.

## Q. Worst-case proof

Large synthetic process logs/multiple owned-intent observations/repeated cleanup
captures; deliberately reduced64KiB aggregate budget:30 captures,41,428 bytes,
26 explicit omissions; critical cleanup event still persists. Separate warning/
hard-limit tests demonstrate no overshoot and checkpoint fail-closed. Normal8MiB
artifact policy is not changed by the test injection.

## R. Controller-crash-during-diagnostic proof

Actual isolated Linux child SIGKILL after artifact fsync/before rename; returncode-9.
Prior journal prefix preserved, complete prior records valid, owned `.partial`
detected as INCOMPLETE_IGNORED. Reopen/resume returns CLEANUP_AND_RESTART_SCENARIO;
owned-child reap/cleanup completes and CLEANED persists. A complete artifact lacking
its receipt is separately detected UNREFERENCED_COMPLETE, not promoted to proof.
This is real local process death, not hosted PostgreSQL/Redis certification.

## S. Resume compatibility

C3 checkpoints/manifest plus authoritative observations still decide resume;
inline diagnostics are not required. External artifact inventory validates checksum
references and distinguishes partial/unreferenced files. Historical raw journal
reading stays compatible. Approved harness-only runtime changes are explicitly
separated from business/topology hashes; no silent tolerance of production drift.
Future targeted selector has6 fixtures, excludes F11/broker, and writes
`phase2-h2-resume-live-v6b2f.json`. No future fixture created now.

## T. F11 evidence validity

**NEW HOSTED PASS retained; NOT rerun.** Verify immutable journal SHA256
`2092d15e7434d5e0acbe11bacfd099812045ab7406b31a623faa98d71bd7c8d3`, no torn records,
ARM→actual Worker failed send→RELEASE→successful automatic publication ordered;
RECOVERY_VERIFIED at13:53:04.251413 UTC+7 before overflow13:53:21.
Intent `6fb0417c-797d-476f-80c2-6580852fc633`, generation1, completed epoch2,
preparation completed, one occurrence/ready in pre-deletion audit. Public live/
cleanup artifacts SHA-bound. Supporting data complete before overflow.

## U. Evidence retained

[Definitive45-item plan](phase2-h2-resume-plan.json): RETAINED PASS F01/F02/F07/F08/
F09/F10/F12/F17/F18/F19/F20/F21/F22/F23; S01/S02/S03/S05; C1/C2/C5/C6;
I1/I6/I7/I8 support. F11 NEW HOSTED PASS from the latest hosted run.
Production/worker topology source hashes unchanged; no new hosted proof claimed.

## V. Evidence invalidated

No complete previously valid gate invalidated. The old Beat-specific F11 marker
was already invalidated and superseded by actual publisher proof. F13/F14/F15/F24
are PARTIAL, not PASS. F03/F04/F05/F06/F16/S04/C3 NOT RUN; C4 PARTIAL.
Remaining I2/I3/I4/I5/I9/I10 PARTIAL. No offline upgrade to final invariant PASS.

## W. Exact remaining hosted F-gates

**F03,F04,F05,F06,F13,F14,F15,F16,F24.** Partial fixture data were cleaned, so new
manifest-owned fixtures are needed; never restore old UUIDs as live fixtures.
No F11 repetition. Required preparation-transient fixture supports F15/fencing,
not a rerun of retained F09/F10.

## X. Exact remaining S-gates

**S04** only.

## Y. Exact remaining C-gates

**C3,C4** only. C5 qualified hang/healthy component retained; fresh F15 interaction
still required. No broad combined-gate rerun.

## Z. I1–I10 readiness

Final cross-run audit all ten after remaining live gates: I1 F01/F02/S05;
I2 F03/F04/F16/S04; I3 F05/F06; I4 F12/F16; I5 F12/F13/F14/F15;
I6 F23; I7 F07/F08; I8 F19–F22; I9 F24; I10 S01–S05.
Audit should precede live deletion, followed by independent cleanup and regression.
The prepared matrix merges retained F11 and old PASS with only fresh missing gates.

## AA. Production code changes

**NONE.** Full `app/**/*.py`, canonical worker launcher and fixture source adapter
hashes match pre-H2 anchor. No retry/lease/fencing/dispatch/CAS/provider policy change.
Dirty user work preserved; no claim that the whole worktree is clean.

## AB. Hosted changes

**NONE.** No Supabase project query/mutation, Redis inspection/purge, hosted fault,
new learner/content fixture, migration or service launch. Supabase skill kept
offline scope/security boundaries explicit. Its public changelog fetch was unsupported
markdown; no Supabase feature/API implementation was attempted or dependent on it.
Prior cleanup evidence is retained, not presented as newly queried H2 cleanup.

## AC. Files created

`scripts/diagnostics_v6b2fh2.py`, `scripts/analyze_journal_v6b2fh2.py`,
`scripts/plan_phase2_resume_v6b2fh2.py`, `test/test_v6b2fh2_bounded_diagnostics.py`;
this report, growth-baseline/resume-plan/offline-qualification JSON records.
Runtime tests use disposable framework-owned local directories/processes only.

## AD. Files modified

`scripts/qualification_runtime_v6b2fc3.py`, `scripts/phase2_semantics_v6b2fh.py`,
`scripts/certify_phase2_v6b2f.py`, `scripts/audit_phase2_v6b2f.py`,
`scripts/plan_phase2_resume_v6b2fh.py`, `scripts/preflight_targeted_phase2_v6b2f.py`,
`scripts/audit_phase2_cleanup_v6b2f.py`, `scripts/cleanup_stopped_targeted_phase2_v6b2f.py`,
`test/test_v6b2fh_semantic_resume.py`. Certification-only changes.

## AE. Focused tests

**100 passed,0 skipped,3 warnings,68.72s,exit0**, Linux.17 new H2 cases including
parameterized fallback variants; existing F11 semantic/manifest/controller/fork/
prefork/plan regressions included. Final exact command in qualification JSON.
During development an old inline-diagnostic assertion and a new cycle-projection
bookkeeping bug failed; both corrected offline and final suites PASS. No hidden skip.

## AF. Full regression

**1417 passed,6 skipped,18 warnings,74.26s,exit0**, freshly after final code patch.
Six existing opt-in live semantic tests (3 line26,3 line58); no new unexplained
skip. Existing framework deprecations. No client production change requiring
Flutter/React gates. Green regression is not hosted certification.

## AG. B2-01 status

CLOSED — retained development closure.

## AH. B2-02 status

CLOSED — retained development closure.

## AI. A09 status

CLOSED — retained development closure.

## AJ. B2-04 status

CLOSED — retained development closure.

## AK. B2-05 status

CLOSED — retained development closure; no Windows thread qualification implied.

## AL. ADR-013 status

ACCEPTED unchanged.

## AM. 6B-2F status

**BLOCKED pending targeted hosted resume.** H2 offline hardening READY; do not
close the final Phase2 matrix from these tests.

## AN. Async Reliability status

**NOT COMPLETE.** No production/staging/scale certification claim.

## AO. Recommended next action

Request authorization for only remaining F03/F04/F05/F06/F13/F14/F15/F16/F24,
S04,C3/C4, final I1–I10 audit, manifest-only cleanup and final regression on guarded
development sqlcckgdfxyrepqawahn. Retain F11 and all valid PASS evidence. Fresh
broker/topology/fixture/source preflight still mandatory after authorization.
Do not execute original all-gates command, reapply migrations, or begin another
phase/Roadmap Review automatically. No hosted run launched by H2.

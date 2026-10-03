# 6B-2F Phase 2 — F24 corrective and final certification

2026-10-02. Development project ONLY: `sqlcckgdfxyrepqawahn`.
F24 run `cecbc7ca-be7c-4e61-8879-cd50362b4fa2`.
All earlier valid fault evidence retained; only F24 was executed this round.

## A. Verdict

**F24 = NEW HOSTED PASS; I1–I10 = PASS; 6B-2F = PASS.**
**6B-2 Async Reliability = COMPLETE — DEVELOPMENT QUALIFIED.**
Independent final35 matrix/audit, cleanup and fresh final regressions PASS.
No production code, migration, schema/RPC/grant/RLS/policy change.

## B. Certification environment

Exact project ACTIVE_HEALTHY/PostgreSQL17.6.1.063 verified through metadata;
runtime guard requires development URL/ref and Linux. Fresh Redis reachable,
all-list queued0/unacked0/index0 and no active/reserved/scheduled/mixed workers.
Six shared fingerprints equal earlier clean baseline. Six RPC definitions match
prior hashes; service-only EXECUTE/invoker/empty search paths unchanged; RLS enabled
and anon/auth INSERT/UPDATE denied on intent/activity tables; immutable trigger enabled.
This security-only round did not start FastAPI/Worker/Beat or execute processing:
supported Linux Celery5.4 prefork2/prefetch1/single queue/separate Beat qualification
is retained from actual earlier hosted topology, not a new startup claim.
Supabase skill informed session cleanup, privilege/RLS and project checks.
[Official Data API security reference](https://supabase.com/docs/guides/api/securing-your-api)
was checked; changelog Markdown fetch unsupported. No platform change implemented.

## C. Evidence reuse policy/results

[Independent matrix/provenance](phase2-f24-final-independent-audit.json) validates
the immutable H2 plan and original artifacts, late run journal checksum and
production bundle. Prior run `d00c5d3e-ea8f-484d-87ec-a3202305a8cc` provides
F03/04/05/06/13/14/15/16/S04/C3/C4. F11 stays explicitly NEW HOSTED PASS from
`0d2bcf93-2413-4cfa-889f-e34d77421d03`, not reexecuted. Other earlier valid
scenarios are RETAINED HOSTED PASS. Historical blocked artifacts were not rewritten.
[Earlier A–AM detailed proof](phase2-final-report-v6b2f.md) remains history.
Current harness code hash:
`5fe795dcfb6af65bd508d9a11ccfea01f02a02f17c44d0852fe9a2ac5c6522da`.

## D. F01–F24 matrix summary

| Gate | Classification |
|---|---|
| F01 | RETAINED HOSTED PASS |
| F02 | RETAINED HOSTED PASS |
| F03 | RETAINED HOSTED PASS |
| F04 | RETAINED HOSTED PASS |
| F05 | RETAINED HOSTED PASS |
| F06 | RETAINED HOSTED PASS |
| F07 | RETAINED HOSTED PASS |
| F08 | RETAINED HOSTED PASS |
| F09 | RETAINED HOSTED PASS |
| F10 | RETAINED HOSTED PASS |
| F11 | NEW HOSTED PASS |
| F12 | RETAINED HOSTED PASS |
| F13 | RETAINED HOSTED PASS |
| F14 | RETAINED HOSTED PASS |
| F15 | RETAINED HOSTED PASS |
| F16 | RETAINED HOSTED PASS |
| F17 | RETAINED HOSTED PASS |
| F18 | RETAINED HOSTED PASS |
| F19 | RETAINED HOSTED PASS |
| F20 | RETAINED HOSTED PASS |
| F21 | RETAINED HOSTED PASS |
| F22 | RETAINED HOSTED PASS |
| F23 | RETAINED HOSTED PASS |
| F24 | NEW HOSTED PASS |

Every entry links to concrete provenance in the independent audit. No missing gate.

## E. F01/F02 durable admission/broker faults

RETAINED HOSTED PASS: original PostgreSQL durable admission, API restart,
real refused broker connect and automatic recovery checkpoints. No rerun.

## F. F03/F04 worker death

RETAINED HOSTED PASS from late run. Immediate-after-claim F03 intent
`9b3714e8-9d10-42f2-ba58-6bc3fdbf33a0`, gen1, actual SIGKILL then automatic
epoch2 ready. Separate F04/F16 snapshot explicitly processing at retry epoch2,
actual SIGKILL then automatic ready at epoch3. No manual state repair/requeue.

## G. F05/F06 stale fencing

RETAINED HOSTED PASS: replay of actual obsolete transcript epoch2 and preparation
epoch1 success/failure RPCs after B's canonical commit, rejected with
StaleContentClaim; all business-table hashes unchanged after each probe.
This is controller replay of killed/obsolete A ownership, not live A resuming.

## H. F07/F08 duplicate delivery

RETAINED HOSTED PASS: original distinct delivery receipts/canonical occurrence,
actual producer exit86/acknowledgement-loss reconciliation. Transport is not exactly-once.

## I. F09–F11 transient retry/broker/restart

F09/F10 retained real PostgreSQL schedule/all-service restart.
F11 retains owner's NEW HOSTED PASS classification: due-retry real Worker
publication failure06:51:55.756440Z, automatic publication06:52:58.829134Z,
recovered transcript epoch2 before overflow; same intent/gen/schedule.
No rerun or controller recovery enqueue in this round.

## J. F12 exhaustion

RETAINED HOSTED PASS: Phase1 actual seven child hard kills, transcript4/preparation3
finite claims, two later completed no-resurrection cycles and healthy progress.

## K. F13 permanent failure

RETAINED HOSTED PASS: late hosted epoch1 permanent/validation_failed terminal,
no retry timestamp and no resurrection through two completed cycles.

## L. F14 unknown failure

RETAINED HOSTED PASS: late hosted epoch1 unknown/unknown_failure terminal,
no retry timestamp/loop, two later exclusion cycles, safe enum metadata.

## M. F15 poison vs healthy

RETAINED HOSTED PASS: late combined snapshot healthy ready while preparation
poison pending epoch1 with future retry; poison eventually ready epoch2.
Phase1 all-slot timeout/exhaustion evidence additionally retained.

## N. F16 worker loss during retry

RETAINED HOSTED PASS: SAME intent
`bf7129c0-81b9-4476-b54c-017d5f543f9e`, gen1:
transient epoch1→due retry epoch2→actual SIGKILL→automatic lease/backoff→epoch3.
Three distinct ownership fingerprints, recovery_count1, no reset, one occurrence.

## O. F17/F18 admission capacity

RETAINED HOSTED PASS: actual cap49 concurrent PostgreSQL202/503 admissions,
cap50 never exceeded, loser partial membership/intent0, terminal capacity release.

## P. F19–F22 materialization

RETAINED HOSTED PASS: A09 actual X/Y CAS winner and real API exits71/72 before/after
commit plus fresh authenticated reconciliation. F24 now uses the SAME production
validation/persistence/RPC contract; no activity subsystem or contract weakened.

## Q. F23 explicit retry generation

RETAINED HOSTED PASS: owner authorized new intent UUID/generation; failed history
unchanged; real wrong-owner retry denied.

## R. F24 security bypass

NEW HOSTED PASS. Original fixture root cause: direct CAS payload lacked
`_materialization.provenance`, rejected P0001/invalid_payload before role probes.
Correction: isolated certification helper obtains trusted generation context,
uses real AIActivityGenerator with injected grounded structured fixture provider,
ActivityValidationService, ActivityPersistenceService and canonical receipt validator.
No live AI provider calls and no arbitrary marker placeholders.
The marker is produced by production storage policy: generation/persistence/validation
versions plus provenance whose source LO/Concept/TranscriptSegment/language match context.

[Offline qualification](phase2-f24-offline-qualification.json):287 passed,0 skipped,
18 warnings,67.88s. Invalid fixture rejected by canonical validator; injected
offline RPC transport returns reviewed P0001 invalid_payload (not hosted PG proof).
Initial registration-only hosted stop `6b92063a-986b-4f4b-af75-28184fab7827`
used unsupported H2 resource kind session; stopped BEFORE baseline/probes.
[Preserved stop evidence](phase2-f24-precondition-stop-v6b2f.json). Cleanup and
independent Auth/profile counts0. Registration corrected offline to supported
activity resource with session_id metadata; added real resource-vocabulary regression,
requalified before the successful F24 run. H2 runtime unchanged.

Hosted baseline persisted and fully canonically validated:
`BASELINE_CANONICAL_MATERIALIZATION_VALID`.
Activity `66db53a4-8c21-49c7-8338-f35d7e8ee502`;
session `a10b9f35-0e2e-4a6a-9e0b-5990e44ec750`;
intent `6589800c-b2c5-49da-9659-d63fc739b983`;
owned disposable video `cb015cc8-cb86-4465-a424-095e479451a1`.
Source LearningObject `8468146d-ee1b-44e9-939b-099188b1d2e5` was READ ONLY.
Baseline prompt hash `de7721efe16dc403d4defa803d876e8879195b240094c90c70b8fe8cc6fc3477`;
provenance hash `2148d78e1dc01e22efd6acf522481aed1170c6619ccb8125e85ed6eaaca2e480`.

Actual anon17 probes→401/42501; actual authenticated17→403/42501.
Targets: state, generation, claim_epoch (consumed retry budget), claim token, lease,
recovery counter, failure class/code, retry/dispatch timestamps; failure RPC;
prompt, expected answer, provenance, canonical CAS; new intent/activity insertion.
After EVERY probe reload full authoritative intent/activity/session/Library set:
unchanged, no partial write/new unauthorized row. No granted privileges to run probes.
Real verified B principal denied A activity by production ownership checks, unchanged.
Authorized service control then successfully reused exact canonical materialization.
[Redacted baseline/probes/control/persistence/cleanup](phase2-f24-live-v6b2f.json).

## S. S01–S05 startup/restart matrix

| Gate | Classification |
|---|---|
| S01 | RETAINED HOSTED PASS |
| S02 | RETAINED HOSTED PASS |
| S03 | RETAINED HOSTED PASS |
| S04 | RETAINED HOSTED PASS |
| S05 | RETAINED HOSTED PASS |

S04 actual child exit/replacement/lease recovery maps to F03/F16; not a whole-parent
reboot claim. Owner explicitly permitted worker/child exit. No rerun.

## T. Combined interaction checks C1–C6

| Gate | Classification |
|---|---|
| C1 | RETAINED HOSTED PASS |
| C2 | RETAINED HOSTED PASS |
| C3 | RETAINED HOSTED PASS |
| C4 | RETAINED HOSTED PASS |
| C5 | RETAINED HOSTED PASS |
| C6 | RETAINED HOSTED PASS |

C1 durable admission/broker recovery; C2 scheduled retry/process restart;
C3 one same-intent retry-death-recovery/budget timeline;
C4 recovered completion→duplicate receipt
`b5f0b64e-6448-43bf-8036-589092e50dab`→actual not_claimed/stale denial/one occurrence;
C5 all-slot bounded isolation plus healthy progress; C6 committed CAS receipt loss
plus fresh authenticated reconciliation. All six combined timelines retained, not
unit-only inference. Final35 counts:33 RETAINED HOSTED PASS,2 NEW HOSTED PASS (F11,F24).

## U. I1–I10 invariant audit

| Invariant | Result | Concrete hosted gates |
|---|---|---|
| I1 | PASS | F01, F02, S05 |
| I2 | PASS | F03, F04, F16, S04 |
| I3 | PASS | F05, F06, C4 |
| I4 | PASS | F12, F16, C3 |
| I5 | PASS | F12, F13, F14, F15 |
| I6 | PASS | F23 |
| I7 | PASS | F07, F08, C4 |
| I8 | PASS | F19, F20, F21, F22 |
| I9 | PASS | F24, F23 |
| I10 | PASS | S01, S02, S03, S04, S05 |

I1 durable accepted-work recovery; I2 actual kill/lease recovery no strand;
I3 stale business writes denied; I4 real4/3 exhaustion and C3 budget not reset;
I5 terminal exclusion/poison progress; I6 explicit retry new history;
I7 canonical dedup despite actual transport duplicate; I8 real CAS/process winner;
I9 real JWT A/B ownership denial + hosted work/claim/retry/materialization mutations
denied + authorized service control; I10 automatic startup/recovery without DB repair.
[Independent audit](phase2-f24-final-independent-audit.json) PASS. No required
invariant UNKNOWN. Claims scoped to supported development scenarios/topology.

## V. Worker topology certification

Retain accepted Linux/prefork/concurrency2/prefetch1/single celery queue/separate Beat.
Earlier actual hard-limit replacement supplied liveness proof. Proof-only short
limits did not alter production1500/1800/2100 or Beat60.
Windows-native thread workers remain NOT RELIABILITY QUALIFIED.

## W. Network/deadline assessment

Redis reachable and clean; no DNS/TLS/auth architecture change.
Per-I/O producer bounds are not total HTTP/DB/DNS deadlines. Existing network
qualification is scoped, not all-failure/production-scale certification.

## X. Operations debt

6B-4 OPERATIONS: parent/Beat supervision, network/TLS/secrets lifecycle, total
deadlines, alert/metrics/backlog lag and operator visibility. No operations phase begun.

## Y. Scale-triggered debt

6B-5 SCALE-TRIGGERED: multi-replica capacity, queue split/fairness, distributed
provider concurrency, cap50 tuning and load qualification. No scale phase begun.

## Z. Safe-defer debt

SAFE DEFER: existing framework deprecations and historical/dormant task maintenance.
Archived full Phase2 harness is retained verbatim for evidence integrity; its old
F24 placeholder setup is superseded by `scripts.certify_f24_v6b2f`, not a supported
future qualification entrypoint. No6B-2G created.

## AA. New async release blockers

No new production correctness/security blocker revealed. Both fixture/precondition
defects corrected without changing production; all required hosted gates/audit PASS.
H2 journal retained10MiB cap: successful F24 journal42 records/21836 bytes,
hash `a65a7ae41cca8c162f7244f3e02dc932cca3f33ea02fe8f119ae0e470872a7eb`;
diagnostic inventory/hash valid, no recursion/torn/capacity defect.

## AB. Cleanup

Manifest-only session/activity, own disposable intent/video/Library and two Auth/profile
fixtures removed, with global session logout before Auth deletion. Borrowed source
LO/Concept/Transcript/Video not deleted or updated. No jobs published/queues purged;
no qualification service launched or unrelated process stopped.
[Independent overall audit](phase2-f24-final-independent-audit.json):
DB0/Auth0/queued0/reserved0/unacked0/retry-due0/owned-processes0; learner profiles,
preferences, Library and sessions0. Six shared full-row fingerprints unchanged.
Earlier late certification run's learner/process/source/journal residue also checked.
Private manifest/journal evidence retained; deleted disposable data not restored.

## AC. Focused regression

Fresh AFTER cleanup:365 passed,0 skipped,18 existing warnings,80.73s,exit0.
F24/security, lifecycle/prefork, dispatch/fencing/CAS/retry/backpressure/isolation,
H/H2 and combined certification/authority suites included.
[Exact commands/results](phase2-f24-final-regression.json).

## AD. Full backend regression

Fresh AFTER cleanup: **1423 passed,6 skipped,18 existing warnings,82.45s,exit0**.
Six unchanged opt-in live semantic-provider skips:3 line26 and3 line58 in
test_live_semantic_provider.py. No unexplained new skips. No client code changed.

## AE. B2-01 status

CLOSED — preserve scoped development durable-dispatch closure.

## AF. B2-02 status

CLOSED — preserve development lease/fencing closure and combined proof.

## AG. A09 status

CLOSED — canonical CAS/immutable materialization remains valid and unchanged.

## AH. B2-04 status

CLOSED — bounded retries/admission/history preserved.

## AI. B2-05 status

CLOSED — supported Linux execution-isolation proof retained, not rerun.

## AJ. ADR-013 status

ACCEPTED — supported Linux/prefork direction preserved; no topology decision change.

## AK. 6B-2F final status

**PASS.** Matrix35 complete and I1–I10 PASS, cleanup PASS, final regressions green.
[Machine-readable final closure/provenance](phase2-final-closure-v6b2f.json).

## AL. 6B-2 Async Reliability final status

**COMPLETE — DEVELOPMENT QUALIFIED.** No staging/production/production-scale certification.

## AM. Recommended next macro action

**Project-level DeepLingo Roadmap Review.** Not begun automatically.

Changes: certification fixture/helper/narrow F24 harness/tests/read-only final auditor,
redacted evidence and documentation only. Production changes=NONE; migration=NONE;
schema/RPC/grants/RLS/provider-policy/dependency/client changes=NONE.

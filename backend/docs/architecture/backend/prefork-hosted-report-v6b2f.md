# 6B-2F — Hosted Linux prefork qualification: interrupted / BLOCKED

2026-10-01. Owner authorization: B2-05 hosted development qualification, then
conditional remaining certification. Phase 2 was NOT started. This report
supersedes hosted-readiness only, not the historical Windows failure/local proof.

## A. Verdict

**BLOCKED.** Hosted P0/P1/P2 and both-stage fencing checkpoints recorded PASS.
The Linux/WSL execution ended unexpectedly with exit1 before repeated hangs
reached transcript4/preparation3. All Python actors disappeared; private `/tmp`
journal/logs were absent. No traceback identifying the shutdown cause was returned.
Do NOT call this a semantic/schema/Redis defect, a worker-parent survival PASS
through final exhaustion, or a complete independent PID/log audit.

## B. Certification environment

ONLY development `sqlcckgdfxyrepqawahn`, ACTIVE_HEALTHY, PostgreSQL17.6;
ENVIRONMENT=development and broker SHA256
`a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe` matched.
Redis PING from Windows and Linux PASS, initial queued/unacked/index0;
inspect ping/active/reserved/scheduled null: no responding pre-existing worker.
Initial intents0, certification Videos0/Auth0. No migration or schema/RPC edit.
History remained 2B20260930023920, 2C20260930045104, 2D20261001033203,
corrective2E20261001053159. Admission/claim/recovery/current-failure/old-denial
function hashes matched previous deployment; invoker and empty search_path intact.

## C. Fault matrix summary

Phase1 prerequisite stopped on interruption. F01–F24 NOT RUN as the remaining
combined matrix. Partial overlap is evidence below, not promotion of all scenarios.
Historical scoped B2-01/B2-02/A09/B2-04 closures retained, not fresh combined PASS.

## D. Startup/restart matrix

S01–S05 NOT RUN. Unplanned whole-WSL loss is not a controlled restart proof.
No task-owned manual worker restart supplied P1/P2 recovery. No restart was
attempted to force repeated-hang PASS after interruption.

## E. F01 lost initial publish

Remaining scenario NOT RUN.

## F. F02 broker unavailable

NOT RUN. Initial sandbox ConnectionError was followed by authorized external
PING success; do not misclassify sandbox reachability as a development outage.

## G. F03/F04 worker death

Phase1 real claimed hangs/child replacement and product recovery recorded for
transcript and preparation. Remaining distinct combined scenarios NOT RUN.

## H. F05/F06 stale worker fencing

Phase1 reconstructed private OLD ownership only for attack, not recovery: current
hosted success AND `record_content_work_failure` RPCs rejected old token/epoch
after new owner completed, both stages. Intent snapshots unchanged. Remaining
partial-business-write/pause-resume combined scenarios NOT RUN.

## I. F07/F08 duplicate publication

NOT RUN; no accepted-receipt/producer-exit certification claim.

## J. F09/F10 transient retry/restart

NOT RUN as the combined scenarios. P1/P2 natural lease_lost retry used existing
PostgreSQL backoff unchanged. No total-budget reset observed through epoch2.

## K. F11 broker loss during retry

NOT RUN.

## L. F12 exhaustion

**INCOMPLETE.** At interruption both poison intents were generation1, epoch2,
recovery_count2, pending with durable next_retry_at; not terminal. Transcript
intent `8051f9ec-b8f0-49aa-a98c-4006c44fac42`; preparation intent
`f725346b-3dd0-4ece-9e2c-44704b7d5c3f`. Their future due times were
20:37:12 and20:37:16+07:00. No claim4/3 or later terminal Beat cycles proved.

## M. F13 permanent failure

NOT RUN.

## N. F14 unknown failure

NOT RUN.

## O. F15 poison vs healthy

P1 healthy work completed with one hung slot; repeated-hang final healthy gate
NOT REACHED. This does not qualify the combined poison/exhaustion scenario.

## P. F16 worker loss during retry

Repeated hang second claims were hard-killed, but final legitimate terminal
outcome was not reached before runtime loss. Remaining scenario NOT RUN.

## Q. F17/F18 admission capacity

NOT RUN; existing cap50 policy unchanged, no load/capacity claim.

## R. F19–F22 materialization races/crashes

NOT RUN; A09 prior development closure preserved, no new session/CAS fixtures.

## S. F23 explicit retry generation

NOT RUN; generation policy unchanged.

## T. F24 security bypass

NOT RUN as fresh role execution. Read-only current function catalogue checked;
historical hosted role proof retained, not replaced by catalogue-only proof.

## U. Cross-scenario invariants

Accepted work remained durable across runtime loss (I1); P1/P2 real recovery
preserved identity and fenced old ownership. Overall I1–I10 certification remains
INCOMPLETE. Cleanup deletes test work intentionally; it is not recovery evidence.

## V. Network/deadline assessment

Development broker reachable; this interruption has no established DNS/TLS/auth
cause. Producer bounds, durable backoffs and strict providers untouched. Universal
HTTP deadline framework remains 6B-4 debt; not used as the blocking justification.
The blocker is incomplete mandatory live qualification after Linux runtime loss.

## W. Worker hard-limit/pool assessment

[Saved hosted checkpoints/events](prefork-hosted-live-v6b2f.json), nonce
`7cb67ef380fc5e80`; app+harness SHA256
`3354dc9aa892fab564c5046300adefd9f4d1d25f58a16e643c82ff0c33745f76`.
Actual canonical launcher: Linux WSL, `celery.concurrency.prefork:TaskPool`,
concurrency2, prefetch multiplier1/count2, one `celery` queue; separate Beat.
Parent410, initial children413/414; API411, Beat439. Production1500<1800<2100
unchanged; proof task5<10<lease15 and Beat2s process-only, real60/120/240 backoff.
Deterministic adapters only replace source/provider ports of actual V3 factories;
current PID-owned Supabase proxy replaces the old smoke thread-local fixture patch.

Times below are **+07:00**, not UTC:

| Gate | Captured live evidence | Outcome |
| --- | --- | --- |
| P0 | Children413/414 completed ordinary transcript+preparation for two Videos, one LO each | Recorded PASS |
| P1 | Child414 hung20:30:36.777; replacement438 started20:30:46.781, same parent410. Healthy completed on available capacity; original transcript intent0215a28a… epoch2/gen1 completed20:31:58.994, preparation ready20:32:02.112 | Recorded PASS |
| P2 exact starvation | Preparation438 hung20:32:06.637; transcript413 hung20:32:08.722. Beat receiptc8e0b39d-a6fb-4d18-93bf-259b939820c6 published20:32:09.072 and captured reserved. Replacement484 started20:32:16.918;485 at20:32:18.721, parent410 unchanged | Recorded PASS |
| Starved reconciler | SAME receipt began on484 at20:32:17.258, finished20:32:18.892, scanned1/dispatched1 | Recorded PASS |
| Real recovered stages | Preparation37dcc6a4… epoch2 completed20:33:26.871; transcriptdfc50d7d… epoch2 completed20:33:27.919, downstream ready20:33:31.214; same UUID/gen1, new fingerprints | Recorded PASS |
| Repeated hangs | Observed logs: hard10/SIGKILL484 at20:33:46.173,485 at20:33:49.990; epoch2 kills529 at20:35:05.224,528 at20:35:09.023. Later runtime disappeared before budgets finished | INCOMPLETE |

The full private log and later child events were lost with `/tmp`; observed log
lines above are from tool output, not a retained complete independent audit.
The saved early PASS checkpoints do not close B2-05.

## X. Data-integrity audit

[Redacted audit BEFORE cleanup](prefork-hosted-interruption-cleanup-v6b2f.json):
10 exclusive Videos,17 unique intents:15 completed and2 pending; no duplicate
intent ID or Video/stage/generation in inspected rows. Healthy-final fixture was
created but not admitted. Shared-content checks use freshly recorded SHA256s
and independently repeated identical SQL MD5 query, not incompatible historical
fingerprint serializations. No shared pedagogical data changed.

## Y. Security/grants audit

No grants/RLS/functions changed. Supabase/PostgreSQL skills guided exact targets,
ownership/reference checks and independent verification. No advisory ad-hoc DDL.
Original private JWT was lost; one owned auth.sessions row was removed before
Admin Auth user deletion. Existing stateless access-token invalidation is NOT
claimed from session/user deletion alone.

## Z. Cleanup

Private manifest lost; exact10 IDs were reconstructed from saved run nonce,
checkpoint IDs and independent read-only hosted inventory. Cleanup script has
immutable IDs and checks each exact row's nonce/round/title and learner references;
never deletes by a broad fixture prefix. Removed10 fixture Videos with owned
derived data/17 intents, one unreferenced fixture-only Concept and one Auth learner.
These disposable rows were deleted, not archived; redacted audit is retained.
No Redis receipt required removal: queued/unacked already0. No purge or unrelated
process kill. Independent SQL: Videos/intents/Auth/sessions/profile/Library0;
all intents0 => retry_due0. Independent Redis PING true, queued/unacked/index0.
Runtime check found no Python actors and private directory absent; WSL listed
Ubuntu STOPPED. Six REST full-row SHA256s and five repeated SQL MD5s match baseline.

## AA. Focused regression

Fresh AFTER cleanup, Linux: **269 passed,0 skipped,18 warnings,13.20s**, exit0.
Prefork lifecycle/guard,2F plan,2B/2C/2D/2E/corrective/publisher,auth/authority/
Supabase security. [Exact evidence](prefork-hosted-regression-v6b2f.json).

## AB. Full backend regression

Fresh Linux: **1355 passed,6 skipped,18 warnings,16.46s**, exit0.
Fresh Windows: **1354 passed,7 skipped,16 warnings,16.21s**, exit0.
Command `python -m pytest test -q -rs -p no:cacheprovider` with respective venv.
Six existing opt-in live-semantic skips; Windows adds actual-fork skip which
passed on Linux. Existing dependency deprecations; no unexplained new skips.
Only proof scripts/tests/docs added; no production application/frontend change.

## AC. B2-01 status

CLOSED on prior authorized development evidence, preserved.

## AD. B2-02 status

CLOSED on prior authorized development evidence, preserved; current fencing overlap
recorded, not a complete replacement certificate.

## AE. A09 status

CLOSED on prior authorized development evidence, preserved.

## AF. B2-04 status

CLOSED on prior authorized development evidence, preserved; hosted repeated-hang
topology-wide qualification remains incomplete, not a demonstrated budget regression.

## AG. New release blockers

**B2-05 OPEN. ADR-013 PROPOSED.** Interrupted qualification and lost private audit
prevent required finite-hang/no-resurrection/final-healthy proof. Root cause of
WSL exit1 NOT ESTABLISHED. No SQL/runtime hotfix made to force PASS.

## AH. 6B-4 operations debt

Service/runtime supervision, durable proof journal retention, ordinary total
network deadlines/alerts remain operational follow-up. Mandatory missing live
gates cannot be deferred as operations debt while declaring this phase complete.

## AI. 6B-5 scale-triggered debt

Queue split, replica fairness/provider budgets, cap tuning/load/autoscaling deferred;
none implemented or certified.

## AJ. Safe-defer debt

Existing deprecations, dormant legacy maintenance, broader synchronous B2-03 unchanged.
No secret/token/raw provider error saved in public artifacts.

## AK. Async Reliability final status

**NOT COMPLETE — hosted Linux/WSL qualification interrupted before repeated-hang
terminal budgets, post-terminal Beat cycles and final healthy-work proof.**

ADR-013: **PROPOSED**. B2-05: **OPEN**. Exact observed topology is Linux prefork2 /
prefetch1 / single celery queue / separate Beat, not fully hosted-qualified yet.
No staging/production/capacity certificate.

## AL. Recommended next action

Review/stabilize the Linux execution host and durable private proof-journal
retention, then repeat the unfinished hosted B2-05 proof. Do not treat deleted
fixtures as resumable intents. Conditional Phase2 remains unstarted until every
Phase1 requirement passes. No new macro phase,6B-2G/3/4/5 or product work started.

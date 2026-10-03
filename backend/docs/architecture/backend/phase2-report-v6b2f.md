# 6B-2F Phase 2 — stopped certification report

Date: 2026-10-02. Only authorized hosted development `sqlcckgdfxyrepqawahn` and its guarded development broker. Run `ae8b0b87-7ed0-483a-bb1d-44defce7b9c0`.

## A. Verdict

**BLOCKED — certification harness checkpoint failure; required combined matrix incomplete. Async Reliability = NOT COMPLETE.** No new production correctness violation was established. Do not interpret a green regression or completed individual fixtures as final certification.

## B. Certification environment

Supabase project ref verified via project metadata and runtime guards, ACTIVE_HEALTHY, PostgreSQL17. Development broker endpoint guarded against configured expected identity; initial queued/unacked/active/reserved/scheduled state empty. Linux Ubuntu, Celery5.4.0, actual prefork concurrency2/prefetch multiplier1, one `celery` queue, separate Beat. No Windows threads participated. Database migration = **NONE**. No hosted RPC/schema/grant/policy changes, queue purge, production/client code edits or unrelated process kills.

Read-only catalog evidence: [preflight](phase2-catalog-preflight-v6b2f.json), [roles/constraints](phase2-catalog-roles-v6b2f.json). Prerequisites2B/2C/2D/corrective2E remain in migration history; failed2E absent. Five selected current RPC hashes match prior async preflight. Immutability trigger remains. Six selected functions are invoker with empty search paths, anon/authenticated execute denied, service execute allowed.

## C. Evidence reuse policy/results

[Pre-execution selection](phase2-evidence-plan-v6b2f.md) records exact old rounds and equivalence reasons. Read-only offline `retained()` validation completed successfully for F12/F17/F18/F19/F20/F21/F22/F23. Unchanged admission/CAS SQL is independent of Celery pool; previous real hosted races and API process deaths remain evidence, not newly run proofs. F12 retains the same qualified prefork finite4/3 recovery budget plus typed2E exhaustion. Preserve previous baseline closures. Do not use them to substitute the missing topology-dependent combined groups.

The historical A09 core verdict is scoped: `CORE HTTP/PROCESS GATES PASS; supplementary security/Practice/Review gates still required`; its separate supplement is PASS. Audit parser was corrected to require both, not falsely assert the core alone was full PASS. Worker duplicate receipt uses `work_intent_id`, not `intent_id`; the new audit parser and regression check reflect that actual contract. Neither correction changes production or the running proof.

## D. F01–F24 matrix summary

| Scenario | Final evidence status for this report |
|---|---|
| F01 | Fresh PASS: durable pending admission, automatic recovery after owned service restarts |
| F02 | Fresh PASS: actual refused Kombu socket, bounded HTTP, eventual automatic recovery |
| F03/F04 | Pending Phase2 combined execution; previous B2-05 death baseline remains valid |
| F05/F06 | Pending Phase2 business-table fence replay after recovery; prior fencing baseline retained |
| F07 | Fresh PASS: actual duplicate Redis receipts, one authoritative claim/occurrence |
| F08 | Fresh PASS: actual API exit86 after publish acceptance, lost ACK, automatic republish |
| F09/F10 | Fresh PASS: PostgreSQL future retry survives all-service restart, same intent/gen epoch2 |
| F11 | BLOCKED checkpoint: wrong actor marker; supporting real due-loss/recovery observations retained, not promoted to controller PASS |
| F12 | Retained equivalent PASS: actual qualified prefork4/3 exhaustion and two exclusion cycles |
| F13/F14 | Fresh Phase2 group not reached |
| F15 | Retained hanging/healthy component; planned fresh terminal-class/healthy group not reached |
| F16 | Combined retry-claim child death/recovery not reached |
| F17/F18 | Retained equivalent PASS: actual cap49 race202/503/max50, no partial loser, capacity release |
| F19–F22 | Retained equivalent PASS: actual X/Y race, before/after CAS process death, lost receipt/retry |
| F23 | Retained equivalent PASS: owner/new UUID/gen and unchanged failed history, wrong owner denied |
| F24 | Historical hosted CAS denial/current catalog retained; fresh work-field attacks not reached |

Six fresh F gates plus four fresh S gates were checkpointed PASS; eight F scenarios have validated retained equivalent evidence. No complete29-scenario certification audit is claimed.

## E. F01/F02 durable admission/broker faults

F01 intent `819f815c-1773-49f7-8752-84b2c29e3eae` survived committed admission and scoped immediate publication failure. Beat/reconciler resumed after API/Worker/Beat restarts without controller enqueue or manual DB repair, transcript/preparation completed with one occurrence. F02 actual production publisher was redirected only in the owned API connection construction to refused local socket; measured publisher0.07443s, HTTP1.82879s, recovered automatically. This proves this refused-connect path, not every DNS/TLS/blackhole deadline.

## F. F03/F04 worker death

Not executed in this Phase2 run because certification stopped at F11. Prior B2-05 real seven SIGKILL/replacement, lease recovery, transcript/preparation exhaustion proofs remain baseline evidence; they do not close missing C3/C4.

## G. F05/F06 stale fencing

Planned replay of actual obsolete transcript/preparation claims against hosted repositories and comparison of Video/Transcript/Segment/Occurrence/Intent business hashes was not reached. No new stale-write acceptance was observed; no fresh denial proof is claimed.

## H. F07/F08 duplicate delivery

F07 controller publishes distinct receipts `35f7b9e9-10aa-46c3-9c05-37e5fa10c9d9` and `2da31d64-3d07-43a7-a8bc-d43f52bc94da` in addition to API delivery. Actual Worker processed transport; transcript epoch1, exactly one occurrence. F08 intent `39d99bb7-f976-4033-979f-c7047ea13d29`: broker accepted, producer API exits86 before dispatch ACK; authoritative row remained pending/last-dispatched null and Redis contained delivery. Reconciler automatically republishes while original delivery is fixture-held; four observed published receipts, one canonical claim after release. No promise of exactly-once transport/execution.

## I. F09–F11 transient retry/broker/restart

F09/F10 intent `c9f7694e-4a15-440b-849a-67fa295deffa`: epoch1 transient timeout, durable future `next_retry_at`, restart all owned API/Worker/Beat, same generation/intent completes epoch2 without manual enqueue.

F11 controller waits for `due-broker-failed`, but the new wrapper was restricted to `mode == 'beat'`. Beat publishes the reconciler task; that task's intent publisher runs inside Worker. Therefore the new Beat-specific marker cannot be created on that path. Deadline420s expires at `proof` line273 / `wait` line168, RuntimeError, outer exit1. This is a certification harness orchestration defect, not demonstrated production data loss or Redis unreachability. Live script was not changed while running; no hot-fix/retry of the matrix was performed.

Separately, the reused worker harness actually injects `retry_publish_failed` at **12:43:30.533373+07**, after the persisted due time **12:43:28.680516+07**, epoch1. Same intent `ba457cc4-12f7-458a-a233-87aab077ffcd` completed epoch2 at12:44:34, preparation completed, one occurrence. These observations support production recovery and are saved, but do not manufacture the missing intended F11 checkpoint or the rest of Phase2. Initial diagnosis that the *new* fault marker was not triggered must not be read as denying this older Worker fault.

## J. F12 exhaustion

Retained [Phase1 audit](remaining-b205-independent-audit.json): actual Linux prefork transcript4/preparation3 hard-kill exhaustion; seven kills; two completed later reconciler cycles exclude terminal work. [Typed retry proof](content-retry-remaining-live-v6b2er.json) covers ADR012 transient exhaustion. Current claim/recovery/failure RPC definitions and policy match. No newly run exhaustion claim.

## K. F13 permanent failure

Fresh permanent-class fixture group not admitted/reached. Prior ADR012/2E baseline and green focused tests remain, but fresh Phase2 interaction is pending.

## L. F14 unknown failure

Fresh unknown-class fixture group not admitted/reached. No infinite loop observed; no fresh live terminality claim.

## M. F15 poison vs healthy

Retained qualified Phase1 evidence proves actual hanging child termination, replacement and healthy work after hard kills. Fresh permanent/unknown/healthy/preparation-transient concurrent group was not reached. Do not claim this additional group passed.

## N. F16 worker loss during retry

Not reached. Required fresh epoch2 SIGKILL, same-intent epoch3/token replacement, natural lease recovery and finite budget audit remain pending.

## O. F17/F18 admission capacity

Retained [2E-R proof](content-retry-remaining-live-v6b2er.json) and [independent audit](retry-evidence-audit-v6b2er.json): actual49 active, independent concurrent admissions202/503, maximum50, rejected partial rows0; terminalizing an owned current claim releases capacity and new admission succeeds. Consumers were quiesced; unchanged PostgreSQL admission transaction makes old pool irrelevant.

## P. F19–F22 materialization

Retained [A09 core](activity-materialization-live-core-v6b2d.json) plus [supplement](activity-materialization-supplement-v6b2d.json): X != Y, PERSISTED/REUSED converge; actual API exit71 before CAS leaves absence and fresh retry persists; exit72 after commit loses response and fresh authenticated HTTP retry reuses canonical winner. CAS function fingerprint and immutable trigger remain. Celery pool is outside this path.

## Q. F23 explicit retry generation

Retained 2E-R hosted owner/nonowner HTTP and persistence audit: new intent UUID/generation, failed history unchanged, wrong-owner denial. Admission/authority code and SQL unchanged. No attempt to alter old failed rows during this certification.

## R. F24 security bypass

Current hosted catalog confirms RLS enabled, anon/auth UPDATE denied on work-intent/activity tables, narrow RPC execute grants and immutable materialization trigger. Retained A09 role attacks prove table/RPC42501 and immutable-payload bypass23514. The planned fresh hosted PATCH of work state/gen/retry/failure/lease/token/epoch and failureRPC role probes was not reached. Catalog/normal unit tests do not replace that pending live gate.

## S. S01–S05 startup/restart matrix

S01 PASS pending API restart; S02 PASS actual queued deliveries then Worker restart; S03 PASS future retry then Beat restart; S05 PASS all three actors restarted around durable pending, and later future retry. S04 pending combined post-claim Worker death group. Restarts were explicit owned service operations, not production supervision.

## T. Combined interaction checks C1–C6

C1 PASS F01/F02. C2 PASS F09/F10/S03. C3 pending F16. C4 pending post-recovery duplicate plus stale business fence (ordinary F07 duplicate alone is insufficient). C5 retained Phase1 actual repeated kills plus healthy afterward. C6 retained A09 committed-response-loss plus fresh HTTP retry. **Combined matrix is incomplete.**

## U. I1–I10 invariant audit

I1 supported F01/F02/S05; I2 partial, missing combined F16/S04; I3 retained baseline but pending combined F05/F06; I4 retained F12; I5 retained exhaustion component, missing fresh F13/F14 group; I6 retained F23; I7 fresh F07/F08; I8 retained F19–F22; I9 historical CAS/current grants, missing fresh work-field probes; I10 supported by executed S01/S02/S03/S05 but S04 pending. **No all-ten invariant PASS.** Final full independent-matrix auditor was deliberately not run: it rejects BLOCKED evidence. A separate read-only cleanup auditor passed.

## V. Worker topology certification

Actual final parent579, children583/584, `celery.concurrency.prefork:TaskPool`, concurrency2, aggregate reserved/prefetch-count2 corresponding to multiplier1, only `celery` queue; Beat separate PID593. Existing canonical Linux launcher and current PID-owned Supabase proxy were used, not old smoke thread-local client. Proof-only limits20/30/45s and Beat2s preserve ordering; production1500/1800/2100s/Beat60 unchanged. Executed groups did not invalidate ADR013; Phase2 combined certification remains incomplete.

## W. Network/deadline assessment

F02 establishes bounded refused-connect publisher/HTTP for this path only. Existing hard child limits mitigate indefinite capacity occupation under supported topology; missing overall DB/HTTP/DNS deadlines remain **6B-4 OPERATIONS**, not demonstrated data-loss correctness failures. Redis was reachable throughout F11 health observations; this stop is not a broker network outage. No global deadline framework introduced.

## X. Operations debt

**6B-4 OPERATIONS:** production API/Worker/Beat supervision, Beat liveness alerting, recovery-lag/terminal/backlog metrics and SLOs, total network deadlines, Redis TLS/secrets hygiene. Restart proof does not implement an external supervisor. Historical WSL shutdown causality remains indeterminate; no fabricated root cause.

## Y. Scale-triggered debt

**6B-5 SCALE-TRIGGERED:** multi-replica worker/DB capacity, fairness/queue isolation, provider-wide concurrency controls, autoscaling, measured throughput/load testing and cap50 production tuning. None implemented here; no claim of scale qualification.

## Z. Safe-defer debt

**SAFE DEFER:** dormant legacy Celery registration review, framework deprecation warnings, historical documentation cleanup. Dormant legacy tasks were not revived/certified. No6B-2G created.

## AA. New async release blockers

**ASYNC RELEASE BLOCKER (qualification evidence, not proven runtime correctness):** intended F11 marker/checkpoint failure, missing remaining topology-dependent/combined/security groups and complete invariant audit. No new accepted-work loss, indefinite stranding, stale authoritative mutation or CAS overwrite was established. Correct the certification-only fault location/monitor offline, preserve this run and completed checkpoints, then resume only affected/unexecuted groups with their own manifest/provenance; do not blindly replay the entire matrix. No production SQL/code hot-fix is recommended or authorized by this report.

## AB. Cleanup

Final controller cleanup and [independent read-only audit](phase2-cleanup-audit-v6b2f.json) PASS: fixtureDB0, Auth0, queued0, reserved0, unacked0, retry-due0, qualification-owned processes0; shared full-row fingerprints unchanged for Video/Transcript/Segment/Concept/LearningObject/SessionActivity.1219 complete durable journal records; no torn records. Existing fixture rows checked by IDs/nonce/learner ownership; only owned videos/occurrences and unused nonce Concept removed; temporary Auth user removed. Exact owned Redis receipts only, **no purge**. No unrelated process stopped. Disposable deleted fixtures cannot be restored as live fixtures; redacted persistence snapshots and checkpoints remain. Private claim tokens/fixture manifest/runtime logs remain ignored local operational state, not deliverables.

[Additional independent hosted SELECT audit](phase2-learner-cleanup-v6b2f.json) of the exact manifest learner confirms Auth/profile/language-preference/Library residue each0; no learner initialization residue remains.

## AC. Focused regression

After cleanup and independent audit: **310 passed, 0 skipped, 18 warnings, 23.73s, exit0** in qualified Linux runtime. Lifecycle/fork/client, B201/B202/A09/B204/B205, combined harness, authority/security and Review materialization covered. Exact command in [regression record](phase2-regression-v6b2f.json). Eight new offline Phase2 harness/audit tests are included. They do not substitute hosted gates. No Flutter/React production change; no client regression required this round.

## AD. Full backend regression

Fresh after cleanup: **1385 passed, 6 skipped, 18 warnings, 27.60s, exit0**. Six existing opt-in live semantic-provider tests skipped (3 atline26,3 atline58); no new unexplained skip. Existing Pydantic/multipart/gotrue/anyio/FastAPI deprecations. Full command: `python -m pytest test -q -rs -p no:cacheprovider` in qualified Linux environment. Earlier Phase1 counts and pre-live harness counts are not presented as fresh final verification.

## AE. B2-01 status

**B2-01 = CLOSED**, prior development closure preserved; fresh F01/F02/F08 support it. Not production certified.

## AF. B2-02 status

**B2-02 = CLOSED**, prior development lease/fencing closure preserved. Missing Phase2 combined proof does not by itself invalidate a prior closure.

## AG. A09 status

**A09 = CLOSED**, retained actual hosted CAS/process-death/security baseline with unchanged function/trigger.

## AH. B2-04 status

**B2-04 = CLOSED**, prior development retry/backpressure closure preserved; fresh retry/restart supports it.

## AI. B2-05 status

**B2-05 = CLOSED**, prior Phase1 qualified prefork hard-kill/recovery/budget/healthy proof preserved. No evidence that selected topology became invalid.

## AJ. ADR-013 status

**ADR-013 = ACCEPTED**, unchanged. Windows-native threads remain NOT RELIABILITY QUALIFIED.

## AK. 6B-2F final status

**6B-2F = BLOCKED — Phase2 incomplete**. Phase1 remains PASS; Phase2 cannot be closed from this run.

## AL. 6B-2 Async Reliability final status

**6B-2 Async Reliability = NOT COMPLETE.** Do not say COMPLETE — DEVELOPMENT QUALIFIED, production-ready, staging-certified or scale-certified.

## AM. Recommended next macro action

**Complete the affected/unexecuted Phase2 certification gates after offline harness correction**, preserving this run's valid evidence. Only after all required evidence/cleanup/regression pass: **Project-level DeepLingo Roadmap Review**. Roadmap review and any new product/operations/scale phase have NOT begun.

## Evidence and change inventory

[Redacted live checkpoints/persistence](phase2-live-v6b2f.json); [cleanup audit](phase2-cleanup-audit-v6b2f.json); [regression totals/commands](phase2-regression-v6b2f.json); [evidence plan](phase2-evidence-plan-v6b2f.md). Durable private manifest/logs are in the ignored run directory, not published. Phase2 self/source aggregate `eee96dee0995227572c1c2ecb3ab870a43abcf79d8b41468ecf79a53fc283c16` stayed unchanged while live actors ran.

Changes are certification scripts, eight offline harness/audit tests and backend round records only. Preexisting dirty production/backend/client changes were preserved; no claim that the entire worktree is clean. No new dependency, migration, SQL policy, provider prompt/model or runtime business-policy change. Audit helper corrections are evidence parsing, not repairs to hosted state. The harness location defect remains explicitly documented rather than silently altered after the run.

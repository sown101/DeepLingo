# 6B-2F-H — Offline Harness Correction & Targeted Resume Plan

2026-10-02. Scope: certification scripts/tests/runbook ONLY. Hosted qualification, broker access, DB queries/mutations, migrations and product changes this task: **NONE**.

## A. Verdict

**READY TO RESUME 6B-2F PHASE 2 HOSTED CERTIFICATION**, subject to separate explicit authorization. This is offline harness readiness, NOT completion of the hosted matrix.

## B. Phase 2 interruption summary

Previous run `ae8b0b87-7ed0-483a-bb1d-44defce7b9c0` stopped at F11, after ten F/S PASS checkpoints. Previous cleanup and independent DB/Auth/Redis/process/fingerprint audits PASS. Read [original report](phase2-report-v6b2f.md), [redacted snapshots](phase2-live-v6b2f.json), and all1219 durable journal records. Saved source aggregate was `eee96dee0995227572c1c2ecb3ab870a43abcf79d8b41468ecf79a53fc283c16`. These files/journal were not rewritten.

## C. Exact F11 harness root cause

Expected: Beat invokes the intent publisher and creates `due-broker-failed`. Actual: Beat schedules `deeplingo.reconcile_content_work_intents`; a Worker executes that task. Its `ContentWorkDispatcher.reconcile_due()` calls `dispatch()` then `dispatcher._publish(intent)`. The adapter uses `task.apply_async(args=[intent UUID])` with its bounded connection. An actor guard `mode == 'beat'` at this interception point can never observe the normal Worker publication. The controller therefore waited420s for a marker the intended actor could not emit.

The inherited smoke adapter did separately fail the real Worker due publish at12:43:30.533373+07, after persisted due12:43:28.680516+07. That intent eventually completed epoch2. Preserve these partial observations; they neither validate the wrong marker nor count as a completed corrected F11 gate.

## D. Actual event ownership

Publication is owned by whichever process invokes the dispatcher: API admission, Worker transcript handoff or Worker reconciler. Beat owns scheduled task enqueue, NOT the Content intent dispatch body. Worker `_failure()` invokes the failure RPC; it does not directly enqueue a retry. Worker reconciler performs lease recovery and dispatches due intents. PostgreSQL rows/constraints/claims remain authority, regardless of publisher PID.

## E. Event-ownership map

| Event | Owner process | Authority | Observable signal |
|---|---|---|---|
| Admission publication | FastAPI | Committed admission/intent | Publication attempt/receipt plus intent snapshot |
| Reconciler publication | Worker running reconciler | Persisted pending/dispatched intent | Dispatcher attempt/receipt + dispatch metadata |
| Retry-due publication | Worker running reconciler | Persisted retry/dispatch schedule; DB claim guard | RETRY_DUE_OBSERVED, failed/succeeded publication, row/epoch |
| Worker claim | Prefork child | claim_leased_content_work transaction | Actual claim/lease journal + token fingerprint/epoch snapshot |
| Worker execution | Owning prefork child | Current fenced claim | External-start window + product/terminal DB state |
| Lease recovery | Worker running reconciler | recover_expired_content_work DB clock/RPC | Recovery count + persisted state/epoch |
| Beat scheduler tick | Separate Beat | Scheduler configuration only, not business truth | Reconciler enqueue receipt; never a Content-publication assertion |
| Retry scheduling | Worker invokes failure RPC | PostgreSQL next_retry_at/epoch/budget | retry_scheduled result + persisted failure snapshot |
| Materialization CAS | FastAPI request/application | Transactional CAS canonical winner | PERSISTED/REUSED + persisted payload/hash |

New F11 semantic events use the unchanged C3 envelope: run_id/scenario_id/intent_uuid/generation/component/pid/ppid/timestamp; `stage` stays in `observations.stage` rather than adding an incompatible top-level journal field.

## F. Old marker behavior

Offline negative test observes the first failure from Worker and waits for the same failure from Beat: deterministic virtual-clock timeout, structured diagnostic dump. The equivalent semantic intent event is present. No production change makes the old assumption true.

## G. Corrected semantic marker design

[Semantic helper](../../../scripts/phase2_semantics_v6b2fh.py) matches `(run_id, F11, intent UUID, generation, stage)`, not PID or log line. Events: FAULT_ARMED/TRIGGERED/RELEASED, RETRY_DUE_OBSERVED and INTENT_PUBLICATION_ATTEMPTED/FAILED/SUCCEEDED. Component is ownership evidence and independently asserted to be Worker; it is not the synchronization key. Scope is exact manifest Video/stage/epoch. Same journal lock prevents reading an in-flight append as torn; genuinely torn records fail closed.

## H. PostgreSQL synchronization predicates

Controller first reads persisted future retry and epoch1, then arms. It requires both an injected semantic failure AND a fresh persisted row retaining id/video/stage/generation/claim_epoch/next_retry_at. Pending/dispatched durability and dispatch backoff are checked. Final ready/terminal DB snapshot and epoch2 are required; a success log alone is insufficient.

Clock precision: current production `VideoWorkIntentRepository.due()` uses application UTC against persisted `next_dispatch_at`; claim RPC checks actual PostgreSQL retry eligibility. Harness deliberately labels that clock **scanner_clock**, NOT DB clock. No new clock RPC or schema change was invented. Offline fake DB has its own deterministic clock and claim-due guard. Future hosted proof must preserve DB-owned claim eligibility and reject clock-skew/changed-snapshot results; logs never confer claim authority.

## I. Corrected F11 orchestration

Actual transient failure → persisted future retry/epoch1 → controller ARM → actual Worker reconciler eligible publication → wrapper prevents delegate/broker delivery and records TRIGGER/FAILED → controller verifies unchanged durable schedule/identity/budget → RELEASE → later reconciler dispatch after persisted backoff → actual receipt → Worker claims/executes → same generation/UUID, epoch2, completed business state.

Install the new wrapper **after** inherited smoke adapters; only the exact F11 transcript fixture bypasses the old one-shot broker-failure adapter. Other adapters remain. This avoids two faults masking one another. Fault stays blocked until explicit controller release, enabling a stable DB snapshot even with prefork concurrency2. Release survives reopening the C3 journal; no shared Redis outage, enqueue or DB repair. On interruption, do not automatically release: reconcile checkpoint with DB first.

## J. F11 offline proof

[Tests](../../../test/test_v6b2fh_semantic_resume.py) execute real `process_prepared_video_v3.run()`, classification/failure orchestration and `reconcile_content_work_intents.run()`/dispatcher code, with injected file-backed durable fake DB and fake transport. Network connect is blocked. Before due: scanned0. At due: scanned1/dispatched0/delivery0; same persisted UUID/gen/epoch1/next_retry_at. Reopen DB/journal, release, honor stored dispatch backoff: automatic scanned1/dispatched1. Actual task body then completes epoch2 under the fake persistence port.

All twelve required F11 invariants are asserted across these transitions: same identity/gen, persisted future retry, eligibility, Worker publication owner, prevented first delivery, retained logical work, unchanged execution budget, automatic later publication, claim/execution continuation, no manual enqueue, no business repair.

This is an **offline orchestration proof**, NOT real hosted PostgreSQL/Redis delivery, prefork process death or live F11 PASS. File reopening is not claimed as real process death. Existing C3 real subprocess/journal/controller interruption tests cover that infrastructure boundary separately. Actor-composition test exercises the actual actor setup with an inherited failing publisher stub and proves F11 intercepts the real delegate without the older adapter intercepting first.

## K. Negative old-marker regression

`test_old_beat_marker_times_out_while_worker_semantic_marker_is_present`: Beat-specific failure predicate times out; semantic failure exists from Worker, with persisted retry diagnostics. Permanent regression, not an AST-only assertion.

## L. Audit of other process-coupled waits

| Wait | Finding/action |
|---|---|
| API /health | Readiness only; bounded45s, no business-authority claim |
| Worker stats/PID/queue | Topology/resource ownership check, not logical work identity; bounded45s |
| Owned process stops / F08 exit | Poll durable lifecycle receipt via bounded diagnostic wait, then bounded monitor reap |
| F08 ack-held/release-ack | Intent-scoped fault timing; deliberately retained, not business synchronization; bounded15/25s |
| F08 republish count | Tightened to DISTINCT transport receipt IDs for exact intent, not duplicate log-line count |
| Future retry / ready / terminal | Persisted row predicates; bounded420s, periodic safe state snapshots |
| F11 Beat marker | Removed; semantic failure plus durable-row predicate |
| Terminal exclusion cycles | Actual completed reconciler task receipts plus unchanged terminal rows; no Beat-log inference |
| F16 death window | Requires persisted running epoch2 and matching intent event; actual PID used only for validated owned kill |
| C4 duplicate after recovery | Added wait for exact new receipt's executed not_claimed result, then canonical epoch/readiness check |
| Outer WSL/controller lifecycle | Controller2400s / outer2460s; structured timeout/checkpoint diagnostics; bounded reader joins; only owned launcher may terminate |

`wait_for` records WAIT_STARTED, periodic WAIT_OBSERVATION and WAIT_TIMEOUT/WAIT_PREDICATE_FAILED with expected predicate, timeout, safe last intent/retry/queue/process state and recent semantic events. Diagnostics that fail record exception TYPE, not raw sensitive error. Bounded polling does not invent a total timeout for vendor I/O; existing network/SLO debt remains operations scope.

## M. Additional harness defects found

1. Inherited F11 fault could intercept before the new wrapper: now only that fixture routes past the legacy adapter.
2. C4 could stop before duplicate execution receipt: explicit receipt-qualified wait added.
3. Legacy death_window event omitted intent/generation/stage: test-side relay enriches from actual persisted row before C3 relay; predicate checks row and event.
4. A during-execution retry kill was labeled F03/F04 together. Removed F03 from that mark: **F03 must have a distinct immediate-after-claim window**, not fabricated by relabeling F04/F16.
5. Timeout lacked a final structured dump; outer launcher wait/join was unbounded. Corrected without replacing C3 runtime.
6. Prior source hashing includes platform-specific relative paths. Windows offline validation falsely reports bundle drift against a Linux hash; use the original Linux runtime, where exact original bundle equality passes. Do not normalize/rewrite historical hashes to force equality.

## N. Production code changes

**NONE.** Offline index verifies original Linux production/qualified-runtime aggregate against saved private manifest. No app/, SQL/migration, grants/RLS, provider/model/prompt, dependency, client, retry policy, topology or domain change. Preexisting dirty worktree preserved.

## O. Harness changes

Surgical edits in `scripts/certify_phase2_v6b2f.py`; added semantic helper and offline index generator; added13 offline tests; updated one old over-broad source assertion. New runbook/index records only. No replacement framework, supervisor, task queue, outbox or6B-2G.

## P. Durable journal compatibility

Original manifest/checkpoints/append-only JSONL and owned-resource model unchanged. Stage nested in existing observations. New fault state is derived from durable scoped ARM/TRIGGER/RELEASE events, shared lock and exact logical identity; survives object/controller restoration and refuses torn state. Existing C3 real interruption tests pass. No old token/credential exported.

## Q. Resume compatibility

Old fixtures were cleaned: use a NEW manifest-owned run/learner/videos, not the old UUIDs or claimed handles. Link old proof by immutable run/scenario/artifact/hash, and new proof by its own harness/source hash. [Offline generator/index](phase2-h-resume-plan-v6b2fh.json) validates old source bundle, all prior PASS checkpoints, cleanup audit and exact retained artifacts before selecting missing gates.

This task prepares the plan; it does **not** launch or authorize a selected-group controller. The original all-gates `outer` command is NOT a targeted resume command and must not be run. On future authorization, use only the listed groups with new provenance and a cross-run final audit, never compare old harness aggregate to the corrected aggregate as though unchanged. F03 requires a separate claim-boundary fault hook; keep that gate unclosed until its own actual proof. Existing during-execution hook must not stand in for it.

## R. Evidence retained from previous Phase 2 run

Exact per-scenario table below; machine-readable45-item index links original artifact/round/reason. Previous cleanup does not invalidate captured committed snapshots. F01/F02/F07/F08/F09/F10/S01/S02/S03/S05 have both completed journal checkpoints and redacted persistence/receipt evidence. Historical equivalents retain their original rounds, not a claim of fresh execution.

| Scenario | Classification | Exact evidence/dependency |
|---|---|---|
| F01 | PASS — evidence retained | original gates.F01 + RECOVERY_VERIFIED |
| F02 | PASS — evidence retained | original gates.F02 + bounded actual refused-connect |
| F03 | NOT RUN | separate immediate-after-claim proof required |
| F04 | NOT RUN | processing/execution death group not reached |
| F05 | NOT RUN | fresh both-stage obsolete-owner success deny + business hashes |
| F06 | NOT RUN | fresh obsolete-owner failure deny + business hashes |
| F07 | PASS — evidence retained | original gates.F07; distinct deliveries, epoch1, one occurrence |
| F08 | PASS — evidence retained | original gates.F08; API exit86, lost ACK, four receipts/one claim |
| F09 | PASS — evidence retained | original gates.F09; durable transient same generation |
| F10 | PASS — evidence retained | original gates.F10; future retry/all-service restart |
| F11 | INVALIDATED BY HARNESS BUG | incorrect expected marker/checkpoint ONLY; targeted rerun needed |
| F12 | PASS — evidence retained | Phase1 remaining-b205-independent-audit.json;4/3, seven kills, two cycles; typed2E exhaustion |
| F13 | NOT RUN | fresh permanent failure group |
| F14 | NOT RUN | fresh unknown failure group |
| F15 | PARTIAL | Phase1 hang/healthy retained; new poison/healthy group absent |
| F16 | NOT RUN | due retry claim/death/lease/replacement combined group |
| F17 | PASS — evidence retained | content-retry-remaining-live-v6b2er.json + retry-evidence-audit-v6b2er.json; cap49 concurrent202/503/max50/loser0 |
| F18 | PASS — evidence retained | same2E-R proof; terminal frees capacity/new accepted admission |
| F19 | PASS — evidence retained | activity-materialization-live-core-v6b2d.json + supplement; X/Y race |
| F20 | PASS — evidence retained | sameA09 after: committed payload/exit72/fresh HTTP reuse |
| F21 | PASS — evidence retained | sameA09 before: exit71/no canonical winner/retry persists |
| F22 | PASS — evidence retained | sameA09 after: exit72/canonical survives/retry reuses |
| F23 | PASS — evidence retained |2E-R proof + audit; owner new UUID/gen/failed history unchanged, nonowner denied |
| F24 | PARTIAL | A09 hosted role/immutability and saved catalog retained; work-field attacks absent |
| S01 | PASS — evidence retained | original gates.S01; pending API restart |
| S02 | PASS — evidence retained | original gates.S02; queued Work/restart |
| S03 | PASS — evidence retained | original gates.S03; future retry Beat restart |
| S04 | NOT RUN | claimed execution death/recovery |
| S05 | PASS — evidence retained | original gates.S05; all-service durable pending restart |
| C1 | PASS — evidence retained | original F01/F02 failure then Worker execution |
| C2 | PASS — evidence retained | original F09/F10/S03 failure/scheduled retry/restart |
| C3 | NOT RUN | F16/S04 retry death/recovery/budget |
| C4 | PARTIAL | ordinary F07 duplicate exists, not duplicate AFTER recovery + fencing |
| C5 | PASS — evidence retained | Phase1 seven actual kills + healthy-after-kills under unchanged prefork |
| C6 | PASS — evidence retained | A09 actual committed response-loss + fresh HTTP retry |

Historical equivalence: cap and CAS are unchanged PostgreSQL/API paths outside pool execution; current bundle equality and original RPC hash records support reuse. Phase1 F12/C5 already used identical qualified Linux/prefork. A09 core is scoped PASS and supplement separately PASS: neither is omitted to overstate it.

## S. Evidence invalidated

Only the F11 expected Beat-origin marker / intended checkpoint. Earlier PASS checkpoints, prior baseline closures, actual older Worker due-failure/epoch2 observations, and cleanup are preserved. No global invalidation and no promotion of partial evidence to completed hosted gate.

## T. Remaining F01–F24 gates

**F11, F13, F14, F15, F03, F04, F16, F05, F06, F24**. No F01/F02/F07–F10/F12/F17–F23 rerun merely because overall run stopped. Preparation-transient setup is needed for later obsolete preparation-claim replay; it is a dependency, not a repeat of an earlier PASS gate.

## U. Remaining S01–S05 gates

**S04 only**. S01/S02/S03/S05 retained.

## V. Remaining C1–C6 gates

**C3 and C4 only**. C1/C2/C5/C6 retained exact combined interactions, not newly simulated.

## W. I1–I10 readiness

| Invariant | Classification | Evidence / pending dependency |
|---|---|---|
| I1 | PASS — evidence retained | F01/F02/S05 accepted durable work |
| I2 | PARTIAL | F03/F04/F16/S04 combined recovery missing |
| I3 | PARTIAL | fresh F05/F06 business-table fence missing |
| I4 | PARTIAL | F12 retained; finite budget during F16 still missing |
| I5 | PARTIAL | F12 retained; fresh F13/F14 terminal checks missing |
| I6 | PASS — evidence retained | F23 new gen/immutable failed history |
| I7 | PASS — evidence retained | F07/F08 no canonical duplicate |
| I8 | PASS — evidence retained | F19–F22 canonical CAS winner |
| I9 | PARTIAL | CAS role baseline exists; work-field F24 attacks missing |
| I10 | PARTIAL | S01/S02/S03/S05 normal recovery; S04 missing |

Final audit must re-evaluate ALL ten against referenced old/new snapshots, before cleanup. This is not authorization to rerun successful scenarios or current full invariant PASS.

## X. Hosted resume order

1. Separate explicit owner authorization ONLY development `sqlcckgdfxyrepqawahn` + corresponding broker/qualified Linux; fresh source/schema-hash/topology/quiescence/ownership preflight, no DDL.
2. F11 corrected gate: future retry/ARM/Worker TRIGGER/fresh DB unchanged budget snapshot/RELEASE/automatic completion.
3. F13/F14/F15 permanent/unknown/healthy plus preparation-transient dependency; terminal exclusion cycles.
4. F03 distinct immediate-after-claim fault, actual owned child death/natural recovery; no relabeling.
5. F04/F16/S04 processing/retry-execution child death/lease/token/epoch/budget → C3.
6. F05/F06 both-stage actual obsolete-claim success/failure denials with all business hashes; post-recovery duplicate executes and returns not_claimed → C4. Report exact replay actor; do not call controller RPC replay a paused original process resuming.
7. F24 actual hosted anon/auth work state/gen/retry/failure/lease/token/epoch/RPC attacks; retain unchanged CAS component.
8. Cross-run persistence and F/S/C/I matrix audit → owned cleanup/independent residue/fingerprint check → focused/full regressions. Final closure only if all requirements pass.

Each fault group uses its own checkpoint and clear owned transport/terminal state before the next. If a correctness violation occurs: stop, preserve evidence, cleanup safely, no production hot-fix. If controller exits: authoritative row plus durable checkpoint determines continuation/cleanup; never automatically rerun the full matrix.

## Y. Cleanup plan

New manifest tracks exact learner/video/intent/occurrence/nonce/receipt/process identities before mutations. Before deletion capture all intent generations/epochs/retries/recovery/failure metadata and canonical business hashes. Stop only owned Beat/API/Worker; revoke temporary sessions before Auth deletion. Delete only owned learner associations/video/occurrences and unused fixture-nonce Concept after reference checks. Keep shared content. Remove only exact manifest-owned queued/unacked receipts, no shared purge. Independently verify DB/Auth/queued/reserved/unacked/retry-due/process residue0 and shared full-row fingerprints unchanged. Current task created no hosted fixture or hosted service; test temp files are isolated local pytest state.

## Z. Focused tests

Final Linux offline focused suite: **168 passed, 0 skipped, 3 warnings**, exit0. Covers corrected F11/actual owner/negative old-marker/foreign scope/failed-due validation/reopen/torn journal/actor adapter composition, C3 journal/checkpoint/controller interruption/resume, fork/client lifecycle, retry/reconciler and existing certification suites. Exact final runtime/counts recorded separately. Exploratory Windows test run encountered denied shared pytest temp directory and an old over-broad source assertion; neither represented hosted failure. Linux verified final implementation after surgical test correction. Earlier counts are not final totals.

## AA. Full regression

Final offline full backend: **1398 passed, 6 skipped, 18 warnings**, exit0. Six unchanged opt-in live semantic-provider tests (3 each line26/58) skipped; no newly introduced skip. Existing Pydantic/multipart/gotrue/anyio/FastAPI deprecations. No production behavior changed; full suite run for confidence. Hosted F11 remains pending despite green offline tests.

## AB. B2-01 status

**B2-01 = CLOSED** — unchanged development baseline.

## AC. B2-02 status

**B2-02 = CLOSED** — unchanged development baseline.

## AD. A09 status

**A09 = CLOSED** — unchanged development baseline.

## AE. B2-04 status

**B2-04 = CLOSED** — unchanged development baseline.

## AF. B2-05 status

**B2-05 = CLOSED** — unchanged qualified Linux/prefork baseline.

## AG. ADR-013 status

**ADR-013 = ACCEPTED** — no topology invalidation; Windows threads remain NOT RELIABILITY QUALIFIED.

## AH. 6B-2F status

**6B-2F = BLOCKED pending hosted resume**. Offline corrective subtask complete; hosted Phase2 not executed this task.

## AI. Async Reliability status

**Async Reliability = NOT COMPLETE**. No production/staging/scale certification implied.

## AJ. Recommended next action

**Request authorization to run only remaining Phase 2 gates; preserve retained PASS evidence.** Do not run hosted qualification automatically, start a roadmap review, create6B-2G or begin any other phase.

Verification artifacts: [45-scenario index/resume plan](phase2-h-resume-plan-v6b2fh.json), [fresh regression record](phase2-h-regression-v6b2fh.json). Offline-only reproduction: run `scripts.plan_phase2_resume_v6b2fh --local-only` and the recorded pytest commands using the existing qualified Linux environment. No hosted smoke/outer command is part of that reproduction.

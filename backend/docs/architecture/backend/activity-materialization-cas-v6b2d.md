# 6B-2D — Activity Materialization CAS / A09

2026-10-01. **PASS on authorized development sqlcckgdfxyrepqawahn. A09 CLOSED.**
B2-01 and B2-02 remain CLOSED. The owner-authorized migration and hosted
PostgreSQL/HTTP/process/security/Practice/Review proofs are complete; fixture
cleanup and fresh focused/full regression passed. No deployment to another
environment is implied. No frontend, queue, Celery/outbox/lease/fencing or
retry-policy change. See the [dated A–AK live report](activity-materialization-live-report-v6b2d.md).
Sections below preserve the initial local implementation and pre-authorization
runbook as historical evidence; their pending/NOT RUN statements describe that
earlier phase, not the completed live qualification.

## Reconnaissance and pre-change reproduction

Canonical storage is `v3.session_activities`: existing UUID primary key, ordered
session position, JSONB object prompt default `{}`, nullable object expected
response. Missing means **both** prompt `{}` and expected response SQL NULL.
Review's unique state-version opportunity reserves this same activity UUID;
`review_materializations` stores reservation/lifecycle, not another payload.
Prompt/validation/persistence versions are provenance diagnostics, not new
materialization identities. No normal learner regeneration/admin replacement
workflow was found. Ordinary retry must not rematerialize a historical activity.

| Flow/writer | Observed path and behavior before patch |
|---|---|
| Generic planner/session assembly | Inserts planned, empty activities through `SessionActivityRepository.create_many`; no payload generation. |
| Video Practice | `VideoLearningSessionService.next_activity` -> generation -> validation -> persistence -> execution. Current video CLOZE is deterministic; no MCQ modality added to this flow. |
| Review | Unique opportunity reservation RPC -> generation/validation -> shared persistence -> mark active -> execution. Supported MCQ/CLOZE are AI-backed where existing mapping permits; other enabled mappings reuse existing deterministic generators. |
| Foundation persist HTTP | CurrentUser -> existing server validation of proposed generated activity -> shared persistence -> safe proof projection. Broad foundation DTO A13 is existing debt, not expanded/retired here. |
| Canonical payload UPDATE | Sole production payload updater was `SessionActivityRepository.update_materialized_payload`, called by `ActivityPersistenceService.persist`: SELECT/compare then unconditional UPDATE by ID. |
| SQL insert paths | Review reservation and video session admission insert empty activity rows. No other canonical-payload UPDATE or overwrite UPSERT found in app/migrations. |
| Other consumers/tools | Generation/validation/execution and assessment read activities; repository status updates don't change payload. Smoke scripts inspect/clean fixture rows, not alternate production materialization writers. |

The pre-patch threaded regression failed on the actual old persistence service:
two validated MCQ candidates simultaneously took absent snapshots. X returned
`What does putting it off mean here?`; Y returned
`What does putting it off mean in this sentence?`. Both responses retained their
own candidate. This is an application/fake-repository reproduction of the exact
read-before-unconditional-write race, **not** pre/post-patch PostgreSQL proof.

SQL recon also corrected an initial concern: old `mark_review_materialization_failed`
already preserves ACTIVE. The uncovered gap is canonical commit *before* activation,
plus retry of a non-active reservation whose payload has already committed.

## Selected implementation and trusted contract

Final-write conditional UPDATE in one narrow invoker RPC, then canonical readback.
No new table, generic lock, generation reservation/state or version column. Provider
calls/validation happen outside transactions. Duplicate provider calls are allowed;
single durable payload does not mean exactly-once generation/delivery.

`materialize_session_activity_if_absent` authorizes the activity -> session ->
user chain, validates JSON object shape, and binds first-write provenance/type to
persisted LearningObject/Concept/segment and session language. It installs only
when both payloads are absent and status is planned/active. PostgreSQL's row lock
and predicate recheck elect the first valid write; a following READ COMMITTED
statement returns the existing winner. The RPC does not generate/grade/map skills,
produce Evidence, transition FSRS, or accept client learner-state authority.
READ COMMITTED is a live preflight assumption; other isolation serialization errors
fail closed, not a license to return candidate Y. No provider call in the transaction.

The repository returns `(canonical SessionActivity, installed: bool)` through
`ActivityMaterializationPort`, using an explicit v3 RPC schema and strict receipt
parsing. The old unconditional payload updater is removed. Winner is PERSISTED;
loser/cache hit is REUSED even if its validated candidate differs. Both contain
the canonical prompt **and canonical expected response**, not candidate fields.
Canonical identity/source/expected-response and existing execution checks must
pass; malformed/partial historical rows fail closed without overwrite/regeneration.
Existing version diagnostics are preserved and read from the winning payload.
No policy weights, confidence bounds, strict AI schemas, prompt versions,
leakage/injection protections, assessment or completion semantics changed.

`session_activity_materialization_immutable` rejects changes to either persisted
payload or bound identity/provenance after either payload exists, including direct
SQL updates by a service role. Same values and status-only updates are allowed.
DELETE remains available for authorized learner-fixture cleanup. No historical
rewrite/backfill. No normal bypass or explicit regeneration endpoint is introduced.
Deleting a bound Concept/LearningObject or detaching review provenance while an
activity survives will fail rather than silently detach canonical context; any
future privileged repair needs its own policy/authorization. Delete fixture
sessions/activities before their fixture ReviewStates/content when appropriate.

Practice failures read a fresh row and use owned execution delivery only if a
durable active payload exists. Review checks committed payloads before generating,
validates delivery, then heals activation. Its error path attempts the same
reconciliation before marking failure. The replacement failure RPC briefly locks
activity then reservation: no failed status/failure metadata overwrite if canonical
payload exists or reservation is ACTIVE. Existing reserve/activate APIs unchanged.
No TTL, stranded generating state, second content/assessment subsystem or queue.

Minimal safe logs record cache hit and CAS won/lost with activity UUID only;
existing Practice generation-failure logs retain phase/error class, not answers.
The HTTP URLs, body shapes, allowed activity types, hidden-answer projection and
response enums remain; internal losing CAS becomes successful REUSED, not 409.
No Flutter/React production changes. Clients need no CAS/provider/expected answers.

## Prepared migration and deployment boundary

File: `supabase/migrations/20261001090000_activity_materialization_cas_v6b2d.sql`

SHA256: `f46671dcfc680399d0b4dc249839e9d2de83431e530624ec0bd2658d0a10ae04`

**NOT APPLIED.** Supabase CLI is unavailable in this workspace; no installation
was attempted. Timestamp filename follows the existing forward-only convention.
Adds two functions/one trigger, replaces existing Review mark-failed function;
transactional DDL, no data rewrite/new columns/index. Existing UUID PK is sufficient.
Functions are invoker, empty controlled search_path, qualified relations; EXECUTE
revoked from PUBLIC/anon/authenticated, granted only to service_role. Existing
5L-1 RLS and pedagogical table write restrictions stay unchanged. These properties
are source-reviewed/static-tested, **not yet verified in a running database**.
Skill guidance reinforced short transactions and explicit invoker/narrow grants;
project governance/authorization take precedence. No new ADR: accepted canonical
data-authority rules already require immutable/CAS materialization.

Deployment order after authorization: pause/drain only in-flight synchronous
materialization requests (not Redis/Celery); verify preflight/history/SHA; apply
exact migration to explicitly authorized development; check schema/functions/
grants/RLS/historical fingerprint; start CAS-aware backend and run gates. Do not
run this backend against a schema missing the RPC, and do not leave old unconditional
writers serving requests during cutover. Trigger prevents their overwrite but
cannot make old binaries return the winner. No silent old-writer fallback.
If assumption/apply fails, stop/report; do not edit deployed migration to pass.
Do not drop trigger or reinstate the old updater as rollback. A forward fix needs
owner authorization; preserve canonical rows and closed Content reliability debt.

## Fresh local verification

Before patch: concurrency regression FAILED on differing X/Y response prompts.
After patch: `test/test_v6b2d_activity_materialization_cas.py`: **16 tests** covering
simultaneous X/Y (different correct-option sets), same outputs, deterministic
WATCH/NOTICE/DICTATION, CLOZE, loser readback, before/after-CAS failure, lost receipt,
malformed canonical row, strict RPC receipt, prepared SQL, actual Review pipeline
receipt/failure recovery, actual deterministic Practice next/cache pipeline and
live harness authorization guard. Thread tests use atomic fakes, not SQL locks.
MCQ/CLOZE race cases generate twice through a fixture provider (**2 calls**);
deterministic cases use **0 LLM calls**. Practice first/reuse has one generation,
zero provider calls and one persistence; Review receipt-loss/retry has one fixture
provider call and one persistence. No live AI quota or credentials required.

Focused command (10 files):

```powershell
venv/Scripts/python.exe -m pytest test/test_v6b2d_activity_materialization_cas.py test/test_v3_activity_generation.py test/test_v3_review_activity_materialization.py test/test_v6a7_video_learning_session.py test/test_v6a7b_video_cloze.py test/test_v3_sentence_build_foundation.py test/test_v3_text_to_meaning_foundation.py test/test_v6b1b_legacy_authority.py test/test_v3_deterministic_assessment.py test/test_v3_semantic_assessment.py -q
```

**347 passed, 16 warnings.** Full `venv/Scripts/python.exe -m pytest test -q`:
**1253 passed, 6 skipped, 16 warnings**. Existing six parametrized live-provider
cases in `test_live_semantic_provider.py` remain skipped because
`RUN_LIVE_SEMANTIC_PROVIDER != 1`; no added skip. Warnings: existing Pydantic class config, gotrue package,
FastAPI on_event; pytest-asyncio separately warns about unset fixture loop scope.
Harness help and absent-authorization guard tested; no manifest/network accessed
without the flag. Python syntax parsed in tests. No hosted SQL execution/DDL proof,
real HTTP race/process-death or migration success claimed. No frontend gates run
because no frontend production change. Last full results must be re-run after live.
Final document link check: 50 local references checked, zero missing. Task-owned
files have zero trailing-whitespace lines. Repository-wide `git diff --check`
reports pre-existing whitespace/CRLF issues in unrelated tracked config/features/
main/legacy mobile files; they were not changed or cleaned by this task.

## Authorization-gated live fixture and proof plan

Only owner may authorize target **development sqlcckgdfxyrepqawahn**. Earlier
6B-2B/2C approvals are not sufficient. No live fixtures or cleanup performed here.

1. Verify exact Supabase connection project and development config separately;
   record offline SHA and migration-not-applied history. Run read-only
   `scripts/preflight_activity_materialization_cas_v6b2d.sql`: required columns,
   constraints/FKs, existing Review function signature, historical payload
   fingerprints/relationship counts, partial-row counts. Resolve mismatches before
   DDL. Confirm 5L-1 security and READ COMMITTED; never replay baseline.
2. Apply reviewed migration only after explicit authorization. Repeat read-only
   preflight and compare historical counts/fingerprint before creating fixtures.
   Verify trigger definition, invoker/search_path, role privileges and RLS.
3. Create a temporary authenticated learner/profile and exclusively manifest-owned
   sessions/activities. Reuse a qualified trusted English LearningObject/Concept
   read-only, or use separately authorized exclusively tagged content fixtures.
   No shared global content mutation/deletion. Record every UUID/nonce before
   mutation and reconcile unknown setup outcomes by exact IDs. For central CAS,
   four empty activities with goal `{fixture_round: '6B-2D', fixture_nonce: UUID}`:
   different, same, before, after. Use existing generators + validator to produce
   valid generated candidate JSON X/Y; X/Y must also differ in prompt/expected
   answer for the different case. No arbitrary prose scraping/provider weakening.
4. Store private manifest OUTSIDE source: `authorized_round`, `project_ref`,
   UUID `nonce`, `user_id`, disposable JWT `token`, and `cases` with four labels;
   each has `activity_id`, complete generated_activity-shaped `x`/`y`. The same
   case uses identical X/Y. Before/after use valid distinguishable alternatives.
   Never print or publish manifest/full hidden payloads. Manifest preparation
   itself requires authorization; harness does not create accounts or content.
5. Run guarded `scripts/smoke_activity_materialization_cas_v6b2d.py` with
   `--authorized-development-6b2d --manifest <private-path> --output <new-redacted-path>`.
   It verifies JWT principal, scope/nonces, emptiness and existing canonical
   validation, starts **two independent real loopback FastAPI processes** for
   both absent snapshots, gates their repository CAS calls, and checks HTTP
   PERSISTED/REUSED + equal safe execute projections + canonical storage pairs.
   Death code 71 is before CAS; 72 is after RPC commit but before HTTP receipt.
   Parent proves transport loss, process exit, DB absence/presence and a new API
   process retry; after-CAS candidate Y cannot replace X. Provider calls in this
   central persistence proof are 0; validated proposals are controlled fixtures.
   Production hooks are unchanged; only test-process dependency overrides inject
   the gate/death. Harness tests/help are local qualification only, NOT live proof.
6. Supplementary live gates remain mandatory: authenticated User B/wrong resource
   and authority overrides, anon/authenticated RPC + table write rejection,
   direct service-role payload/expected/identity overwrite rejection and same-value/
   status-only allowed operations; actual video Practice next/cache/retry through
   deterministic CLOZE and actual Review MCQ mapped materialize/retry/cache;
   failed concurrent generator vs committed winner and pending-activation recovery.
   Supply controlled fixture provider in process composition only if needed. No
   real external LLM needed. Existing generation/validation and owner policy apply.
7. Before cleanup persist redacted audit: activity/session/reservation IDs and
   Review state/version, X/Y hashes, winner prompt/expected hash pair, row count,
   request statuses/CAS winner/loser, generation/provider counts, crash exit codes,
   unchanged learner pedagogical relationships. No full answer or JWT. Central
   harness covers core HTTP/process gates only and explicitly says supplementary
   gates remain; never use its core-pass verdict alone to close A09.
8. Optional harness `--cleanup` deletes only manifest-owned sessions (activity/
   reservation cascade), only after successful persisted audit, matching nonce
   and no unexpected activity/Attempt. Verifies zero session/activity residue;
   never deletes shared content. On failed/incomplete gate it retains fixtures
   for inspection. Remove any remaining exclusively fixture learner ReviewStates/
   preferences/profile/Auth only after activity cleanup, verifying manifest IDs;
   this supplementary cleanup is not automated/claimed by the core harness.
   Stop only task-started processes. Preserve Content work intents/queues unchanged.
9. Re-run focused/full backend, verify cleanup and record dated exact evidence.
   Close A09 only when all real PostgreSQL, HTTP/process/retry, integration,
   security and regression gates pass. Until then **BLOCKED AT LIVE GATE**.

## Task-owned file inventory and remaining debt

Created: materialization port; the prepared migration; new 16-case test module;
guarded HTTP/process harness; read-only SQL preflight; this report/runbook.
Modified production: `activity_persistence.py`, `activity_execution.py`,
`review_activity_materialization.py`, `video_learning_session.py`,
`repositories/v3/session_activities.py`. Modified tests:
`test_v3_activity_generation.py`, `test_v3_review_activity_materialization.py`,
`test_v6a7b_video_cloze.py`. Updated canonical ASYNC_RELIABILITY, DATA_AUTHORITY,
BACKEND_BOUNDARIES and AUDIT_6B0. Existing dirty/untracked work preserved.

B2-01 CLOSED, B2-02 CLOSED; A09 CLOSED on the dated authorized development
qualification linked above (the original local checkpoint left A09 OPEN).
B2-03 broader synchronous content concurrency, B2-04 poison/retry policy,
B2-05 combined release qualification, B2-06 legacy invocation and B2-07 capacity/
backpressure remain separately scoped. Recommended next task after A09 closure:
**6B-2E — Retry / Poison / Queue / Backpressure**. Not started or authorized here.

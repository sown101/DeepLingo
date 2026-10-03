# 6B-2D — Authorized hosted development live qualification

2026-10-01. Target only `sqlcckgdfxyrepqawahn`; owner's explicit authorization
covered the exact reviewed migration and disposable learner fixtures. No other
project, shared-content mutation, queue operation or 6B-2E implementation.

## A. Verdict

**PASS. B2-01 CLOSED; B2-02 CLOSED; A09 CLOSED on authorized development.**
Deployment/qualification elsewhere is not inferred.

## B. Pre-change materialization flow

Owned context read → generate → validate → compare existing payload → unconditional
UPDATE by activity UUID. Practice and Review shared the faulty writer. The original
pre-patch X/Y reproduction is retained in the [implementation record](activity-materialization-cas-v6b2d.md).

## C. A09 root cause

Both callers could observe absence, overwrite each other, and return their own
local candidate rather than the durable winner. Read-before-write was not CAS.

## D. Canonical materialization identity

Existing server-owned `SessionActivity.id`, authorized through its learning session.
Prompt/validation/persistence versions are provenance, not replacement identities.

## E. Selected CAS design

Generation and validation occur outside SQL. Final service-only invoker RPC performs
conditional UPDATE of an absent row; a losing READ COMMITTED statement reads the
winner. No generating state, distributed lock, cost deduplication or second subsystem.

## F. Database enforcement

Reviewed RPC and immutable trigger deployed. Existing PK, unique session-position,
JSON-object checks, foreign keys and review-provenance constraints remain.
See [preflight](activity-materialization-preflight-v6b2d.json) and
[post-apply verification](activity-materialization-migration-v6b2d.json).

## G. Materialization immutability

Real service-role UPDATE attempts against prompt, expected response/correct option,
session binding, concept binding and embedded provenance each failed `23514`.
Generic UPSERT failed `23514`. Same-value and status-only updates were allowed,
without changing the canonical pair. Trusted fixture deletion for cleanup is not
claimed as impossible; superuser/service credentials are not learner authority.

## H. Winner semantics

Exactly one `persisted` receipt and one durable canonical row for each race.

## I. Loser semantics

`reused`, with authoritative row readback and canonical validation; both HTTP execute
projections were equal. The safe persist receipt intentionally omits hidden answers.
Stored prompt/expected pair matched one validated candidate, not a mixed pair.

## J. Provider-generation behavior

Eight grounded fixture-provider calls produced four X/Y pairs using existing strict
AI generator and validator. Central persist/process gates invoked no provider.
Review crash generated once; restarted Review generated zero times. Another Review
generated once while a competing generator failed and reconciled its winner.
Practice used the existing deterministic generator, zero provider calls. No live
external LLM qualification is claimed or required by this gate.

## K. Practice integration

Actual video `start_or_resume` and `next_activity` against hosted repositories/RPCs.
CLOZE activity `0c29f16e-87d7-44e6-976c-9d0b369a45ef`; subsequent next/reload returned
the same execution. Canonical expected response remained server-owned.

## L. Review integration

Actual mapped CONCEPT_TO_MEANING MCQ reservation/materialization. Activity
`89d5a2a9-5785-4912-b124-f917c639a7e9` committed, actor exited **73** before
`mark_active`. Reservation remained reserved. A new process resumed to ready/active,
with unchanged canonical pair and **0 provider calls**. Competing `mark_failed`
preserved status/metadata/payload (its documented `updated_at` refresh is allowed).
Another actual Review `6cce67c6-e959-44b3-95ad-e220ab170827` reconciled a provider
timeout after a competitor committed; both executions agreed.

## M. Deterministic activity integration

Actual video CLOZE uses the same persistence service/CAS/trigger, not another writer.

## N. Repository/application changes

Previously implemented narrow `ActivityMaterializationPort`; repository CAS;
canonical validator; Practice and Review reconciliation. This continuation changed
only fixture/proof scripts and evidence/docs, not production application source.

## O. API contract

URLs/JSON shapes unchanged. `persisted`/`reused` receipts remain safe projections.
Real auth-server JWT verification + hosted ownership checks: anonymous execute/
persist **401**; User B addressing User A's activity **422**. Existing foundation
transport ignores unknown top-level authority fields; injected user/score/prompt/
expected fields did not alter the canonical row. This does not certify extra-field
rejection for that old transport or close A13.

## P. Security/RLS/grants

New/replaced functions use invoker mode, explicit empty search path and service-role
only EXECUTE (anon/authenticated false). RLS remains enabled; learner grants remain
read-only. Real CAS/table UPDATE permission calls: anon **401/42501**, authenticated
and wrong-owner JWT **403/42501**. Legacy reserve/mark-active/mark-failed RPC calls
were denied **401/403, 42501**. Service path reused the canonical row; wrong-owner
service command failed activity-not-found. Malformed fixture first-write state was
read via actual FastAPI routes with real JWT/DB: execute and persist both **422**,
no overwrite. Extended security routes used TestClient; central crash/concurrency
routes used independent real loopback HTTP processes.

## Q. Backend production changes

Initial implementation touched persistence, execution, Review materialization,
video-learning orchestration and SessionActivity repository; no new changes to those
files during live qualification. Exact migration deployed without alteration.

## R. Frontend changes

None. Flutter/React gates not required or newly claimed.

## S. Database migration

Source: `20261001090000_activity_materialization_cas_v6b2d.sql`.
SHA256 **f46671dcfc680399d0b4dc249839e9d2de83431e530624ec0bd2658d0a10ae04**.
Hosted history: **20261001033203 / activity_materialization_cas_v6b2d**.
Direct hosted statement SHA256 matched the source exactly; no hot-fix/rewrite.
Development config/ref, unapplied state, prerequisites 2B **20260930023920** and
2C **20260930045104**, schema/ACL/RLS/READ COMMITTED and no mixed old writers were
verified before apply. No other local pending migration wrote these columns.
Historical eight-row payload fingerprint before/after migration/cleanup stayed
**ece1a371258f17a79cfc59533be45eee**. Nothing regenerated historical materializations.

## T. Files created

Live fixture/integration companion `scripts/run_activity_materialization_live_v6b2d.py`;
this report; eight redacted JSON artifacts linked below. Prior implementation's port,
migration, tests, core harness and preflight inventory remain in the implementation record.

## U. Files modified

Implementation record and four canonical architecture documents (ASYNC_RELIABILITY,
DATA_AUTHORITY, BACKEND_BOUNDARIES, AUDIT_6B0) updated for scoped development closure.
Core production migration source/hash unchanged. Unrelated dirty work preserved.

## V. Focused tests

Fresh after live proof: **393 passed, 16 warnings**. Command:

```text
venv/Scripts/python.exe -m pytest test/test_v6b2d_activity_materialization_cas.py test/test_v3_activity_generation.py test/test_v3_review_activity_materialization.py test/test_v6a7_video_learning_session.py test/test_v6a7b_video_cloze.py test/test_v3_sentence_build_foundation.py test/test_v3_text_to_meaning_foundation.py test/test_v6b1b_legacy_authority.py test/test_v3_deterministic_assessment.py test/test_v3_semantic_assessment.py test/test_v6b2b_content_work_intents.py test/test_v6b2c_content_claims.py -q
```

## W. Full backend regression

Fresh: `venv/Scripts/python.exe -m pytest test -q` → **1253 passed, 6 skipped,
16 warnings**. Six optional external semantic-provider tests remained disabled;
normal tests did not depend on live quota. Existing Pydantic/gotrue/FastAPI
deprecations and unset asyncio fixture-scope warning remain, not hidden failures.
TestClient shutdown also encountered existing legacy Neo4j routing failure; it did
not participate in V3 proofs and was not changed in this scoped task.

## X. Local concurrency proof

Initial 16-case materialization suite covers CAS/loser/immutability/failure contracts
with injected fakes, separately from the real hosted proof below.

## Y. Hosted PostgreSQL concurrency proof

Two independent FastAPI processes, both application snapshots absent, synchronized
at final repository call before real RPC. No database transaction held at barrier
or over provider/generation. Real hosted READ COMMITTED UPDATE chooses winner.

## Z. Concurrent X/Y winner proof

Activity **50af2dda-5a82-4d0d-abbe-cfc63a069633**: X/Y candidate hashes differed;
prompt AND expected-answer hashes differed. Receipts **reused/persisted**, canonical
row count **1**, both execution projections equal. X=X activity
**aaf1fc6e-0803-4dcf-8e2f-5845ed80f8a0** likewise **reused/persisted**, count **1**.
Exact candidate/winner/version hashes: [core audit](activity-materialization-live-core-v6b2d.json).

## AA. Response-loss/retry proof

Real RPC committed X, API process exited before receipt; client encountered transport
loss. New API process retried with distinct valid Y and returned **reused**, canonical
X unchanged. This is real commit-loss/restart, not reconstruction in memory.

## AB. Failure-before-CAS proof

Activity **3b93edb2-a907-4f72-903b-8224b40122d3**: validation completed; actor exited
**71** before RPC, receipt lost; DB still absent. New process retried → **persisted**.
No generating state was stranded.

## AC. Failure-after-CAS proof

Activity **550273f1-d30b-4042-9b5b-ebe2c4a21a6d**: actor exited **72** after real
RPC commit but before HTTP receipt; DB present; new process → **reused**. Review's
separate activation-gap process death/recovery is recorded in L.

## AD. Persistence audit

Saved before deletion: core X/Y/winner hashes and receipts, all fixture activity
IDs/versions, Practice/Review proof and [aggregate audit](activity-materialization-persistence-audit-v6b2d.json).
**8 sessions, 9 activities** (including one deliberately malformed row and one
unmaterialized planned Practice row), **2 ReviewStates, 2 reservations**, **0 Attempts,
0 AssessmentApplications** for fixture principals. No duplicate canonical rows.
Existing Attempt/Assessment/Application/ReviewEvent counts remained **4 each**.

## AE. Cleanup

Only two manifest-owned principals and their learner rows removed, global Auth
logout requested before users deleted; private credential/full-answer journal deleted.
[Cleanup audit](activity-materialization-cleanup-v6b2d.json): all owned counts zero.
[Post-cleanup SQL](activity-materialization-postcleanup-v6b2d.json): Auth residue zero;
historical activities 8 and original fingerprint, pedagogical counts 4 each.
Videos/Concepts/LearningObjects fingerprints match pre-migration; video-transcript
and segment fingerprints match the recorded pre-cleanup snapshot (not falsely
claimed as an earlier pre-migration snapshot). No shared global content modified.
Only task-owned process handles terminated; no external service killed or queue purged.
Deletion of disposable fixture rows/Auth accounts is intentional and not recoverable
from the sanitized audit; reviewed migration remains installed.

## AF. Documentation/ADR changes

Updated current status and deployment scope in the four canonical architecture docs.
No new ADR/policy/provider/modality/reliability architecture introduced. Historical
local and previous-round checkpoints remain identified as historical.
Supabase skills informed invoker/privilege/short-transaction verification; they did
not authorize extra schema mutation or override project governance.

## AG. B2-01 status

**CLOSED**, prior development closure preserved; focused durable-intent suite passed.
No claim of newly rerunning broker/process 2B gates; no dispatch architecture changed.

## AH. B2-02 status

**CLOSED**, prior development closure preserved; focused lease/fencing suite passed.
No lease/reconciler/worker architecture changed or new broker certification claimed.

## AI. A09 status

**CLOSED**: reviewed hosted migration, distinct/same concurrent canonical convergence,
loser readback, immutability, crash/lost receipt, Practice/Review, security, cleanup and
fresh backend regression all passed on the authorized development environment.

## AJ. Remaining 6B-2 debt

B2-03 broader synchronous content concurrency; B2-04 retry/poison; B2-05 combined
release qualification; B2-06 legacy invocation; B2-07 capacity/backpressure remain
separate. A13 broad foundation transport, existing warnings and deployment to other
environments are not closed by A09 qualification. Fixture-script first-run guard
stopped before mutation; later timestamp-only assertion was corrected after exact
SQL inspection and resumed existing reservation, not new migration or regenerated
canonical payload. No contract was weakened to pass.

Final evidence validation: all eight JSON artifacts decoded; **67 local documentation
links checked, 0 broken**. Source migration SHA256 still matches the approved hash.
Private manifest no longer exists and process inspection found no remaining Python
processes. Only task-scoped diff/whitespace verification was used; unrelated preexisting
dirty files were neither overwritten nor cleaned.

## AK. Recommended next task

**6B-2E — Retry / Poison / Queue / Backpressure**. Recommended only; **not started**.

## Redacted evidence index

- [Preflight](activity-materialization-preflight-v6b2d.json)
- [Migration verification](activity-materialization-migration-v6b2d.json)
- [Core HTTP/process races](activity-materialization-live-core-v6b2d.json)
- [Practice/Review/security supplement](activity-materialization-supplement-v6b2d.json)
- [Legacy RPC/principal/malformed HTTP checks](activity-materialization-extended-v6b2d.json)
- [Pre-cleanup persistence audit](activity-materialization-persistence-audit-v6b2d.json)
- [Learner-owned cleanup](activity-materialization-cleanup-v6b2d.json)
- [Post-cleanup historical/global verification](activity-materialization-postcleanup-v6b2d.json)

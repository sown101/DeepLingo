# 6B-1C — Immutable Attempt Submission & Idempotent Reconciliation

Implementation checkpoint: 2026-09-27. Live update: 2026-09-28.
Current development verdict after [6B-1C-R](react-browser-restart-v6b1cr.md): **PASS** for A02, Android 6A-8 and A10. React whole-browser process-death reconciliation passed with a strict-durability transport correction; 6B-0B may be recommended but has not begun. The original implementation and 6B-1C live sections below are dated historical evidence; the linked 6B-1C-R record is authoritative for current A10 status. No other-environment deployment is certified.

## Reconnaissance and debt

Before this round, Attempt UUID was the Assessment receipt but transport identity was missing. Canonical submission read latest history number then inserted under UNIQUE(activity_id,user_id,attempt_number); a retry could create another Attempt or race on the number. The older POST /learner/me/attempts accepted caller numbering and MasteryEvidenceService.create_attempt -> AttemptRepository.upsert_for_user could replace raw input after grading. Flutter Practice guards/receipts and React reducers were memory-only; Review reloading server selection did not reconcile a lost Attempt receipt.

Read-only hosted checks on development learning-app (sqlcckgdfxyrepqawahn) confirmed:
- submission_id column absent; no Attempt trigger; old history uniqueness present;
- Attempts/Assessments/AssessmentApplications each had zero rows at inspection;
- Attempt RLS enabled; authenticated has SELECT only with own-row policy, no anon privileges; service_role owns writes.

At the implementation checkpoint these checks identified deployment prerequisites, not concurrency/history certification. Local Docker daemon was unavailable; no local PostgreSQL/psql was installed. Hosted DDL and fixture mutation were not then authorized. The owner subsequently authorized only sqlcckgdfxyrepqawahn; execution and cleanup are recorded below.

## Decision and alternatives

[ADR-009](../../../../docs/architecture/adr/009-immutable-attempt-submission.md) accepts a client-generated UUID stored on Attempt. The verified learner scopes the key globally within that learner; its first activity/raw response binding is immutable. Another learner cannot discover it, and another owned activity cannot rebind it. Attempt UUID remains the durable receipt. attempt_number stays server history metadata, not client identity.

Rejected: server-issued reservation (extra lifecycle), activity-only uniqueness (prevents deliberate re-attempts), payload-hash identity (merges deliberate identical actions), new idempotency table/lookup API (unnecessary state), timestamps/number/memory locks (not durable/race-safe).

## HTTP and raw-response contract

POST /api/v1/v3/learner/me/session-activities/{id}/attempts requires:
```json
{"submission_id":"<UUID>","raw_response":{"text":"exact original learner input"}}
```
Existing optional timing/client_metadata remain non-authoritative first-write observations. Extra top-level fields remain forbidden. Existing activity-specific raw validation remains; rating/is_correct are now explicitly forbidden authority keys alongside existing score/Evidence/ReviewMode/expected-answer protections.

- Missing/malformed key or raw input: 422 before persistence.
- Missing auth: 401; unavailable/foreign activity: existing safe 404.
- Same verified learner/key/activity/raw JSONB: 200, original Attempt receipt, metadata.created=false.
- New deliberate key: 200, new immutable Attempt, metadata.created=true.
- Same learner/key with different raw input/target: safe 409 submission_conflict; no overwrite.
- DB/invalid-receipt failure: safe 503 attempt_persistence_unavailable; retain original command for reconciliation.

Return still identifies submitted status, attempt_id, submission_id, session_activity_id, server history number, safe activity type and original submitted_at. No provider diagnostics, expected answer or learner-state target is returned. The receipt owner/activity/key is checked before exposure. There is no separate lookup API.

Comparison is PostgreSQL JSONB structural equality: object order irrelevant, strings/arrays exact; equivalent numeric spellings compare equal. No trimming, case-folding, semantic/text grading normalization or payload hash determines identity. Retry changes to device/timing metadata do not rewrite first observations.

## DB writer and migration

[20260927145417 migration](../../../supabase/migrations/20260927145417_immutable_attempt_submission_v6b1c.sql) was created using existing Supabase CLI migration-new (2.117.0), not manually numbered or pushed.

The migration adds nullable submission_id and UNIQUE(user_id,submission_id); legacy NULL rows remain identifiable only by their existing receipts/history. A trigger rejects future INSERT without UUID and every changed UPDATE (including legacy rows). No historical UPDATE/backfill/renumber/delete or Assessment/Event/application link rewrite occurs. Existing history uniqueness remains.

create_or_reconcile_attempt is SECURITY INVOKER with empty search_path; public/anon/authenticated EXECUTE is revoked and service_role EXECUTE granted. It:
1. validates required key/object;
2. verifies authoritative activity -> session -> supplied server-verified user before key lookup;
3. locks the owned activity to serialize max(history_number)+1;
4. inserts with ON CONFLICT DO NOTHING or returns the existing row;
5. compares target/raw response and rejects conflicts without UPDATE.

Activity locking and unique constraints protect distinct-key history allocation and identical/conflicting-key races, including cross-activity key collisions. The function declares lock_timeout=3s and statement_timeout=10s; actual forced-expiry timing enforcement has not been tested. No network/LLM/FSRS work runs inside it. At the implementation checkpoint this was only a proposed DB-protected implementation; the authorized real PostgreSQL race proof is now recorded in the dated live addendum.

The mutable numbered HTTP handler, internal application create_attempt and mutable Attempt repository writers are removed. The old DTO survives only as inert test-fixture shape; no production handler/writer uses it. Existing read methods and grading/application logic remain.

Official references: [Supabase function security/grants](https://supabase.com/docs/guides/database/functions), [PostgreSQL INSERT/ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html). The Supabase and Postgres-best-practices skills shaped the invoker/search_path/grant boundary, uniqueness and short transaction. Supabase changelog security notices were inspected; no CLI/DB upgrade was attempted.

## Client pending-state protocol

The shared Practice/Review adapter in each client uses:
```text
typed answer -> generate UUID -> await local storage acknowledgement -> keyed POST
  unknown receipt -> retain original -> restart/route recovery -> owned execute GET -> same POST
  known receipt   -> retain receipt -> owned execute GET -> same Attempt Assessment
  parsed feedback -> clear pending -> server next determines progression
```

Durable records contain only namespace principal, flow selector, activity/session selector, raw learner response, UUID and optional Attempt UUID. Never persist JWT/password/provider key, execution/hidden answers, feedback score, Evidence, mastery, skill or FSRS. The local namespace is not sent as CurrentUser authority. A pending answer cannot be replaced with a new answer/key; storage denial/corruption fails closed before POST.

Flutter bootstrap injects one required PendingAttemptStore backed by SharedPreferencesAsync into both feature repositories; there is no implicit production memory fallback. UUIDs use Random.secure with UUID v4 bits. Initial same-principal auth restoration retains and validates the envelope; actual logout/account change queues cleanup, fences queued operations and late HTTP/BLoC callbacks. Failed cleanup must succeed before another pending read/write. Physical-file/store reconstruction tests were separate from the then-unverified Android preferences/process-death gate; the dated live addendum now records its actual native-process proof.

At the 2026-09-27 implementation checkpoint React used synchronous acknowledged localStorage and crypto.randomUUID. [6B-1C-R](react-browser-restart-v6b1cr.md) later established that immediate browser process death could outrun localStorage disk persistence, and replaced the pending transport with strict-durability IndexedDB completion before POST. Per-principal AuthProvider cleanup and existing request-scope fencing preserve W01. The shared adapter captures flow context, restores via safe execute GET, skips Attempt POST when receipt is already persisted, and retries Assessment with that receipt. Practice/Review startup and Retry submission use original durable recovery. No local completion increments are introduced; next/server feedback still owns progression.

Storage acknowledgement targets ordinary app/browser restart, not power failure, app-data removal, storage eviction, malicious local edits, or legacy pre-upgrade unkeyed ambiguity. Pending local learner text is transport data; backend still validates ownership/raw input. If server execution has since become unavailable, recovery fails closed and retains the original record rather than inventing an activity or key.

## Assessment / learner / Review interaction

Attempt remains raw input, Assessment remains server judgment, Evidence remains server acceptance; application remains a distinct atomic effects marker. Reconciliation itself creates none of the latter three.

Same Attempt assessment retries preserve authoritative Assessment uniqueness and existing application/event uniqueness/CAS. Focused tests reconcile then assess twice, reject changed input after grading and verify one Assessment, one application, one ReviewEvent and one state transition. Existing provider/schema/leakage/prompt-injection/evidence policies and FSRS calculations are unchanged. MasteryEvidenceService diff consists only of deleting its old create_attempt method/import. Concurrent expensive provider work can still race before unique judgment persistence; no exactly-once provider claim is made.

## Verification evidence — implementation checkpoint 2026-09-27

| Gate | Actual result | Scope / limitations |
|---|---|---|
| Backend baseline | 1162 passed, 6 skipped | Before this round |
| New 6B-1C backend tests | 25 passed | Unit/HTTP/repository classification/static migration/assessment effects |
| Focused semantic/provider/Attempt/application/Review regression | 200 passed | Includes production prompt, SENTENCE_BUILD and text-to-meaning fixtures; no live provider call |
| Full backend regression | 1187 passed, 6 skipped, 16 warnings | Existing integration skips/deprecations retained |
| Flutter baseline/full | 205 -> 217 passed | 12 new recovery tests; physical temp-file reconstruction plus synthetic HTTP |
| Flutter analyze | No issues | Cached shared_preferences 2.5.5 promoted to explicit direct dependency; no version upgrades |
| React baseline/full | 157 -> 166 passed | 9 shared durable transport tests, existing mounted Practice/auth tests retained |
| React typecheck/build | PASS | Existing Router future warnings |
| Build exposure / bundle | PASS; 98.9 KiB initial JS gzip / 115 KiB budget | No privileged secrets/maps/unexpected VITE variables; dev localhost config reported and production guard still refuses it |
| Affected Playwright | 5 passed | Existing W01/W02 + real browser reload for Practice and Review with explicitly SYNTHETIC backend/Auth |
| Real PostgreSQL concurrency | NOT RUN / BLOCKED | No local DB; hosted migration/mutations lack confirmation |
| Real commit -> lost receipt -> Android process-death recovery | NOT RUN / BLOCKED | File reconstruction/synthetic browser reload are not substituted for it |

No live positive/negative semantic gate was needed because provider/schema/grading changes are out of scope. Python smoke callers now provide UUIDs for new deliberate commands; they were not executed live.

Documentation validation checked 150 local links with no broken target. All 72 inventoried files exist. Scoped tracked diff checks pass (with existing LF/CRLF warnings); repo-wide checks also find pre-existing whitespace in unrelated legacy/router/main/mobile changes, which were preserved. Updated smoke caller syntax parses without executing any live operation.

## Release / closure gates

1. Obtain explicit development-project authorization; do not print credentials or use the shared test account.
2. Apply only this migration, inspect grants/security advisors and verify immutable direct writes and historical ID/link preservation on a real PostgreSQL fixture.
3. Use independent DB connections/requests to prove same-key identical winner reuse, conflicting loser 409/no mutation, and distinct-key numbering/rows. Also check wrong principal/target.
4. Use an authorized disposable learner, commit a real canonical Attempt, deliberately lose its receipt, terminate/restart Flutter process and verify original key -> same Attempt; retry assessment without duplicate application/Event/FSRS transition. Run real browser/API reload when available.
5. Cleanup only the disposable learner and its owned data; preserve all shared Video/Concept/LearningObject content and existing test accounts. Verify counts and repeat affected regressions.
6. Close A02/A10/6A-8 only when their actual gates pass; then recommend, but do not begin, 6B-0B.

Historical 2026-09-27 state: A02/A10/6A-8 were OPEN with an unmigrated DB. Current development deployment and partial closure are documented below; this does not authorize or certify deployment on any other project. No unsafe legacy fallback is restored.

## Authorized live addendum — 2026-09-28

### Verdict and scope

**PASS WITH OPEN DEBT**. Required PostgreSQL concurrency, graded immutability, committed-response-loss, actual Android native process-death and both clients' principal isolation passed. A02 = CLOSED; Android 6A-8 ambiguous Attempt timeout = CLOSED. A10 = OPEN conservatively: React reload passed, but whole-browser process-stop runs did not restore pending. The cause of that additional browser failure is not established; it is not reported as a proven production adapter defect or certified restart. No 6B-0B work began.

Only hosted development **sqlcckgdfxyrepqawahn** was mutated. The owner's explicit designation plus backend ENVIRONMENT=development and matching SUPABASE_URL established the target; project name alone was not used as an environment assertion. Existing shared accounts were not used. Three task-created, confirmed disposable learners used the naturally ready shared video without seeding/editing/deleting content.

### Exact migration evidence

- Source: [20260927145417_immutable_attempt_submission_v6b1c.sql](../../../supabase/migrations/20260927145417_immutable_attempt_submission_v6b1c.sql).
- SHA256: `18CA0D4B9822CED75AF8D5046B1998CC49ADA18D34FF1104A42039C7093FF5D2`, unchanged before/after execution.
- Hosted history: `20260927172542 / immutable_attempt_submission_v6b1c`. The management API assigned the hosted timestamp; this is the exact source SQL, not a replacement migration.
- Hosted stored SQL MD5 and local UTF-8 SQL MD5 both equal `2035ceeac2c667aa7023b78c2a8857df` (one stored SQL statement entry).
- Preflight: migration/column/trigger absent; existing UUID/FK/JSONB/status/history-number assumptions matched. Original Attempt/Assessment/Application/ReviewState/Event tables had zero historical rows. No nonempty legacy-row preservation proof is claimed; existing constraints/relationships were preserved, zero orphan links verified, and source contains no historical rewrite/backfill/renumber/delete.
- Post-apply: nullable UUID for legacy compatibility; valid unique index/constraint `(user_id,submission_id)`; BEFORE INSERT/UPDATE immutability trigger; both functions SECURITY INVOKER with empty search_path. RPC has declared lock_timeout=3s/statement_timeout=10s. No forced-lock/statement-expiry timing test was run.
- RPC EXECUTE denied to public/anon/authenticated, granted to service_role; authenticated direct RPC returned **403**. Direct changed UPDATE returned **23514**; future unkeyed INSERT returned **23502**. Ownership-fenced foreign-principal POST returned **404**.
- Security advisors showed no new issue. Existing warnings remain: [pg_trgm in public](https://supabase.com/docs/guides/database/database-linter?lint=0014_extension_in_public), [public materialized view exposure](https://supabase.com/docs/guides/database/database-linter?lint=0016_materialized_view_in_api), [leaked-password protection disabled](https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection). They were not changed in this task.

Do not blindly replay the local file with a bulk CLI push: the hosted/source version mapping above must be accounted for separately. No migration-history repair or other project DDL was performed.

### Real concurrent PostgreSQL proof

Two independent owned Uvicorn processes and HTTP clients used a barrier, real learner JWT and real hosted RPCs. Recorded monotonic request intervals overlap; no fake repository or sequential-only proof is credited.

| Case | submission_id | Durable Attempt | HTTP | Durable rows per key |
|---|---|---|---|---|
| Same payload | d1773773-26b9-4cf0-9900-48b7264f4693 | 1812811e-7d9f-4f0e-8a49-64c34e4db0ae | 200 / 200, same receipt | 1 |
| Different payload | acdf466c-7026-4640-8ea0-20b95fd7469f | 4574a1ee-2e68-41be-ba23-74eb42ae782b | 200 / 409 submission_conflict | 1 |

Each winning Attempt was assessed. Same-payload replay reused it; changed-payload replay conflicted; another assessment call left full persisted Attempt/Assessment/application/ReviewState/Event snapshots byte-equivalent after canonical JSON serialization. First raw input and observation metadata were not overwritten. The two different deliberate keys legitimately produced two judgments/transitions, not duplicate effects for one Assessment.

### Committed response loss and actual Android restart

The owned fault gateway forwarded the canonical POST to the real backend and closed the client connection only after receiving a successful committed receipt. A native Android harness imported the unchanged production SupabaseSessionManager, PendingAttemptStore, PreferencesPendingAttemptStorage, ApiClient and ApiLearningSessionRepository. It used the real Android SharedPreferencesAsync DataStore plugin and hosted Auth/API; it did not reconstruct a memory store. Production-UI automation was inconclusive, so no full UI E2E restart claim is made.

- Original submission: `242cd85f-645b-44e3-9e6d-180ebe0cf7c9`; sole durable Attempt: `41b7c285-ffd0-4610-87bf-8cce7ac2b3a5`.
- Actual force-stop: Android PID **10446** disappeared; relaunch PID **10518**. Backend independently restarted **19024 -> 9284**.
- Native file: `files/datastore/FlutterSharedPreferences.preferences_pb`; SHA256 unchanged across force-stop: `4521a54379c3a76abb641d4014b950abc08fac4e037c88bfb4c7901f5eb2e17f`.
- Same learner Auth restored without sign-in in the resumed phase. Fresh authoritative GET: `/learner/me/session-activities/067231ed-096b-46f8-be31-a780d06adb38/execute`.
- Original UUID/raw-response hash was reused. Initial receipt and one retry receipt were deliberately lost; final reconciliation returned the same Attempt with created=false. Two reconciliations still produced exactly one durable Attempt.
- Production feedback decoder completed Assessment and cleared pending. Subsequent real graded replay was unchanged: one Assessment, one application, one ReviewEvent, FSRS **version=1 / reps=1 / lapses=1**, no second transition. Before/after snapshot hashes are in the JSON evidence.

The controller initially misclassified pidof's expected exit 1 and an extra fault-injected retry lost another receipt. Those failed intermediate runs were not counted as successful gates; recovery kept the original command throughout. Harness fault arming now replaces, rather than accumulates, the requested drop count.

### Principal isolation and React limitation

Android: A stored a real committed/unknown-receipt pending submission, signed out, then B signed in via hosted Auth. Native storage cleared; B's authoritative Practice start restored/reconciled no A command. React's real hosted Auth/API logout/account switch likewise cleared A pending and B did not reconcile it. Both passed; backend wrong-principal access was additionally 404.

React live reload reused submission `1a8182ec-2f6b-4100-97ed-62a6ab0cf8e4` / Attempt `d20ca818-d53f-45d9-b882-85e87ebf6c86`, rendered server feedback, and cleared pending. This is **reload**, not process-death evidence. Separate Chromium process-stop runs found no pending on restoration, even with a delayed stop/context-close variation. Root cause remains undetermined, including possible browser-harness lifecycle issues. The retained audit includes three unassessed exploratory commands with distinct keys; they are not hidden or counted as successful reconciliation. Browser process-stop certification and A10 stay OPEN. Future browser harness now checks private profile/debug-port ownership and has an explicit `--process-stop` mode; that hardened mode was not rerun after fixture cleanup.

### Persistence audit and cleanup

Full redacted IDs, submission IDs, uniqueness checks, state versions and raw-state hashes are retained in [live JSON evidence](immutable-attempt-live-v6b1c.json).

| Disposable learner | Attempts | Assessments | Applications | ReviewStates | ReviewEvents |
|---|---:|---:|---:|---:|---:|
| concurrency | 2 | 2 | 2 | 1 | 2 |
| Android | 2 | 1 | 1 | 1 | 1 |
| browser/account B | 5 | 1 | 1 | 1 | 1 |
| Total | 9 | 4 | 4 | 3 | 4 |

No duplicate `(user_id,submission_id)`, Assessment/Attempt, application/Assessment or event/Assessment exists. Ungraded isolation and failed exploratory fixture commands explain the extra Attempts; no duplicate receipt key is concealed.

Cleanup initially stopped at an unusable stored fixture token after the concurrency learner had already been deleted. Resume verified that exact learner's Auth/data absence, freshly authenticated only the other audited fixture IDs, revoked sessions, and deleted only learner-owned rows/profiles/Auth. All three Auth users are now absent and all owned rows are zero. Final global Attempt/Assessment/Application/ReviewState/Event counts returned to their zero preflight baseline. Shared tables are unchanged, including row-content digests:

| Shared table | Before/after rows | Identical MD5 row-content digest |
|---|---:|---|
| videos | 4 | 10f6babf9b72754b853a55283715f8df |
| video_transcripts | 4 | 0219d36d7dea8c30f0cc4a23a9a73122 |
| transcript_segments | 504 | 0e82cdfaab02afdd633f1ed9750dd6ea |
| concepts | 28 | 83c50fd1a3e77f9ceefcefcf503400be |
| learning_objects | 28 | 8070ab7f223cab39562265f5e19aa763 |

Only task-created controllers/backend/browser processes were stopped. The debug APK was rebuilt and reinstalled with the production entrypoint/public development config; no harness is a production-code change. The task-owned emulator was stopped; the shared ADB daemon was left running. The exact task-created temporary directory, including private browser profile and fixture files, was removed after credential revocation and evidence retention. Those temporary files are not recoverable; the redacted audit remains in the repository.

### Regression after live proof

- Backend focused Attempt/idempotency: **43 passed**; full: **1187 passed, 6 skipped, 16 warnings** (existing integration skips/deprecations).
- Flutter focused recovery: **12 passed**; full: **217 passed**; analyze **no issues**; native and restored production APK builds passed.
- React focused durable/auth/Practice: **25 passed**; full: **166 passed / 18 files**; affected Playwright **5 passed**; full deterministic browser suite **14 passed**. These deterministic suites do not replace live proof.
- React typecheck/build/exposure/bundle checks passed after live proof: initial JS **98.9 KiB gzip / 115 KiB budget**. Existing local-development build URLs are reported and the production origin guard still refuses them.

No backend/Flutter/React production source or reviewed migration was changed in this continuation. Added six guarded live/cleanup/harness files under backend/scripts and the redacted JSON artifact; updated this record, governance and canonical deployment/debt references. Existing dirty work was preserved. Supabase and Postgres-best-practices skills guided project gating, invoker/grant/constraint checks, short transaction verification and identity-scoped cleanup. A09, outbox/Celery, Speech, observability and external agent tooling remain out of scope.

A09 materialization CAS, atomic outbox/broker delivery, stranded Celery, Redis TLS, provider capacity, A06 optional sequential fallback, A07 placement, A11 metadata parity, A13 broad proof contracts and unrelated React debts remain untouched. No external agent/toolchain phase was started.

## File inventory

The inventory below describes the original 2026-09-27 implementation checkpoint, not new production changes in the authorized live continuation. The pre-existing dirty worktree is preserved. The continuation added the six live/cleanup/harness files under backend/scripts, the redacted JSON evidence, and updated this record, backend governance and six canonical architecture documents as described in the live addendum.
Original checkpoint: eight new files and 64 modified files (20 backend, 21 Flutter, 17 React and six root architecture/index documents).

### Created

- [backend/supabase/migrations/20260927145417_immutable_attempt_submission_v6b1c.sql](../../../../backend/supabase/migrations/20260927145417_immutable_attempt_submission_v6b1c.sql)
- [backend/test/test_v6b1c_attempt_reconciliation.py](../../../../backend/test/test_v6b1c_attempt_reconciliation.py)
- [backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md](../../../../backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md)
- [docs/architecture/adr/009-immutable-attempt-submission.md](../../../../docs/architecture/adr/009-immutable-attempt-submission.md)
- [deeplingo_app/lib/features/shared/activity/data/pending_attempt_store.dart](../../../../deeplingo_app/lib/features/shared/activity/data/pending_attempt_store.dart)
- [deeplingo_app/test/core/pending_attempt_recovery_test.dart](../../../../deeplingo_app/test/core/pending_attempt_recovery_test.dart)
- [deeplingo_web/src/features/shared/activities/pendingSubmissionStore.ts](../../../../deeplingo_web/src/features/shared/activities/pendingSubmissionStore.ts)
- [deeplingo_web/src/features/shared/activities/pendingSubmissionStore.test.ts](../../../../deeplingo_web/src/features/shared/activities/pendingSubmissionStore.test.ts)

### Modified

- [backend/AGENTS.md](../../../../backend/AGENTS.md)
- [backend/app/api/routers/v3_learner.py](../../../../backend/app/api/routers/v3_learner.py)
- [backend/app/api/routers/v3_mastery.py](../../../../backend/app/api/routers/v3_mastery.py)
- [backend/app/domain/models/activity_attempt.py](../../../../backend/app/domain/models/activity_attempt.py)
- [backend/app/domain/models/learner.py](../../../../backend/app/domain/models/learner.py)
- [backend/app/domain/services/activity_attempt.py](../../../../backend/app/domain/services/activity_attempt.py)
- [backend/app/domain/services/mastery_update.py](../../../../backend/app/domain/services/mastery_update.py)
- [backend/app/repositories/v3/attempts.py](../../../../backend/app/repositories/v3/attempts.py)
- [backend/scripts/smoke_semantic_review.py](../../../../backend/scripts/smoke_semantic_review.py)
- [backend/scripts/smoke_video_learning_session.py](../../../../backend/scripts/smoke_video_learning_session.py)
- [deeplingo_app/AGENTS.md](../../../../deeplingo_app/AGENTS.md)
- [deeplingo_app/lib/app/app.dart](../../../../deeplingo_app/lib/app/app.dart)
- [deeplingo_app/lib/app/bootstrap.dart](../../../../deeplingo_app/lib/app/bootstrap.dart)
- [deeplingo_app/lib/core/api/api_client.dart](../../../../deeplingo_app/lib/core/api/api_client.dart)
- [deeplingo_app/lib/core/auth/session_manager.dart](../../../../deeplingo_app/lib/core/auth/session_manager.dart)
- [deeplingo_app/lib/core/auth/supabase_session_manager.dart](../../../../deeplingo_app/lib/core/auth/supabase_session_manager.dart)
- [deeplingo_app/lib/core/errors/app_failure.dart](../../../../deeplingo_app/lib/core/errors/app_failure.dart)
- [deeplingo_app/lib/design_system/components/app_error_state.dart](../../../../deeplingo_app/lib/design_system/components/app_error_state.dart)
- [deeplingo_app/lib/features/learning_session/application/learning_session_bloc.dart](../../../../deeplingo_app/lib/features/learning_session/application/learning_session_bloc.dart)
- [deeplingo_app/lib/features/learning_session/application/learning_session_state.dart](../../../../deeplingo_app/lib/features/learning_session/application/learning_session_state.dart)
- [deeplingo_app/lib/features/learning_session/data/api_learning_session_repository.dart](../../../../deeplingo_app/lib/features/learning_session/data/api_learning_session_repository.dart)
- [deeplingo_app/lib/features/learning_session/presentation/learning_session_screen.dart](../../../../deeplingo_app/lib/features/learning_session/presentation/learning_session_screen.dart)
- [deeplingo_app/lib/features/review/application/review_bloc.dart](../../../../deeplingo_app/lib/features/review/application/review_bloc.dart)
- [deeplingo_app/lib/features/review/application/review_ui_state.dart](../../../../deeplingo_app/lib/features/review/application/review_ui_state.dart)
- [deeplingo_app/lib/features/review/data/api_review_repository.dart](../../../../deeplingo_app/lib/features/review/data/api_review_repository.dart)
- [deeplingo_app/lib/features/shared/activity/data/api_activity_attempt_repository.dart](../../../../deeplingo_app/lib/features/shared/activity/data/api_activity_attempt_repository.dart)
- [deeplingo_app/lib/features/shared/activity/domain/activity_attempt_repository.dart](../../../../deeplingo_app/lib/features/shared/activity/domain/activity_attempt_repository.dart)
- [deeplingo_app/pubspec.lock](../../../../deeplingo_app/pubspec.lock)
- [deeplingo_app/pubspec.yaml](../../../../deeplingo_app/pubspec.yaml)
- [deeplingo_app/test/core/review_repository_test.dart](../../../../deeplingo_app/test/core/review_repository_test.dart)
- [deeplingo_app/test/features/learning_session/learning_session_repository_test.dart](../../../../deeplingo_app/test/features/learning_session/learning_session_repository_test.dart)
- [deeplingo_web/AGENTS.md](../../../../deeplingo_web/AGENTS.md)
- [deeplingo_web/e2e/deterministic/authority.spec.ts](../../../../deeplingo_web/e2e/deterministic/authority.spec.ts)
- [deeplingo_web/scripts/prep_review_ui_learner.py](../../../../deeplingo_web/scripts/prep_review_ui_learner.py)
- [deeplingo_web/scripts/probe_preview_start_contract.py](../../../../deeplingo_web/scripts/probe_preview_start_contract.py)
- [deeplingo_web/scripts/probe_review_leg.py](../../../../deeplingo_web/scripts/probe_review_leg.py)
- [deeplingo_web/scripts/probe_review_materialization.py](../../../../deeplingo_web/scripts/probe_review_materialization.py)
- [deeplingo_web/src/app/AuthProvider.tsx](../../../../deeplingo_web/src/app/AuthProvider.tsx)
- [deeplingo_web/src/features/learningSession/LearningSessionScreen.tsx](../../../../deeplingo_web/src/features/learningSession/LearningSessionScreen.tsx)
- [deeplingo_web/src/features/learningSession/learningSessionApi.ts](../../../../deeplingo_web/src/features/learningSession/learningSessionApi.ts)
- [deeplingo_web/src/features/learningSession/learningSessionReducer.test.ts](../../../../deeplingo_web/src/features/learningSession/learningSessionReducer.test.ts)
- [deeplingo_web/src/features/learningSession/learningSessionReducer.ts](../../../../deeplingo_web/src/features/learningSession/learningSessionReducer.ts)
- [deeplingo_web/src/features/review/ReviewScreen.tsx](../../../../deeplingo_web/src/features/review/ReviewScreen.tsx)
- [deeplingo_web/src/features/review/reviewApi.ts](../../../../deeplingo_web/src/features/review/reviewApi.ts)
- [deeplingo_web/src/features/review/reviewReducer.test.ts](../../../../deeplingo_web/src/features/review/reviewReducer.test.ts)
- [deeplingo_web/src/features/review/reviewReducer.ts](../../../../deeplingo_web/src/features/review/reviewReducer.ts)
- [deeplingo_web/src/features/shared/activities/activityAttemptApi.ts](../../../../deeplingo_web/src/features/shared/activities/activityAttemptApi.ts)
- [deeplingo_web/src/lib/api/apiClient.ts](../../../../deeplingo_web/src/lib/api/apiClient.ts)
- [docs/architecture/ARCHITECTURE.md](../../../../docs/architecture/ARCHITECTURE.md)
- [docs/architecture/AUDIT_6B0.md](../../../../docs/architecture/AUDIT_6B0.md)
- [docs/architecture/BACKEND_BOUNDARIES.md](../../../../docs/architecture/BACKEND_BOUNDARIES.md)
- [docs/architecture/DATA_AUTHORITY.md](../../../../docs/architecture/DATA_AUTHORITY.md)
- [docs/architecture/FRONTEND_ARCHITECTURE.md](../../../../docs/architecture/FRONTEND_ARCHITECTURE.md)
- [docs/architecture/adr/README.md](../../../../docs/architecture/adr/README.md)
- [backend/test/test_v3_activity_attempt.py](../../../../backend/test/test_v3_activity_attempt.py)
- [backend/test/test_v3_assessment_application_transaction.py](../../../../backend/test/test_v3_assessment_application_transaction.py)
- [backend/test/test_v3_mastery_update.py](../../../../backend/test/test_v3_mastery_update.py)
- [backend/test/test_v3_production_prompt_enablement.py](../../../../backend/test/test_v3_production_prompt_enablement.py)
- [backend/test/test_v3_review_provenance_closed_loop.py](../../../../backend/test/test_v3_review_provenance_closed_loop.py)
- [backend/test/test_v3_review_update_policy.py](../../../../backend/test/test_v3_review_update_policy.py)
- [backend/test/test_v3_semantic_mastery_integration.py](../../../../backend/test/test_v3_semantic_mastery_integration.py)
- [backend/test/test_v3_sentence_build_foundation.py](../../../../backend/test/test_v3_sentence_build_foundation.py)
- [backend/test/test_v3_text_to_meaning_enablement.py](../../../../backend/test/test_v3_text_to_meaning_enablement.py)
- [backend/test/test_v3_text_to_meaning_foundation.py](../../../../backend/test/test_v3_text_to_meaning_foundation.py)

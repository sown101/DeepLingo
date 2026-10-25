# M1 web release candidate: handoff

Status: **not releasable from this document alone.** This page describes the tools and the procedure.
Baseline gate results come from `deeplingo_web/release/` evidence files that the tools write
for the exact sources and `dist/` they ran against (see section 4). Nothing here has been deployed, run
live or run against an AI provider.

Owner: `deeplingo_web`, its E2E scripts and this page. Backend, enforcement and ledger belong to others.

## 1. Product flow coverage

The live harness is `scripts/m1_runtime_helpers.mjs` (entry points `e2e_product_v1.mjs`,
`e2e_review_leg.mjs`). The deterministic browser suite (`e2e/deterministic/app.spec.ts`) drives **the same
helper functions** (`signIn`, `workspace`, `quickReview`) against fixtures, so the code a live run uses is
the code the offline gate exercises.

| Step | How it is proven offline |
| --- | --- |
| Home, Library, video, choose part, wait for preparation | helper `workspace()` plus tests for pending and retryable-failed preparation |
| Dictation | helper with `tool: "dictation"`; the server summary must count `dictation_sentences >= 1` |
| Companion | helper with `tool: "companion"` (below) |
| Summary | the helper accepts only HTTP 200 with `completed: true` **and** a count for the tool it drove |
| Quick review | helper `quickReview()`; no entry to the retired Review; empty state; completion from the server |
| Region change, reload, network error, unknown write | dedicated tests (no old-part data after a change; same attempt receipt on retry) |

Companion in the helper follows the product client (`companionApi.ts`): `POST
/learner/me/companion/sessions` (opening turn), then a real learner turn `POST
/learner/me/companion/turns` (multipart audio), and only then Finish. The helper requires the turn response
to carry a learner transcript, then requires the server summary to report `companion_turns >= 1`. Opening
a conversation and finishing records nothing and fails the helper. The deterministic test launches
Chromium with the same options as the live runner (`browserLaunchOptions()`: fake microphone, no prompt).

Failure semantics that are tested separately: HTTP 500 on the summary shows an error and no card; HTTP 200
with `completed=false` shows the card with "Nothing practised in this session yet." and is not treated as
completed by the helper, even after a recorded turn.

A live Companion run needs real speech: set `E2E_COMPANION_AUDIO` to a WAV that plays as the microphone.
The fake device alone produces a beep, which the server is expected to reject as no speech.

## 2. Call-path inventory and the live dependency

This replaces the earlier inventory inferred from module imports. The trace below follows the current
helper -> feature API -> route -> application branch. A module containing an LLM is not evidence that
every operation in it calls one. Paths are relative to `/api/v1/v3`.

| Helper action / HTTP | Actual backend branch | Provider conclusion |
| --- | --- | --- |
| Sign in/onboarding; Home reads | Auth token flow; persisted language profile/initialize; library list, continue-learning, activity calendar and Quick review preview | Auth/DB/network operations; no model call on these application branches. Home does not auto-open Companion. |
| Add video: POST `/learner/me/library/videos` | [LearnerLibraryService.import_video](../../backend/app/modules/content/application/library.py) -> [ContentIngestionService.prepare_video](../../backend/app/modules/content/application/ingestion.py) -> `admit_video_content_work` -> conditional dispatch | Existing video lookup avoids metadata fetch; admission can still dispatch transcript or learning preparation when required. Matching ready content is reused. New/retry work can call transcription/extraction/enrichment/region-question models. |
| Watch/playback/workspace GET; position PUT | Content repositories and server bounds | No model call. |
| Choose part: PUT `.../workspace/region` | [VideoWorkspaceService.save_region/_admit](../../backend/app/modules/content/application/workspace.py) -> region admission -> conditional worker [prepare_video_region](../../backend/app/modules/content/worker/tasks.py) | May call extraction, enrichment and comprehension generation. Reuse requires exact transcript/range/support language/preparation version. A title or video-ready flag alone does not prove reuse. |
| Click `.occurrence`: GET `.../learning-objects/{id}/concept` | [ConceptInteractionService.get](../../backend/app/modules/content/application/concept_interaction.py) -> trusted span + `prepared_context` | Reads prepared content; does not enrich or fall back to a model. This is the Concept sheet used by this helper. |
| Add to my words: POST `/learner/me/words`, `source=occurrence` | [MyWordsService._save](../../backend/app/modules/learner/application/my_words.py) -> [WordConceptService.from_occurrence](../../backend/app/modules/content/application/word_concepts.py) -> owner check, existing Concept, saved association | No model call or new shared Concept on this branch. Do not generalize from dictionary search/lookup imports. |
| Dictation Check: POST `.../practice-events/dictation` | [PracticeLogService.record_dictation](../../backend/app/modules/learning/application/practice_log.py) -> deterministic comparison with stored transcript, practice event | No STT, LLM or semantic Assessment. The helper types text; it does not submit recorded speech for grading. |
| Finish region: POST `.../session-summary` | [SessionSummaryService.summarize](../../backend/app/modules/learning/application/session_summary.py) -> counts from observed events, stored summary | Deterministic, no LLM summarizer. This endpoint is different from `companion/finish`. |
| Companion open: POST `/learner/me/companion/sessions` | [CompanionService.start](../../backend/app/modules/learning/application/companion.py) -> `_model_turn/_turn_attempts`, optional `_speak` | Text model, then Azure TTS if configured/supported. **No STT on opening.** Two bounded text attempts, not two guaranteed requests. |
| Companion learner turn: POST `.../companion/turns` | [CompanionService.turn](../../backend/app/modules/learning/application/companion.py) -> [SpeechTranscriber.transcribe](../../backend/app/modules/learning/application/speech_transcription.py) -> `_model_turn` -> optional agent lookup + plain turn/fallback -> TTS | STT plus text model(s), optional TTS. VAD can reject before STT. `_DictionaryLookup` in [speaking wiring](../../backend/app/bootstrap/wiring/speaking.py) calls dictionary search **without a translation user**, so that tool does not add a sense-translation model call. |
| Leave Companion: POST `.../companion/finish`, or a closing turn | Client [finishOpenSession](../../deeplingo_web/src/features/companion/CompanionConversation.tsx) -> `CompanionService.finish/_remember/_memory_notes` | Can propose memory with a model only if current consent is on and learner speech exists. Fresh consent is not assumed. Leaving is best effort; a summary response does not prove all finish work was awaited. |
| Quick review preview/start/next | [QuickReviewService](../../backend/app/modules/learning/application/quick_review.py) -> production deterministic builder; [ExecutionDeliveryService](../../backend/app/modules/learning/application/execution.py) delivers stored payload, without regeneration | **No LLM** on these paths. Missing meaning/distractors yields unavailable/empty; it does not invoke a model to fill gaps. [Bootstrap wiring](../../backend/app/bootstrap/wiring/learning.py) supplies stored gloss/translation/occurrence ports. |
| Quick review Check: Attempt POST -> assess POST | [ActivityAttemptService](../../backend/app/modules/assessment/application/attempts.py) persists raw keyed response; [MasteryEvidenceService._assessment_service_for_attempt](../../backend/app/modules/assessment/application/evidence_application.py) selects [DeterministicAssessmentService](../../backend/app/modules/assessment/application/deterministic.py) for MCQ; atomic review application | **No semantic provider call**. [SEMANTIC_ACTIVITY_TYPES](../../backend/app/modules/assessment/application/semantic.py) is recall/translation/sentence_build, excluding MCQ. A configured semantic provider does not change that. |

Free-span POST `.../lookup` uses [WordLookupService.lookup](../../backend/app/modules/content/application/word_lookup.py)
and can select/render a dictionary sense with a model; dictionary search with a user/support-language
translation can call `WordConceptService._with_meanings`. These are different UI actions. The helper's
`.occurrence` -> Concept dialog -> save branch above does not perform them. Do not add them to this
run's request count merely because their modules are imported.

### What the existing limits actually cover

- [BudgetedTransport.handle_request](../../backend/app/platform/llm/cost_recording.py) passes through when
  no ledger scope exists. [Content tasks](../../backend/app/modules/content/worker/tasks.py) set
  `video_preparation` and `region_preparation`; [cost_context](../../backend/app/platform/llm/cost_context.py)
  explicitly leaves study sessions to M2.3s. Companion's `usage_scope("companion", ...)` is logging,
  not a ledger scope or an enforced session budget. Azure TTS is a separate HTTP client.
- The transcript worker entry does not establish either preparation ledger scope. Do not infer that
  a new import's transcript provider is covered by those two scopes.
- The record-trial `BoundedEgressGate` and the newer enforce-trial
  [provider-boundary wrapper](../../backend/scripts/platform/ai_cost_enforce_runner.py) belong to their
  script-created transports. They are not wired into the web's API/worker/Companion instance.
  This handoff borrows neither their request count nor their dollar cap.
- `E2E_AI_LIMIT_EVIDENCE` is **a documentary cross-reference only**. `assertAiLimitCovers` checks JSON
  candidate/`covers` strings; it cannot activate or verify a runtime limit. The report's
  `limit_evidence_present` also does not mean enforcement or live qualification.
  No such declaration file was created to unblock this run.

**The full web harness remains live-blocked.** A future paid run needs backend/environment-owned
evidence that the actual API, any dispatched worker, the Companion text/STT path and TTS path are
covered by the approved limit. This task does not create a new budget system or enable enforce.
See section 6 for the smaller zero-model-call smoke proposal and its concrete missing inputs.

## 3. Latency

Measured from the learner's click to the question and its radio being in the DOM
(`waitForQuestion`), per run.

- **Condition.** Only `cold` is defined and supported: one fresh Chromium process per run (empty HTTP
  cache and storage), sign-in and Home loaded in that run before the measured session. There is no
  warm-up pass, so `warm` is not supported: the harness and the summariser refuse any other label
  instead of relabelling it.
- **Samples.** First question: one per run. Next question: every transition inside the run.
  Transitions of one run share a session, browser and learner, so they are **not independent**; the report
  says so, and the independent unit is the run.
- **Thresholds and sample sizes (unchanged).** p95 first question <= 1000 ms, p95 next question <= 300 ms,
  at least 20 samples each (so at least 20 runs for the first question). Fewer samples give
  `INSUFFICIENT_SAMPLES`, never a pass.
- **Refusals.** Mixing candidate, language, origin or condition; duplicate run IDs; runs not functionally
  passed and cleaned; a missing or non-numeric measurement.

```bash
node scripts/summarize_m1_latency.mjs report-*.json        # human report and JSON
```

## 4. Candidate report from evidence

```bash
cd deeplingo_web
npm run build:release      # tsc + vite build; writes release/build-record.json
npm run release:gates      # typecheck, unit, node_helpers, e2e_deterministic, bundle, audit
npm run manifest:release   # writes release/manifest.json; exit 1 when blocked
```

- `release/` is untracked. The report names the commit it was produced at, so it must not be committed;
  the candidate id is `web-<first 12 hex of the build-input hash>`, so it never depends on a commit.
- **Build record.** The `VITE_*` values vite resolved for production (env files plus environment); the
  publishable key as presence plus a short hash only; the hash of the build inputs (`src`, `index.html`,
  `package*.json`, `vite.config.ts`, `tsconfig*.json`, `public` when present); the hash of `dist/`.
- **Gate evidence.** Each gate stores its exit code, the runner's own counts (null if unreadable), and the
  hash of the verification inputs (build inputs plus `e2e`, `scripts`, runner configuration). Dist gates
  (`bundle`, `audit`) also store the `dist/` hash they ran on.
- **The report is `blocked`** when: a build input is missing; the build record is missing; sources changed
  since the build; `dist/` differs from the recorded output; a required setting was not set at build; a
  recorded URL is not in `dist/`; unexpected `VITE_` variables were set; a gate has no evidence, failed, ran
  on other inputs, or ran on another `dist/`. Missing information is `unknown`, `missing` or `stale`, never
  a pass.
- Secrets scan status is the `audit` gate's own evidence. Live status is separate (section 2).
- `release/` evidence is only as trustworthy as the machine that wrote it; it is not signed.

The latency runs use `E2E_RELEASE_ID=<release_candidate_id>` from the report.

## 5. Live run procedure (blocked today)

Do not start until section 2 is satisfied. Then, in the approved non-production environment:

```bash
export E2E_WEB_ORIGIN=... E2E_RELEASE_ID=<candidate id> E2E_VIDEO_URL=... E2E_SEGMENT_INDEX=0
export E2E_AI_LIMIT_EVIDENCE=<evidence file> E2E_COMPANION_AUDIO=<speech wav, Companion only>
export E2E_PRACTICE_TOOL=dictation|companion E2E_REPORT=<json path> E2E_CONDITION=cold
python deeplingo_web/scripts/e2e_learner.py setup      # needs ENVIRONMENT=development, project ref guard
node deeplingo_web/scripts/e2e_product_v1.mjs <state path>
```

Stop conditions: any `functional: failed`, `cleanup: failed`, `live_blocked`, a report not `passed`, or
fewer than the required runs. Do not retry a failed run into the same sample set.

### Cleanup (what the code does, and what is not verified)

`e2e_learner.py cleanup <state>` deletes, for the disposable learner only, in order: `review_events`,
`assessment_applications`, `review_materializations`, `assessments`, `attempts`, `session_activities`,
`learning_sessions`, `review_states`, `concept_mastery`, `learner_skill_states`, `saved_concepts`,
`learner_videos`, `user_language_preferences`, `profiles`, then the Auth user. It never touches shared
content.

- Rows in `learner_practice_events`, `learner_video_workspaces`, `learner_region_preparation_requests`,
  `learner_companion_memory` and its settings table are not deleted by name. Their migrations declare
  `on delete cascade` from `profiles` (and from `learner_videos` for the first two), so the explicit
  `profiles` delete is expected to remove them. That is read from the migration SQL, **not tested against a
  database**.
- Cleanup does not read anything back. "Nothing remains" is therefore **not established**: after a real
  run, verify by the disposable `user_id` that each table above has no rows for it before claiming it.
- Tables created later, or provider-side records, are outside this list and unchecked.

## 6. Codex takeover after fb0b022 — offline review and smallest dev smoke

Scope: inspect fb0b022 plus current dirty work. No repetition of the four groups from ba42c22,
no production React/backend edits, deployment, live DB/Auth request or AI call.
Only the helper's inventory metadata and this handoff are corrected; an offline backend call-path
test was added. The pending content-quality dossiers are unchanged.

### Candidate/source/artifact receipt

On entry (HEAD 90211fd, containing fb0b022), the inherited manifest matched:
- candidate `web-f984f64fc7a2`;
- build-input SHA-256 `f984f64fc7a2664a4f63636dbe96fa822453172db19fe251a5210c81548a9e3e`;
- dist SHA-256 `cf791b777c1e647a81eb6a5c98bf33aeddc208ceb7902962e389a73e41856c42` (27 files);
- verification SHA-256 `569b026b2d7cb93b19ad454a9a13d0c0dc4e74c90a84693a14ab243cd97fec47`.
The six saved gates matched those inputs. Their old 389 unit / 19 Node / 48 browser results are
inherited evidence, not newly executed results. Build config contains the recorded HTTPS API origin
and the development Supabase origin; publishable key presence/hash is recorded, not the key.

After the inventory-only helper edit, candidate/build/dist still match. Verification SHA-256 is now
`1b4cebf675f7101f57a2e44340bdf03a8daea87ad5bf3c223697662b9cd2a5ef` because scripts are verification
inputs. `generate-release-manifest.mjs` was rerun and truthfully returns exit 1, `blocked`, with six
stale gate receipts. The old manifest was preserved separately. This is not a broken build or a
newly failed full suite: the whole-tree verification hash cannot reuse old gate receipts after a
helper edit. No broad rerun or fabricated pass was used to erase that distinction.

Newly run:
- Baseline helper Companion: **3/3 passed** (28.5 s), before the metadata edit.
- Current helper Companion + Quick review: **4/4 passed** (29.7 s). The three Companion tests prove
  session -> multipart learner turn -> counted server summary, reject the wrong tool's count,
  and reject HTTP 200/completed=false. The fourth drives `quickReview()` from Home to completion.
- Current Node helpers: **19/19 passed**.
- Backend focused: **35 passed**, 2 existing deprecation warnings. New
  [call-path test](../../backend/tests/learning/test_m1_web_call_path.py) covers video/example/word-only
  MCQs with semantic provider and its dispatch dependencies configured; all select deterministic
  assessment and make zero semantic calls.
- No full 48-browser rerun, web rebuild, full web unit run or full backend run was needed for this
  metadata/docs/test change. No inherited count is presented as a new run.

Commands (web cwd unless marked):
```powershell
node --test "scripts/*.test.mjs"
node node_modules/@playwright/test/cli.js test --grep "live harness Companion helper|live harness Quick review helper" --workers=1 --output=<new artifact directory>
# backend cwd:
venv/Scripts/python.exe -m pytest -q tests/learning/test_m1_web_call_path.py tests/learning/test_quick_review_end_to_end.py tests/assessment/test_quick_review_application.py -p no:cacheprovider
```

The browser run uses the existing fixture suite and actual exported helper, with external requests
intercepted. It does not prove microphone speech recognition, real model output, cost, live cleanup,
real backend deployment identity or a latency percentile.

Local artifacts:
`C:/Users/Lenovo/.codex/visualizations/2026/10/23/01a16860-190c-7852-9148-aed2e79c0023/`
contains `web-manifest-inherited-fb0b022.json`, the before-edit helper copy and
`web-companion-proof/`, `web-helper-current-proof/`.
Current local manifest is `deeplingo_web/release/manifest.json` (ignored, now blocked).
The dirty entry wrappers and `e2e_learner.py check` predate this takeover and were not staged here.

### Smallest dev smoke to authorize: one existing Quick review opportunity

**Proposed scope:** one fresh browser, one authorized disposable learner, one batch containing one
eligible MCQ, one visible option selected, one original UUID-keyed Attempt, assess that receipt,
Continue -> server `completed`; signed-out route check; cleanup. No Library import, region admission,
free-span lookup/search, Companion/STT/TTS, new preparation or content generation.
Use the existing `signIn()` and `quickReview()` for the browser interactions.

Data required before authorization (none created or checked live in this task):
1. Exact development project, web origin, API/backend artifact identity and candidate above.
   A matching web bundle alone does not identify the deployed backend.
2. A state file from an **authorized disposable learner**, with a complete EN/vi or ZH/vi profile,
   exactly one saved eligible Concept/occurrence and its Library ownership already established,
   no due/lookup candidates for other Concepts and no unrelated open batch. Never use a personal
   learner: the current cleanup deletes the whole disposable account.
3. Existing trusted current-transcript occurrence + sense-bound support meaning (or a stored
   word-only sense translation) and two distinct usable distractors. Use the preview to confirm one
   buildable item. Two suspect editorial samples must not be relabelled accepted to meet this input.
   All 50 editorial samples are still pending quality review; technical smoke is not content acceptance.

Expected model-provider requests for this traced subset: **0**, hence **0 model/TTS USD** for those
operations. Auth/hosting/database traffic is outside that AI estimate. This is a source-derived
property of the selected routes, **not an HTTP egress cap or a declaration-based enforcement claim**.
The server bounds a general batch at 20 questions and the helper stops after 20 answers; the proposed
data restricts it further to one. Neither bound is an AI-spend limiter.

This proposal is **not executable through the current top-level live harness without further work**:
`runHarness({ reviewOnly: true })` still applies the full API/worker/Companion evidence gate, and a
new `e2e_learner.py setup` account has no eligible saved words. No fake evidence was supplied and
the gate was not weakened. The concrete next slice, if authorized, is a Quick-review-only entry using
the existing helper, restricted to these known no-model routes, plus eligible disposable data and
verified cleanup readback. That is a narrower smoke, not a budget system. Until then the fully runnable
proof delivered here is the offline four-browser/35-backend-test package.

If the requirement is specifically a **live Companion** smoke instead, keep it blocked on the
backend runtime-limit dependency in section 2. For one opening and one successful spoken turn the code
allows up to 2 opening text attempts + 1 STT + up to 3 agent/plain/fallback text attempts, plus up to 2
TTS requests; consented closing/finish can add memory. These counts are branch bounds, not a global
HTTP/dollar guarantee. Model/endpoint/prices, speech duration and actual input usage remain unknown
for the target runtime; no dollar ceiling can honestly be quoted or inherited from a separate trial.

### Cleanup and stop conditions for that later dev slice

Before any learner mutation, keep the disposable identity and cleanup manifest outside source with
credentials private. Record session/activity/submission/Attempt/Assessment/application/review IDs as
they are obtained. Stop after one batch or the first failure/unknown write; reconcile the same original
UUID/raw answer/receipt, never generate a replacement submission or automatically rerun the smoke.

The existing `e2e_learner.py cleanup <state>` removes the account's owned rows and Auth user, retaining
shared content. For acceptance it still needs readback by that disposable user ID:
`profiles`, `user_language_preferences`, `learner_videos`, `saved_concepts`, `learning_sessions`,
`session_activities` (recorded session IDs), `attempts`, `assessments` (recorded attempt IDs),
`assessment_applications`, `review_states`, `review_events` (recorded review-state IDs) and
`review_materializations`; also cascade-owned workspace/practice/memory data where present.
`learner_looked_up_concepts` and `learner_quick_review_skips` have profile CASCADE in
[20261020090000](../../backend/supabase/migrations/20261020090000_quick_review_completion_m1s7d.sql);
they must also be read back, not silently assumed empty. Confirm Auth user absence separately.
Keep unknown/failed cleanup evidence and stop; never delete shared videos, Concepts, occurrences,
dictionary entries or translations to make counts match.

Remaining inputs are therefore concrete: eligible disposable state, deployed backend identity,
scoped no-model live entry, and cleanup readback. For paid Companion, add actual runtime coverage of
text/STT/TTS/memory and any possible worker dispatch. No deployment, live trial, enforcement change
or new budget framework was started here.


## 7. Full M1 acceptance package — 2026-10-24

The Quick review proposal in section 6 now has a dedicated executable
[entry](../../deeplingo_web/scripts/e2e_quick_review_smoke.mjs),
[setup/readback/cleanup helper](../../backend/scripts/learning/quick_review_smoke.py),
and [configuration template](../../deeplingo_web/scripts/quick_review_smoke.config.example.json).
It reuses quickReview() with strict receipts/counts and never enters import/admission/lookup/Companion.
The actual API does not accept batch_size; the report names the actual batch, with one or more MCQs.

This remains a small environment smoke. The new
[full entry](../../deeplingo_web/scripts/e2e_m1_acceptance.mjs) always drives all four tools using workspace():
Dictation, Shadowing, Questions and Companion, waits for Companion finish, then checks the counted summary
and Quick review. It does not silently replace a missing tool with another tool's count.
The existing documentary AI gate remains; no declaration was created to bypass it and no live run occurred.
Shadowing reaches Azure pronunciation after ownership/VAD; Questions answers are deterministic on stored
region questions. Region admission can still generate/cache questions through a worker.

Both entries record actual served artifact hashes and an operator-captured deployed-container identity;
missing revision remains unknown. Local HEAD is not deployed identity. Both save functional evidence before
owner-scoped cleanup and read back Auth plus direct/indirect learner rows. Full Auth setup now uses the same
write-ahead create_disposable function through setup-web; it does not depend on the dirty legacy CLI wrappers.

After the final web changes, one complete release:gates cycle passed: typecheck; 389 unit tests; 29 Node tests;
52 deterministic browser tests; bundle 112.4 KiB gzip <= 115; strict audit of 27 dist files.
The regenerated manifest says ready_for_staging with live blocked. Candidate/build/dist remain unchanged;
verification hash is e96b2ccebdcc2eab85346352c50a20983a86f64f26dd850661083e355e111e1e.
Backend-tool focused and architecture checks on the final helper: 130 passed, 2 existing deprecation warnings.
No production backend/React, database schema, deployment, enforce or ledger edit is included.

The [content quality handoff](../archive/legacy-plans/review/m1-content-quality-handoff.md#gói-nghiệm-thu-toàn-luồng-m1--bổ-sung-2026-10-24)
contains exact commands, future dev effects, data preflight/cleanup recovery and the budget dependency for Claude.
Current offline snapshot has no suitable dictionary-bound Concept among its 241 occurrence Concepts;
it is not an exhaustive/live Concept inventory. Live data discovery, runtime receipt and authorization remain
required. Full M1 also awaits real runtime budget coverage (API/worker/text/STT/TTS/PA), speech/model/DB proof,
human quality review and enough latency samples. The two editorial dossiers remain pending.

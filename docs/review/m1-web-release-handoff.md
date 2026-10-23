# M1 web release candidate: handoff

Status: **not releasable from this document alone.** This page describes the tools and the procedure.
It records no test result: results come from `deeplingo_web/release/` evidence files that the tools write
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

## 2. Calls that can reach an AI provider

There is **no limit covering the real call path of this E2E.** The `BoundedEgressGate` (7 requests,
1.25 USD) belongs to the separate record-trial harness. It is not connected to the web client, the API or
the worker used here, and nothing about it is inherited by these runs.

Operations the harness can trigger (`AI_CAPABLE_OPERATIONS` in `m1_runtime_helpers.mjs`), taken from the
routes it calls and the backend modules that import an LLM or speech port. This is an inventory by
import, not a proof of which request reaches a provider on which path:

- Library import `POST /learner/me/library/videos` (content worker: transcript, candidates, enrichment,
  grammar, concepts).
- Study part admission `PUT .../workspace/region` (region preparation).
- Word save and lookup in the Concept sheet (`word_lookup`, `word_concepts`).
- Companion open and turn (speech-to-text, LLM, speech synthesis).
- Quick review start/next/assess: generation and semantic assessment modules exist; whether a given
  activity type calls a provider has not been established here.

Reuse before a run: choose a video that is already imported and a part whose preparation is already
`ready` for the target language, so import and admission find stored content. This has to be checked
against the target environment (library item `learning_status`, the part's `preparation`) before each run;
the helper cannot prove it. Reuse reduces the calls, it does not bound them.

**Live is blocked** until all of the following exist, per candidate:

1. A limit that covers the API, the worker and the Companion provider path for this candidate, with an
   evidence file `{ "candidate": "<id>", "covers": ["api", "worker", "companion_provider"] }`. The harness
   refuses to run live (`live_blocked`, no learner is touched by the browser) without it
   (`E2E_AI_LIMIT_EVIDENCE`), and the candidate report keeps `live.status = "blocked"` without it.
2. Backend enforcement qualified for the environment (owned by the backend side).
3. A target environment, origin and a reused-content selection checked as above.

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

# DeepLingo Web Product V1 — Architecture

Status: implemented; runtime E2E executed against the real development
backend (FastAPI + hosted development Supabase project `sqlcckgdfxyrepqawahn`).

Scope: `deeplingo_web/**` only. `backend/**`, `deeplingo_app/**`, and
`mobile_app/**` were not modified.

CI & release quality gates (local commands, workflow classification, secret
boundaries): see [ci.md](ci.md). Production boundary (API-origin policy,
CORS, security-header/CSP requirements, source maps, secret audit): see
[web-boundary.md](web-boundary.md).

## Bundle & runtime loading (WEB-8C)

Startup graph is intentionally small: auth shell + guards + shared
API/config layer only; every feature screen is route-lazy-loaded with a
non-blank `RouteSuspense` loading state. Auth (sign-in) remains eager.

- Tooling: `npm run measure:bundle` (per-asset raw/gzip + initial-entry
  table), `npm run check:bundle` (CI budget), `node scripts/analyze-modules.mjs`
  (local module-composition analysis; not shipped, not CI).
- Budget: initial JS **gzip ≤ 115 KiB** (achieved 97.2 KiB; ~18% headroom for
  compiler fluctuation). Wired into the Web Quality CI job after the build
  audit. Rationale: entry-based threshold — async feature chunks may grow
  without failing CI, but the startup/auth path cannot silently regress.
- Measured effect (raw/gzip): initial 505.5/141.5 KiB → **336.2/97.2 KiB**
  (−34%/−31%); total JS 505.5/141.5 → 392.0/115.9 KiB across 10 chunks.
- Auth client: the browser uses `@supabase/auth-js` directly (supabase-js
  delegates auth entirely to it — same implementation, session format, and
  `sb-<ref>-auth-token` storage key). The full supabase-js monolith
  (storage/postgrest/realtime/functions sub-clients) was measured as the
  dominant initial-graph cost and is unused by any browser code path.
- Manual chunking evaluated and rejected: a "framework" vendor chunk made
  initial bytes marginally worse (343.2 vs 336.2 KiB) with no total benefit —
  Rollup's natural splitting is kept (decision recorded in `vite.config.ts`).
- Lazy-chunk failure handling: route chunk load failures surface through the
  root `ErrorBoundary` as a safe reload state (no blank page, no infinite
  reload loop) — unit-tested with a rejected `React.lazy` promise.

## 1. Stack

```text
React 18 + TypeScript
Vite 5 (dev proxy /api -> http://localhost:8000 optional)
React Router 6
TanStack Query 5 (server reads only; workflow state uses explicit reducers)
Supabase JS v2 (auth session persistence + JWT)
Vitest + Testing Library + Playwright (unit / component / runtime E2E)
```

No global state framework. Learning Session and Review own explicit
`useReducer` state machines; TanStack Query caches only read projections
(library, skills, playback, transcript, review queue preview).

## 2. Authority

The backend is authoritative. React owns rendering, navigation, interaction,
learner response capture, and loading/error/retry presentation only.

React never computes:

- activity selection, next index, completion, or materialization
- expected answers, assessment, evidence, mastery, skills
- ReviewState, FSRS scheduling, review due status
- learner identity (never submitted; always the verified JWT)

## 3. Routing and guards

```text
/signin                                AuthScreen (sign up + sign in)
/onboarding                            OnboardingScreen (server-checked)
/home /library /progress               AppShell (top nav)
/library/videos/:id                    Video Detail
/library/videos/:id/watch              Player + transcript
/library/videos/:id/practice           Learning Session
/review                                Review
```

Guards are layered: `RequireAuth` (session), `RequireOnboarding`
(server `GET /learner/me/language-profile.is_complete`), both redirect with
return location. Sign-in routes a fresh learner to `/onboarding`; a complete
profile auto-redirects to `/home`. Session restoration uses the Supabase
persisted session; 401 responses invoke `signOut` via the API client.

## 4. API layer

One `ApiClient` (`src/lib/api/apiClient.ts`):

- base URL from `VITE_API_BASE_URL` (`…/api/v1/v3`)
- attaches `Authorization: Bearer <Supabase JWT>` per request
- typed `ApiError` kinds: unauthorized / validation / not_found / conflict /
  server / network / timeout / parse / ambiguous
- 401 → onUnauthorized (sign-out) once
- per-request timeout with abort; network failures are distinct from server
  failures; non-JSON 2xx is a parse error; non-JSON error bodies still
  classify by status
- rejects non-relative paths; caller-controlled identity fields are never
  sent (all learner endpoints derive identity from the JWT)

Timeout budgets: default 20s; Attempt assess 30s; video `/next` 45s;
review start/state/next 45s (review materialization is known to be slow).

## 5. Server contracts consumed

| Concern | Endpoint |
| --- | --- |
| Onboarding | `GET /languages`, `GET/PUT /learner/me/language-profile`, `POST /learner/me/initialize` |
| Library | `GET/POST /learner/me/library/videos`, `GET …/{id}`, `POST …/{id}/retry`, `POST …/{id}/learning/retry` |
| Playback | `GET …/playback`, `GET …/transcript` |
| Concept | `GET …/learning-objects/{learning_object_id}/concept` |
| Practice | `POST …/learning-sessions`, `GET /learner/me/video-learning-sessions/{id}/next` |
| Attempt | `POST /learner/me/session-activities/{id}/attempts` (`{"raw_response": …}` only) |
| Assessment | `POST /learner/me/attempts/{attempt_id}/assess` |
| Review | `GET /learner/me/review-queue`, `POST /learner/me/review-sessions`, `GET /learner/me/review-sessions/{id}(/next)` |
| Progress | `GET /learner/me/skills` |

DTO parsing is defensive and typed (`src/lib/api/dto.ts` + per-feature
parsers): unknown processing statuses never become ready; malformed
occurrences are dropped; uncertain assessment feedback must be unassessed.

## 6. Unicode occurrence mapping

Backend LearningObject offsets are zero-based Unicode CODE POINTS with an
exclusive end (`[start_codepoint, end_codepoint)`). JavaScript strings index
UTF-16 code units. `src/lib/unicode/codePoints.ts` converts with an offset
table built by iterating code points (`for…of`, astral = 2 units). Raw JS
substring indexes are never used for occurrence identity, and LearningObjects
are never located by searching visible strings.

Rendering partitions segment text at code-point boundaries
(`partitionText`); each rendered piece carries EVERY covering occurrence, so
overlapping/nested annotations remain individually addressable and a tap
submits all covering `learning_object_id`s to the chooser/sheet — never a
silent first/longest pick. Tests cover composed/decomposed accents, astral
emoji, ZWJ family, Japanese, out-of-range rejection, and overlap retention.

## 7. Player and transcript

Web-native YouTube IFrame embed (`youtube-nocookie.com`, `enablejsapi`).
Position sync uses postMessage `infoDelivery` events plus a guarded
`getCurrentTime` poll; seek sends the exact persisted `start_ms`; play/pause
are user-controlled; the iframe is cued, not autoplays. Lifecycle cleanup
removes listeners, intervals, and pauses on unmount.

Transcript synchronization mirrors the proven Flutter semantics
(`SegmentResolver`): sweep-line precomputation of non-overlapping active
intervals, half-open `[start_ms, end_ms)`, latest start wins, highest
sequence on equal starts, stable earlier list index on complete ties,
O(log N) binary-search lookup. Active row highlighting, click-to-seek,
auto-follow, manual scroll suspension, and explicit Follow restore.
Translation/romanization render only when the server supplies them; the Web
never fabricates either. Desktop uses a `player | transcript` two-column
layout that collapses to a single column on mobile.

## 8. Concept interaction

Taps only trusted annotated spans (`.occurrence` pieces from the partition).
The sheet calls the exact Concept endpoint with the trusted
`learning_object_id` and renders expression, contextual meaning, source
sentence, and optional explanation. It exposes no Concept ID, sense_key,
mastery, ReviewState, or diagnostics. Tapping pauses the player; closing
never resumes automatically; read errors stay retryable inside the sheet.

## 9. Learning Session

Explicit reducer (`learningSessionReducer`):

```text
starting → loadingActivity → ready → submittingAttempt → assessing
        → feedback → loadingNext → completed | failure
```

Practice entry posts `{}` (no body fields) to the video learning-sessions
endpoint; start-or-resume is server-owned; `/next` owns progression and
completion. The client never computes the next activity. CLOZE submits only
`{"raw_response":{"text": …}}`; DICTATION renders the trusted
`source_media_window` (play/replay learner-triggered, transcript hidden) and
submits text only. Feedback shows only `LearnerAssessmentFeedback` fields
(status/outcome/correct/score/text) before Continue. Completion shows
"Practice complete / Your progress has been saved." and returns to Video
Detail or Library; it never claims mastery and never forces Review.

## 10. Attempt ambiguity (known debt preserved)

If the Attempt POST outcome is ambiguous (network/timeout), the reducer locks
the activity for the process (`ambiguousAttemptActivityId`), shows a safe
recovery state, and never offers blind resubmission. There is no
learner-facing reconciliation endpoint on the backend, so a page reload
cannot know whether the POST committed; the guard is in-memory by design.
Assessment retry always reuses the SAME attempt ID; an assessment failure
never creates a second Attempt.

## 11. Review

Review reuses the shared activity renderers (MCQ, CLOZE, DICTATION,
TRANSLATION, SENTENCE_BUILD, Unknown) and the same attempt/assessment
adapters. Availability and progression are fully server-driven
(`review-queue` preview → `review-sessions` start-or-resume → `/next`).
React never calculates FSRS due status. Materialization failure surfaces a
dedicated safe retry state. A live review completion was blocked by
server-side `materialization_failed` (review-origin generation depends on
the deferred production LLM provider); the Web UI renders that state
truthfully and offers retry without substituting activities.

## 12. Progress

`GET /learner/me/skills` rendered per language; only rows with
`sample_count > 0` are shown, so onboarding-created zero-evidence
speaking/pronunciation rows never appear as assessments. Scores are labeled
practice estimates with an explicit non-certification caveat. No aggregate
ConceptMastery projection is invented.

## 13. Error model

Distinct safe states exist for auth, library load/import, video load,
transcript, concept sheet, practice start, materialization, attempt,
assessment, next, review (queue/start/materialization), and progress — with
per-scope retry actions. Retry semantics never resubmit attempts blindly and
never fabricate content.

## 14. Verification

- `npm run typecheck` — clean (strict TS)
- `npm test` — 129 tests / 14 files passing (DTO parsing, unicode/overlap,
  resolver, API client, config modes, redirect safety, error boundary,
  lazy-route loading/failure, reducers, attempt ambiguity, assessment retry,
  review orchestration, library/progress components)
- `npm run build` — production build passes
- `npm run audit:build` — dist exposure audit passes
- `npm run check:bundle` — initial JS gzip within the 115 KiB budget
- `npm run test:e2e:deterministic` — 9 deterministic browser specs passing
- Runtime E2E (`scripts/e2e_product_v1.mjs`, Playwright, disposable auth
  learner created/removed by guarded `scripts/e2e_learner.py`):
  sign-in → onboarding (en/vi via real APIs) → Home → Library import
  (`jNQXAC9IVRw`, reused global video, no seeding) → Video Detail
  (learning_status=ready) → player + transcript (2 segments) → Concept
  sheet (expression + contextual meaning from trusted occurrence) →
  Practice (CLOZE + DICTATION, real attempts/assessments) → server-reported
  completion → Review (server state surfaced) → Progress (2 assessed skill
  rows) — all steps PASS. Disposable learner rows and auth user removed;
  shared video content retained.

## 14b. WEB-7R — Review runtime closure (follow-up round)

The open WEB-7 item was the live Review leg. It is now proven at runtime
through the real React app with a disposable learner.

**Root cause of the earlier `materialization_failed`** (log evidence,
`backend/app.log`):

```text
2026-09-26 00:30:42 structured_provider_failure category=transport_failure
  model=openrouter/free response_model=LLMClozeActivity http_status=None
2026-09-26 00:35:15 structured_provider_failure ... http_status=404
2026-09-25 23:29:48 structured_provider_failure
  model=nex-agi/nex-n2.5-mini:free ... http_status=404   (model removed
  from the OpenRouter catalog; absent from the public /models list)
```

Category: **provider request failure** — the review-origin CLOZE generator
runs on the OpenRouter `openrouter/free` router (development_only); its
free-model endpoints intermittently time out at the 30s provider budget and
transiently 404. With bounded retries (2), an unlucky streak fails
generation closed; the reservation is RETAINED for retry by design. Review
start-or-resume takes 31–51s when generation retries occur, so clients need
long budgets (the Web uses 45s). Not causes: provider configuration (same
config later generated successfully), review context/validation contract
(the identical context materialized and executed), or React behavior (the
failure and recovery both reproduce through the raw backend contract).

**Runtime proof (`scripts/e2e_review_leg.mjs`, real React app, real JWT,
real FastAPI, hosted dev Supabase, no authority seeding):**

```text
open Review (server-driven availability)
→ server /next → materialized review CLOZE (meaning_to_concept, AI-generated
  "_____, so here we are, in front of the elephants…")
→ shared renderer → learner text response only
→ persisted Attempt (42b6f3be…) → Assessment on the SAME attempt
  (29751bad…) → learner-safe feedback "Not quite."
→ Continue → authoritative /next → materialized review DICTATION
  (audio_to_text, trusted window [7974, 18881))
→ Attempt (f16cbbc5…) → Assessment (9a555e68…) → feedback
→ Continue → server-reported Review completion ("Review complete")
→ Progress accessible
```

DB authority proof for review session `70af272a-d156-418c-8b6a-89eae03e1642`:
`type=review status=completed`; exactly one Attempt per review activity
(no duplicate submissions); one deterministic Assessment per Attempt; two
committed AssessmentApplications; two ReviewEvents (FSRS rating 1);
ReviewStates advanced to version 2. A second server-side completion was
demonstrated when a previously failed reservation succeeded on authoritative
`/next` retry (no type substitution). Disposable learners removed;
`backend/**`, `deeplingo_app/**`, `mobile_app/**` unchanged.

## 15. Known debt carried (not solved in React)

- Ambiguous Attempt creation after process restart (no reconciliation route)
- Occasional `/next` and review materialization latency (45s budgets + retry)
- Production LLM provider deferred; review-origin materialization currently
  fails closed server-side
- Support-language coverage beyond `vi`
- Celery stranded-processing recovery; DB-to-broker transactional gap
- No learner-facing aggregate ConceptMastery projection (not invented)
- Player position relies on YouTube postMessage/polling; paused-seek
  position reporting remains a provider quirk (same as Flutter 6A-3 note)

## 16. 6B-1A — narrow architecture-hardening closure (2026-09-27)

Earlier runtime results above remain historical. W01 learner cache isolation and
W02 Practice terminal-status interpretation were subsequently reproduced and fixed.
Learner caches/workflows now retire on auth principal change; only public languages
shares an outer cache. Practice completes only from explicit consistent server
status and displays server counts without a feedback increment. No backend, Flutter,
API/schema or dependency change was required.

Current verification: 157 Vitest tests / 17 files, 12 deterministic browser cases,
typecheck/build/exposure audit and 97.8 KiB initial gzip / 115 KiB budget all pass.
New browser proof uses real client wiring with intercepted Auth/API fixtures, not
live accounts or DB/provider proof. No query cache persistence or lint stack added.
See [classification, transitions, semantics and remaining debt](web-authority-hardening-v6b1a.md).

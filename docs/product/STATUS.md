# DeepLingo status

Single status file (see AGENTS.md). Rewritten 2026-10-26; the old 59 KB status, the ADRs, the architecture and
product plans were deleted that day because they described the old direction. They stay in git history:
`git show 2b67a0a:<old path>` (for example `docs/architecture/ARCHITECTURE.md`, `docs/product/STATUS.md`).

## Direction (owner decisions, 2026-10-26)

- Learn a language from real content (YouTube first, later IELTS/HSK practice) so that learners can USE what they learn.
  A speaking-first voice companion guides practice. Web first, then the app per finished feature. English and Chinese,
  learners already at a basic level.
- CEFR is the main scale for learner level and content difficulty; Chinese words stay on HSK and are never converted
  to CEFR. IELTS and HSK are practice modes only, never official-looking scores.
- Keep Gemini Live for voice and keep the existing video pipeline and Gemini-based transcript fetching.
- CEFR calibration (and any CEFR label shown to learners) is deferred until a calibration study passes.
- Learning targets: 10 new words a day by default (the learner can change it); out-of-level words only warn;
  named lists and bulk import are in scope; per-video coverage recommends suitable videos.

## Built (L1), merged to main (PR #2)

Branch `feat/l1-targets` (pushed): `a1abdc6` targets, daily gate, usage ladder and declared level; `1c81b30` named
word lists and bulk import; `c516484` video word profile and personal lexical coverage.

- Four additive migrations are applied to Supabase `learning-app` (`20261026090000`, `…100000`, `…110000`,
  `…120000`); each was rehearsed in a rolled-back transaction first. Three video profiles were built there.
- Tested locally: backend suite (3036 pass, 57 skip, 3 environment failures in a git worktree: one CRLF hash test and
  two tests that need `.env`), import-linter, web typecheck, unit tests, lint, build.
- Verified on the real database: building and caching word profiles for two English videos and one Chinese video.

## Transcript profile freshness (2026-10-27, code written and tested locally)

L2 post-session events (`238c027`) were merged through PR #11 into `main` as `30361a5`.
GitHub quality and deterministic browser checks passed; no outstanding review threads or requested changes.
The owner deferred the human-voice pilot.

Code written on the separate branch `codex/video-profile-freshness`, initially based on `a382ce8`
and rebased onto `origin/main` `30361a5` after PR #11 merged (preserving the L2 code):
lexical profile caches previously checked only the algorithm version. Replacing, adding or removing
segments, changing their timestamps, or correcting a track's language could keep serving old words,
speech rate and personal coverage. A SHA-256 of the ordered text/timing snapshot now identifies the source;
stale or legacy caches rebuild on demand, within the existing recommendation build budget. Unchanged
transcripts reuse the dictionary result. Chinese segmentation, HSK/derived-level rules and learner-known
rules were not changed. No raw transcript is added to the profile row.

Tested locally: ten new regression cases failed before the fix (one unchanged-cache control passed).
After the fix and three additional integration cases, the related profile/coverage/architecture suite
reported **157 passed**. Full backend `python -m pytest -q` on a Git export with synthetic `.env` and exact
historical SQL blobs: **1990 passed, 1 skipped** (29.24s), including architecture/import-linter. The initial
full run had nine environment-isolation failures from injecting synthetic settings into process variables
and one CRLF artifact-hash failure; the runner/export was corrected without editing any existing test or
historical migration. Regression coverage includes English/Chinese replacements, empty text, timing,
language, legacy caches, the recommendation budget and actual personal-coverage service integration.
After rebasing onto the merged L2 code, the complete backend suite was rerun in this session:
**2031 passed, 1 skipped** (49.67s), including architecture/import-linter. Backend source archive
`aec7044250e44da02a4159ee549f5b7b89bbef9b53b8fd6290eb289c1d89c3d8` was prepared from code commit `f507d4f`.

Not verified in a real environment: new column/constraint and PostgREST write/readback, request latency
with long transcripts or large libraries. The new forward-only migration
`20261027041257_video_profile_source_hash.sql` is written but **not applied**. It adds one nullable hash
column, leaving existing rows for lazy rebuilding. Apply it before deploying this backend. The change is
merged through PR #12 as `196870d`; it is not deployed.
No AI/provider calls or development environment writes were made for this fix.

Cache hits now read the current segments in pages to validate freshness; dictionary lookups are still
avoided. This fixes transcript freshness, not semantic segmentation accuracy or Chinese level calibration.
Dictionary changes still use the existing profile-version invalidation mechanism. Next: review this fix
and approve its migration/deployment separately on development `learning-app` and `deeplingo-vm`.
The prepared backend includes PR #11. Realtime stays off, with no new voice or AI budget requested.

## Not verified

- The learner-facing routes and PostgREST repository code have not run against a real learner account.
- Coverage numbers assume the declared level and an empty known set; no real learners yet.
- Chinese coverage is not trustworthy yet (an HSK 1-2 video scores 88% for an HSK2 learner).
- Word-list licences (CEFR-J, NGSL, HSK 3.0) and the legal review of sharing YouTube transcripts.
- The Flutter app may break against the changed contracts (accepted by the owner).

## Merged to main (2026-10-27)

PRs #1 (`refactor/modular-architecture`), #2 (`feat/l1-targets`) and #3 (`chore/b4-2-answer-endpoint`) are merged into
`main` (merge commits `8da2ab1`, `df7bbbc`, `29a752e`). The tree of `main` is the tip of `chore/b4-2-answer-endpoint`
(`1bb2b44`) plus the documentation clean-up on its own branch. The code removed or replaced in that tree:

- Cleanup: one-off scripts, unused dependencies, the unused relevance service, `mobile_app/`, `.opencode/`, the old ADRs,
  architecture and product documents. The CAS v6b2d smoke script, its preflight SQL and its live-harness test were
  deleted (2026-10-27); the CAS behaviour tests of the application stay.
- B1: the AI cost ledger and the acceptance run are gone from the code. The per-learner limit on new video imports stays.
- B3: six-dimension mastery, skill states, the old planner and candidate scoring, and the old review session are gone
  (routes `/learner/me/skills`, `/learner/me/review-queue`, `/learner/me/review-sessions*` and `POST .../learning-sessions`
  are not mounted). The review forecast stays; the Study Plan counts due cards with the forecast's `due_now`.
- B4.1: the AI free-text grader (recall, translation, sentence_build), the semantic Evidence policy and the `Evidence`
  object are gone. `ActivityEvidencePolicy` and `MasteryDimension` stay (stored in activity payloads), and
  `AI_SEMANTIC_ASSESSMENT_MODEL` stays (the production provider guard reads it).
- B4.2: `POST /learner/me/session-activities/{id}/answer` replaces `/attempts` and `/attempts/{id}/assess`. The first
  graded answer closes the activity. The web answers in one step.

## Migrations applied to development learning-app (2026-10-26)

Applied after the owner's approval in chat, to Supabase `learning-app` (`sqlcckgdfxyrepqawahn`). Source filenames
retain their planned versions; the database ledger records the actual execution versions below.

| Source file | Database version | Result |
|---|---|---|
| `20261027110000_graded_attempt_b4_2.sql` | `20261026114217` | Applied; 12 binary assessments backfilled to graded attempts, with zero mismatches |
| `20261027120000_drop_ai_cost_ledger_b1.sql` | `20261026114404` | Applied; removed 2 cost calls and 1 budget scope; the learner import limit remains |
| `20261027130000_drop_mastery_review_session_b3.sql` | `20261026114447` | Applied; removed 7 mastery rows, 42 skill states and 5 materializations; FSRS tables remain |
| `20261027140000_drop_assessments_b4_3.sql` | `20261026115215` | Applied; removed 12 assessments and 12 applications after verifying all grades were backfilled |

Both B4.2 alone and the entire four-migration chain passed a real-database transaction trial followed by rollback.
Before the committed cutover, the old VM API/worker were drained and stopped (no active, reserved, scheduled or queued
jobs). B4.2 was applied first, the new API/worker started and were checked, then B1, B3 and B4.3 were applied. After the
last migration, 12 graded attempts and 12 review events remain; the attempts immutability trigger is enabled and
`submit_graded_attempt` is service-role-only. Replaying an existing submission returned its stored grade without a new
row, both before and after B4.3. There was no existing Quick review session for a real-session snapshot check.

VM `deeplingo-vm` (`asia-southeast1-c`) now runs API and worker from commit `dab9141` plus the one-line lockfile fix
`tenacity==9.2.1` (required by pyiceberg; the first build failed `pip check` without it). Image:
`sha256:361b0db6ba6761adeb3c0869e9072f03e322aba2b27a996f880d979cded5597d`.
The existing Compose project/network, Redis and Caddy route were retained. The worker now consumes the canonical
`celery` queue. The release override is `/home/Lenovo/deeplingo-release-dab9141-p7cuq1e0/b4.override.yaml`; use it together
with the existing acceptance compose and `run.env` for subsequent service commands. It pins the new image and checks
API `/health`, a zero-row database SELECT and Redis PING (the old `/ready` endpoint is not in this source tree).
No pre-B4.2 image remains running. The old image is retained for evidence; it cannot be used as a schema rollback.

Tested locally: full backend `python -m pytest -q` on a Git export with LF and a synthetic test-only `.env`:
1989 passed, 4 skipped. The raw Windows worktree had one CRLF checksum failure and two missing-config failures;
no test or historical migration was changed. Docker build and `pip check` passed on the VM.
Verified in a real environment after the migrations: HTTPS `/health` and OpenAPI return 200, the new `/answer` route
returns 401 without authentication, `/assess` is absent, API dependency health is healthy, and the new worker responds
on `celery`. No AI/provider call was run during the cutover; authenticated L1 acceptance is recorded below.
Web/Flutter hosting deployment was not part of this migration cutover. Database and runtime verification receipts
contain no learner responses or credentials.

## L1 runtime acceptance (2026-10-26)

Code written: fixed the web My words parser to accept `save_source: "import"`, which the L1 list-import API already
returns. Previously a successful HTTP 200 with imported words became a client parse error and the screen could not
load. Added three regression tests in `deeplingo_web/src/features/words/wordsImport.test.tsx`; the display and status
update cases failed before the fix and passed after it. Unknown sources are still rejected. No backend or migration
change was needed.

Tested locally on the updated web: `npm test` 385 passed in 47 files; the production release build (including TypeScript)
passed, inputs `80aada12a876`, dist `11ce7ced67b6`. `npm run audit:build` passed; `npm run check:bundle` passed at
112.5/115 KiB initial gzip. `npm run lint` returned zero errors and the same three existing React Hooks warnings.
`npm run test:e2e:deterministic -- --workers=2` passed all 49 browser tests without changing their assertions or timeouts.
An earlier 8-worker run after the fix had 48 passes and one 60-second timeout in the fake-microphone all-tools helper;
this remains a test-stability concern, not a clean default-parallel gate result.

Verified in a real environment: the local production web build used a same-origin local proxy to the deployed HTTPS
VM API and development Supabase learning-app. Two disposable learners, English/Vietnamese and Chinese/Vietnamese,
completed real sign-in/onboarding, changed the default daily limit from 10 to 1, persisted A1/HSK1 declared levels,
created private named lists, imported three cached dictionary words plus one repeated and one unresolved line,
resolved ambiguous meanings, dismissed the unresolved line and reloaded the lists. Both completed one-question
Quick review batches; each answer's real server receipt was deliberately lost, and reloading resent the identical
submission and recovered the stored result. Pause/resume persisted, the other learner's private list returned 404,
and deleting each list retained its three targets.

Read-only SQL after both flows confirmed, per learner: three saved words (one active, two backlog), one graded attempt,
one submission, one review state at version 1, one review event and one target event. No grade or learner schedule
was seeded. The browser sent no AI-capable request and no response was fabricated. Normal import created shared
Concepts/support links from existing dictionary data; those were retained. The disposable Auth users and their private
rows were removed using identity-checked cleanup. SQL readback confirmed zero remaining Auth/profile/target/attempt/
review-state/target-event/list-item/import rows for those identities and the original 12 graded attempts retained.

### Video, playback and coverage follow-up (2026-10-26)

No further product-code changes were needed. The same production build was used; a fresh fingerprint check confirmed
its source inputs and dist still match the release record (`80aada12a876` / `11ce7ced67b6`). `npm run audit:build`
passed again. Focused local checks in this follow-up:

- Backend: `python -m pytest -q tests/learner/test_video_coverage.py tests/learner/test_word_targets.py
  tests/learner/test_word_targets_api.py tests/learner/test_my_words.py tests/content/test_lexical_profile.py
  tests/content/test_concept_interaction.py tests/learning/test_quick_review_targets_gate.py tests/architecture`
  — 200 passed, with synthetic AI keys only; no live AI credentials or requests.
- Web: `npm test -- src/features/coverage/coverage.test.tsx src/features/video/videoModels.test.ts
  src/features/words/words.test.tsx src/features/words/wordsImport.test.tsx` — 61 passed in four files.
  These are focused checks; the full-suite results above belong to the earlier list-import fix.

Verified in a real environment, with two further disposable English/Vietnamese and Chinese/Vietnamese learners:
imported existing ready videos `0W6PymVdXVw` and `MYQrQvbR8Vk` through the real Library UI, opened the trusted transcript
and prepared Concept sheets, then saved three occurrences per learner into My words. Their cached lexical profiles
already had current version 3. Every API response came from the deployed VM/development database; no response or
YouTube player message was fabricated, no learner grade/schedule was seeded and no AI model request was sent.

Coverage was independently checked against stored lexical token counts and the declared A1/HSK1 level. Saving words
left every target at rung 0/backlog and coverage unchanged. Starting Quick review activated only one target and left
two in the backlog. Correctly answering its question using the meaning previously shown in its Concept sheet raised
coverage by exactly that recognised word's occurrences: English 684/803 to 686/803 (0.852 to 0.854), Chinese 1015/1396 to
1016/1396 (0.727 to 0.728). The recognised target reached rung 1; there were still zero fully-known marks. The question's
context link referred to the learner's own video. Coverage and target statuses persisted after reload, and reopening
Quick review did not activate the remaining backlog that day.

The second learner could not read the first learner's detail, playback, transcript, workspace, Concept or coverage,
or write its watch position/save one of its occurrences: each attempt returned 404 and created no target. Actual
YouTube playback was confirmed for both videos by increasing video time and decoded frame counts inside the real
nocookie iframe. Pausing saved a positive watch position through a real HTTP 200; reloading displayed the resume
notice for the saved position. The browser harness was adjusted for YouTube's Vietnamese controls and automatically hidden
player toolbar; no player implementation was changed.

Read-only SQL before cleanup confirmed per learner: one Library association, three occurrence-sourced targets (one
active, two backlog), one recognised target, one graded attempt, one review state at version 1, one review event and
zero fully-known marks. Sessions were revoked before identity-checked disposable-user cleanup. SQL afterward confirmed
zero remaining Auth users/sessions, profiles, Library associations, workspaces, targets, attempts, review states,
target events or known marks for those identities. Both shared videos remain ready, their Concepts were retained,
and the original 12 graded attempts remain.

### Web deployment and owner pilot (2026-10-26)

Published the corrected web to the existing Firebase Hosting development site
`https://project-c9cce631-2bba-4b32-a76.web.app` (project/site `project-c9cce631-2bba-4b32-a76`), as requested by the owner.
Hosting version `48a9e697b61fabd9`, release `1793027590596000`, published at 22:13:10 Asia/Saigon. The previous release
version was `9576a3eeab969719`; its metadata was retained. No API/worker image, database, CORS origin or tester-IP
allowlist was changed. No commit or push was made; the import-source fix remains uncommitted locally but is deployed.

The Firebase artifact was rebuilt with `VITE_API_BASE_URL=https://34-143-205-183.sslip.io/api/v1/v3` and the existing
learning-app Supabase URL/anon key. The earlier relative-API build depended on a local proxy and was not uploaded.
Source candidate remains `web-80aada12a876`; published dist is `1b5be253c8c5`. Only the three approved public VITE values
were passed to the build. Deployment used an explicit project/site, a snapshot of dist and `--only hosting`; the
tracked Firebase config was retained. The Firebase session was refreshed with a temporary, pinned CLI 15.34.1.

Tested locally for this release: the six evidence-producing gates all passed against current inputs: typecheck,
unit (385 tests), node_helpers (29 tests), e2e_deterministic (49 tests with `--workers=2`), bundle (112.5/115 KiB initial
gzip), and strict release audit. Lint returned zero errors and the same three existing Hooks warnings. The release
manifest reports `ready_for_staging`; its separate full-AI live-qualification status stays `blocked` because no paid-path
budget/qualification evidence was supplied. This deployment does not claim AI qualification or alter those checks.

Verified in a real environment after deployment: fetched all 28 published files over HTTPS and matched every byte
hash to the snapshot. Seven SPA routes returned the expected index with no-cache and the required framing/MIME
headers. Real cross-origin API preflights accepted the hosting origin. A browser then used the actual Firebase site,
VM API and development Supabase directly, without a localhost proxy or fabricated response: both English/Vietnamese
and Chinese/Vietnamese disposable learners passed sign-in/onboarding, settings/reload, named-list import and sense
choice, duplicate/unresolved handling, My words, one-question Quick review, lost-response reload/replay, pause/resume,
private-list isolation and list deletion without removing targets. Both also imported an already-ready video and
opened its transcript/player and coverage on the hosted web. The separate playback/position evidence above remains
from the video follow-up. The hosted smoke sent no AI-capable request, reported zero unexpected requests and zero
page errors; its six dictionary Concepts already existed and were preflighted before creating learners.

Database readback before cleanup confirmed per learner: three targets (one active, two backlog), one graded attempt,
one submission, one review event, review version 1, one Library association and zero lists after UI deletion. Each
browser had sent the same answer twice but stored one grade. The two disposable accounts were identity-checked,
signed out globally and removed; readback showed their private rows absent and shared Concepts/videos retained.
The original 12 graded attempts remain.

The owner chose to try the first pilot personally. The site is deployed and smoke-tested; the owner's pilot feedback
has not yet been collected. The API still restricts access to the existing tester IP allowlist. No additional tester,
invitation, IP grant or provider budget was created. The owner subsequently requested L2 implementation before
completing the personal pilot; the implementation and its current verification are recorded below.

Not verified by these acceptances: Flutter, manual/free-text dictionary lookup, generated examples, fresh video
processing or voice/AI behavior. Dictionary search and arbitrary transcript lookup currently request AI work, so they
were excluded without a provider budget. This evidence covers the listed prepared-content L1 paths; L2 is not accepted.

## L2 voice companion (deployed to development; EN/ZH voice smoke verified)

Owner decisions in this chat: use Gemini Live; only process audio during the session, without saving recordings;
let the learner explicitly choose waiting/backlog words as well as active L1 targets. CEFR calibration remains deferred.

Code written: `/companion/speak` offers owned active/backlog words in the current learning language, up to twelve,
and requires session consent before offering the microphone Start action. It is reachable from My words and a ready
video's detail page. A learner can discuss the selected video or practise selected words without a video. Paused,
fully-known and other-language words are excluded. Changing words or video closes the connection, disposes the mic
and resets consent. DeepLingo does not add audio storage or persist this L2 session's transcripts.

The WebSocket start message now optionally carries `target_concept_ids`. The backend resolves every selector under
the authenticated learner, rejects missing/foreign/paused/known/wrong-language targets before opening the provider,
and reads cached meanings or owned prepared occurrences without an AI lookup. Explicit sense identities are preserved.
Video ownership, language and readiness still pass through the existing context checks. L2 selection does not activate
a backlog target, change review scheduling, mark a word known or promote its rung. This explicit mode ends without the
legacy memory/follow-up writer or another model call. Existing unselected conversation modes retain their contracts.

The realtime instruction is version 3: no assumed Vietnamese identity or A2 proficiency; support language comes from
the learner profile. The companion invites meaningful use of one selected word at a time, asks one follow-up question,
and shows validated hints/corrections. It does not assess CEFR. The client also supports relative API bases for WSS.

Tested locally:

- Full backend `python -m pytest -q`: 2018 passed, 4 skipped, including the architecture/import-linter checks. It ran
  on a source export of tracked plus modified/new files with a synthetic test-only `.env`; no live AI credentials/quota.
  Twenty-nine new backend cases cover real service composition, prompt regressions, explicit backlog,
  ownership/state/language, cached meanings and the Chinese Hint correction below,
  video context/senses, no memory/follow-up writes and refusal before provider open. The two prompt cases failed
  against the old instruction before the fix. A final pre-deploy check found the selected-target catalog wired into
  JAM instead of Companion. A new real-factory regression failed before correction and passed after moving the catalog;
  the complete backend suite was rerun successfully against that corrected source.
- Full web `npm test`: 393 passed in 48 files, including eight new L2 cases. Typecheck passed. Lint returned zero
  errors and the same three existing Hooks warnings.
- `npm run test:e2e:deterministic -- --workers=2`: 51 passed, including English desktop and Chinese 390px L2 flows.
  They use Chromium fake microphone capture/real browser PCM plumbing with synthetic Auth/API/WebSocket responses;
  all external services are blocked. Consent, selected backlog selectors, binary frames, playback delivery, end/cleanup
  and consent reset are checked. Desktop/mobile screenshots were inspected; the consent layout was corrected and
  the complete browser gate passed again on the final source.
- Node helper suite: 29 passed. Production build, strict release audit and bundle budget passed (112.6/115 KiB initial
  gzip). All six evidence-producing release gates passed on final inputs. Candidate `web-65d190ccc7c5`, dist
  `37988a1d805e`; build uses the existing VM HTTPS API and learning-app public Supabase config only. Backend archive
  excludes the synthetic `.env`; backend and web artifacts are prepared locally for review/deployment.

Owner approved deployment to development `deeplingo-vm` and the existing Firebase site, plus at most two Gemini Live
sessions of at most 60 seconds each, using disposable accounts and no audio recordings. That approval was used for
exactly two sessions; it does not authorize further paid voice use.

Verified in a real environment, initial L2 deployment: API and canonical Celery worker used image
`sha256:ee6135dc25f3c7dfaef188150c88f8fd142493134ecc1d127bce3dbe078f72e5`, from corrected backend archive
`9266f8d329b5b38c0c832c2802c48c1ff3f30b065c3a5d4cba9699b27bdc6838`. Queue was empty before cutover and the API's
HTTP/database/broker healthcheck passed. No migration was added/applied. Firebase now serves version
`df4fba4b69b5d219`, candidate `web-65d190ccc7c5`, dist `37988a1d805e`; all 29 published files matched the build's bytes.
Nine SPA routes, security/no-cache headers and the hosting-origin API CORS preflight passed. Tester-IP restrictions,
Celery/Redis and the existing public origins remain in place. No commit or push was made.

The hosted browser used real Firebase, VM, Supabase and Gemini Live (`gemini-3.8-live` on Vertex) without fabricated
API/provider responses. Only two test learners were allowlisted, session limit 60 seconds, daily limit 60 per learner,
one concurrent session. Results:

- English/home: provider ready in about 2.8 seconds, audio output and input transcription received, selected backlog
  word used by the companion, normal learner end after about 19 seconds. Speech input was generated offline with
  Windows speech synthesis in memory; this was not a human-voice quality trial. The browser received 44 audio frames.
- Chinese/video on 390px: provider ready in about 2.8 seconds, Chinese-script output/transcription received (27 audio
  frames), then a policy stop after Hint, about 10 seconds into the browser attempt. The selected word was not observed
  in that short output. This is a partial result, not a passed Chinese conversation acceptance. No spoken Chinese
  learner input was supplied. Only the broad end code `policy` was retained; the specific breach condition was not
  captured in that initial attempt. The separately approved diagnosis and correction are recorded below.

Both attempts sent the selected Concept ID, enforced consent, stopped audio/microphone tracks and reset consent on
changing words; zero unexpected requests/page errors in the actual voice attempts. Earlier Chinese preflight failures
opened no WebSocket/provider session: Home's existing L1 daily activation had made the selected test word active. The
test learner's word was returned to backlog through its own status API, daily limit set to one, and a new baseline
captured before the sole Chinese provider session. This setup issue is separate from the later policy stop.

Before/after readback matched all eight scoped data sets for each voice attempt: saved targets, review states,
attempts, target events, known marks, companion memory, plans and proposals. Neither session wrote memory/follow-ups.
Both disposable accounts were identity-checked, signed out globally and deleted; private-row readback was empty and
shared dictionary Concepts/videos were retained. No audio recording or session transcript was saved.

### Chinese Hint correction and bounded verification (2026-10-27)

The owner separately approved at most two additional ZH sessions of at most 60 seconds each for diagnosis and
verification. Exactly two were used, about 10 and 30 seconds of browser elapsed time. No audio or transcript was
saved. Each used one new disposable learner, current ready Chinese video, daily new-word limit one and a baseline
captured after L1 activation; only that learner was allowlisted, one concurrent session and 60-second session/daily cap.

The diagnostic session reproduced `wrong_language` after one accepted Hint. Existing server trace was captured before
container replacement. In-memory character flags showed the offending nonempty turn had no CJK or Latin letters,
no other non-ASCII letters and no grading pattern. The guard required CJK in every nonempty Chinese turn, so a turn
containing only non-letter characters was falsely classified as a different language. Exact transcript characters were
not retained. Synthetic punctuation/number cases reproduce that condition without recording learner content.

Code written: the Chinese CJK-presence check now applies when the turn contains letters. Grading and forbidden-script
checks still run first; meaningful English-only replies in Chinese mode, Vietnamese, romanization and grading claims
remain rejected. In selected-word L2, Help now names the selected words as JSON data and asks for an exact selected
word in the hint's words/frame/model answer. Existing unselected Help is retained. No schema or web change was needed.

Tested locally: six nonverbal regression cases failed with `wrong_language` before the fix; the selected-word Help
assertion also failed before the cue change. All 13 new cases then passed, including a relay that survives the Chinese
hint/control turn and ends normally, plus unchanged language/grading rejections. Related relay/L2 suite: 55 passed.
The complete backend suite reported above was rerun, including architecture/import-linter, using synthetic credentials.
No existing test was edited or skipped. `git diff --check` passed. The web gates above are from the initial L2 build;
they were not rerun for this backend-only correction.

Verified in a real environment after correction: API and canonical worker now use image
`sha256:c1448afc9cb444c7eeafd3f445d296a241a6f61c82ff80db10dceb95d4f096b1`, archive
`7d3df3fa9852e342682e35831d34267973b2dd64e7021391cda5e15ed856eeaa`. Queue was empty at cutover and API health passed.
The real Firebase/VM/Vertex ZH video session on a 390px browser became ready in about 3.0 seconds, received 60 audio
frames, displayed a Hint containing the selected backlog word and used that word in the companion transcript.
It remained live after Hint and ended normally via End at about 30 seconds. Server trace: `end=learner_ended`,
`breach=None`, one valid Hint, zero rejected calls, 28.3 session seconds and 9.8 output-audio seconds. No unexpected
browser request/page error occurred. Microphone tracks/audio stopped and changing words reset consent. No human or
synthetic spoken Chinese input was supplied; this verifies the selected-word/Hint relay, not Chinese speech recognition.
Firebase remains the initial L2 version above; it was not republished for this backend correction.

Both additional learners had all eight baseline data sets unchanged after their respective sessions. Sessions were
revoked globally before scoped cleanup; all their private rows were absent afterward and shared Concepts/videos
were preserved. Neither session wrote memory or follow-ups. Realtime was disabled again, API remains healthy on the
corrected image, and both approved additional sessions are spent. No commit/push or migration was made.

The site's selection flow is deployed. Further voice use needs a new budget/approval and account allowlist. The
separate full-AI live qualification remains blocked: the bounded EN/ZH smoke results do not qualify every AI feature
or prove human-voice quality, mobile microphone behavior or sustained latency. Provider controls remain process-local;
no durable spend ledger was added. Next: collect the owner's human-voice pilot feedback under an agreed budget before
broadening access. The previously observed ZH Hint interruption has a tested and deployed correction.

## L2 post-session word-use events (2026-10-27, development deployed)

Code written on `codex/l2-session-events`, a new worktree based on `origin/main` `a382ce8`.
The owner approved correct, sense-grounded speaking evidence updating the existing R0–R5 usage ladder,
including words still in backlog, and temporary text in Redis for at most 15 minutes. No audio is stored.
The web asks for explicit per-session consent; older clients do not opt in implicitly.

- After selected-word speaking, an ID-only Celery task checks structured semantic evidence against the learner's
  actual turn and the selected Concept's sense/forms. Server-observed prior help/model answers determine
  `framed_use` versus `spontaneous_use`; copied, truncated, ambiguous or incorrect speech earns no event.
  Observed speech time is retained for the existing durable-use rules. Backlog status and daily activation stay
  unchanged; this creates no graded attempts, official scores, memory or follow-ups.
- A new forward-only migration `20261026200927_l2_session_events.sql` stores session metadata/derived events,
  owner-read RLS and a service-role-only invoker RPC. Evidence/result commit atomically and idempotently.
  Rung projection can retry twice using committed events without another model call. Owner-only export includes
  derived session data. The owner approved exactly one architecture allowlist addition for
  `GET /learner/me/speaking-sessions/{session_id}`; all existing assertions remain.
- Text has an absolute 900-second Redis TTL and is deleted before evidence commit. The optional
  `speaking-analysis` Compose profile adds a separate Redis with no snapshots/AOF/replicas or disk volume.
  The application refuses persistent/replicated Redis. Only UUIDs enter the existing durable broker.
  Web polling shows the derived result after projection and refreshes My words/coverage; End releases the
  microphone immediately. The feature defaults off.

Tested locally in this session: full backend `python -m pytest -q`: **2017 passed, 1 skipped** (46.76s),
including architecture/import-linter, using a Git export with LF and synthetic test-only configuration.
Historical migration bytes and tests were preserved; the only existing test edit is the approved route entry.
The initial sandboxed test run stalled and was stopped without a result; the final elevated local run above passed.
Web: `npm run typecheck`, **405 unit tests**, **29 Node helper tests**, **53 deterministic browser tests**
(including EN desktop and ZH 390px analysis/microphone cases), bundle budget and strict release audit all passed.
`npm run lint`: zero errors, three existing React Hook warnings in container/useSessionRunner.
`npm run manifest:release`: `web-f06503c7e8f9`, `ready_for_staging`, dist `adab326451c9`.
`git diff --check` passed. Local tests used no live AI calls or quota.

Verified in a real environment after the owner's separate approval:

- Supabase development `learning-app`: the migration's DDL/permissions/missing-session path passed inside a
  transaction followed by rollback, then was applied as ledger version `20261027033945` (`l2_session_events`).
  A second rollback trial on the two disposable accounts executed an eligible use, replayed it without duplication,
  checked `projecting` status and absence of a raw quote, checked real owner/foreign RLS and denied client RPC access.
- VM `deeplingo-vm`: Docker build/pip check passed; API and canonical worker run image
  `sha256:d2a370a8b6c6de6a58abe0141ddf1b00a4051aa679bf259112e0bee6cbacf2a9`, archive
  `30bc71773de5e60ee61c18f12cb7730f995c8626e9a8d64de7ed0484726d42db`.
  Queue, active, reserved and scheduled job counts were zero before replacement. The existing persistent broker,
  Compose project, Caddy/tester-IP restrictions and queue were retained; Beat was not enabled. The new Redis has
  AOF/snapshots off, no replicas, only tmpfs mounts and no exposed host port; the application verified this config.
  Use `/home/Lenovo/l2-session-events-p09b79qy/runtime.override.json` with the original acceptance compose/run.env
  for subsequent service commands. Migration must precede this API because learner export reads its new table.
- Firebase now serves version `50c91fe491df8842`, candidate `web-f06503c7e8f9`, dist `adab326451c9`:
  all 29 asset bytes, nine SPA routes, security/no-cache headers and the hosting-origin CORS preflight passed.
- Exactly two real Gemini Live sessions (`gemini-3.8-live`) and two structured analysis calls
  (`gemini-3.5-flash-lite`, 121 and 9 completion tokens, each below the approved 2000-token cap) were used.
  EN/home ended normally at about 35 browser seconds (30.4 server seconds), ZH/video at 390px at about 33 browser
  seconds (27.9 server seconds); no policy breach or unexpected request/page error. Both sent explicit analysis
  consent, received ASR and completed analysis, stopped microphone/audio and reset consent when changing words.
- EN used offline Windows speech synthesis in memory, after a Hint, with an original sentence for the selected
  dictionary sense. The worker committed one correct `framed_use`, projected R0 -> R3 and displayed the supported
  use on the hosted page. The word stayed in backlog; no new-word activation was spent by that event.
- ZH replayed the companion's own first reply from memory as microphone input. ASR/analysis completed, and it
  produced no event/R0 stayed unchanged. This is a copied-speech negative case, not a positive Chinese usage test.
  The hosted probe checked the empty-result message immediately after a separate API poll and did not observe it;
  that UI observation is inconclusive (the empty-result branch passed local unit/E2E tests).
- Both owner result APIs returned 200, the other test account got 404, and unauthenticated access got 401.
  Owned exports included derived sessions without raw text/audio/quotes. Review states, attempts, known marks,
  memory, plans and proposals matched their baselines. Reprocessing both completed IDs returned `not_claimed`,
  without another model call/event. Redis had zero raw-text keys after processing and after trial shutdown.

Realtime is disabled again, allowed-user count zero, API healthy (including public HTTPS health/OpenAPI readback).
Both disposable accounts were identity-checked, signed out globally and deleted. All scoped readbacks, including
speaking sessions/target events, are empty; shared Concepts and videos were preserved. No audio or session
transcript was written to artifacts, logs or durable database rows. No commit or push was made.

The owner subsequently deferred the human pilot. The L2 change is being submitted for review on
`codex/l2-session-events`; Realtime remains disabled.

Not verified: real human speech, positive Chinese word-use evidence, independent-use/R4 in a real session, and
longer learning outcomes/model calibration. The separate full-AI live qualification remains blocked; these bounded
trials do not qualify every AI feature. Next: owner human-voice pilot under a new agreed budget/account allowlist,
then review/commit/PR when requested. The approved two Live sessions and two analysis calls are spent.

## L3 video learning loop (2026-10-27, code written and tested locally)

Owner decision in chat: L3 connects choosing a video, saving words, speaking with them and viewing progress.
The human-voice pilot remains deferred. Code is on the new branch `codex/l3-video-learning-loop`, based on
`origin/main` `196870d` (merged L2 PR #11 and cache-freshness PR #12).

- New lazy-loaded `/library/videos/:libraryItemId/learn` shows a Watch action, words/phrases from prepared
  transcript occurrences, meaning/save actions, video-scoped speaking and current stages of the saved words.
  Chinese selectors use Unicode codepoints. Context meanings and Concept identity are resolved by the server.
- Saving an occurrence/lookup now links the resolved saved Concept to that owned Library item. The additive
  `learner_video_words` table uses composite foreign keys to both the owned Library video and owned saved word,
  owner-read RLS and service-role writes. Removing a saved word or Library item cascades its private links;
  shared content is retained. Global dictionary saves do not invent a video source.
- Existing `GET /learner/me/words` accepts optional UUID `library_item_id`, checks ownership before reading words
  and loads Concept details only for linked IDs. Global reads and daily activation rules stay as implemented.
  No backend route/architecture allowlist or existing automated test was changed. Owned exports include links.
- Speaking from L3 lists saved active/backlog words of this video, requires fresh word choice and audio/text
  consent and uses the existing L2 relay. The legacy unscoped L2 links still work. Returning to the video carries
  only a derived session reference in browser history; pending owned analysis can finish and refresh server rungs.
  Reloading reads progress from the server. Watching/saving gives no new word-use credit; progress labels describe
  the word's current stage across practice, not a score for finishing this video. A different learning language
  requires an explicit profile change before speaking. No new audio/transcript storage was added.

Tested locally in this session: backend full `python -m pytest -q` on an LF export with synthetic `.env` and exact
historical SQL blobs: **2044 passed, 1 skipped** (61.79s), including architecture/import-linter. Related learner,
export and architecture tests: **130 passed**. A scoped-read regression failed before filtering the Concept read
to linked IDs and passed after. Final source archive:
`da770cefc2186a20b27fae6a23ad047ec4c051d9d5dcb602046a2400da25287c`.

Web six release gates passed: typecheck, **416 unit tests**, **29 Node helper tests**, **55 deterministic browser
tests**, bundle budget and strict release audit. Initial full unit runs caught two old LookupSheet failures from
an unconditional Router hook introduced in the new save navigation. A new routerless regression also failed before
the fix; only the context-dependent link was extracted, and all old tests were preserved. Final lint: zero errors,
three existing Hook warnings. EN desktop and ZH 390px full journeys use mocked Auth/API/Live plus Chromium's fake
microphone: Library -> meaning -> one selector-only save -> explicit speech consent -> pending result -> refreshed
server rung -> reload, with no extra saves/sockets or unexpected requests/page errors. Mobile has no overflow.
Visual inspection of the generated mobile screenshot passed. Manifest: `web-e012cde6d7de`, `ready_for_staging`,
dist `cb4afbdb8762` (32 files). Separate live qualification remains blocked.

Not verified in a real environment for this addition: new table/RLS/FKs, save/retry and scoped readback, hosted
L3 navigation and cache latency. Cache migration `20261027041257_video_profile_source_hash.sql` and L3 migration
`20261027070826_video_learning_words_l3.sql` are written but **not applied**. Both must precede the new backend:
its exporter reads the L3 table and video saves write links. Deploy backend/worker before the new web client.
No new deployment, migration, learner account or AI/provider call was made for L3. The owner approved PR finalization and the bounded development rollout; it is now being submitted.

Next: obtain approval to submit/merge the L3 PR and roll out both migrations on development `learning-app`,
API/worker on `deeplingo-vm` and the existing Firebase site. Proposed verification uses at most two disposable
learners, three existing video caches, no AI/Live calls and keeps Realtime off. Positive Chinese semantic use,
human-voice quality, calibration and large-account/long-video performance still need separate verification.

## Open decisions (owner)

- Plan "B" (owner decided 2026-10-26): B1, B3, B4.1, B4.2 and B4.3 are done in code. B2 (drop Celery/Redis/Beat) is NOT
  done: Celery stays.
- Folding modules 6 -> 3, after B4.3.
- What the Flutter progress screen shows once mastery is gone (the Flutter app still calls removed routes).
- UI technology for web plus app; who rates calibration samples; future recording/storage/retention; voice budget.
- Chinese compound levels and whether to show coverage labels for Chinese.

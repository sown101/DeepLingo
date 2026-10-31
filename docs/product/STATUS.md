# DeepLingo status

Single status file (see AGENTS.md): the current state, not a log. Evidence of each round (commands, counts, hashes,
deployment receipts) lives in the commit message and PR description, and the long per-round version of this file stays
in git history: `git show 2208706:docs/product/STATUS.md`. The pre-redesign ADRs, architecture and product plans:
`git show 2b67a0a:<old path>`.

## Direction

What the product is, its requirements and the owner's decisions are in [PRD.md](PRD.md). This file records only where things stand.

## Where the product stands

Phase 1, Phase 2 and the Phase 3 items below are merged into `main` (`8f13cc3`, 2026-10-30): stored-sentence cloze review (FR-5.3),
transcript grammar (FR-8.2), the Chinese coverage warning, the grammar review bank (FR-8.3), notebook topic proposals confirmed by
the learner, Flutter Home/Progress and the backend CI workflow. `main` runs on the development environment (below). The web Vietnamese interface now covers every screen (below). The Home greeting can be read aloud with the device's own speech (a button; nothing is sent anywhere); the agent's own voice for it is not built (it costs AI budget and needs the owner's choice). Not done: Flutter features
other than Home/Progress, Quick review and the grammar review candidate below, and everything that needs the owner or real learners (below).

Flutter Home/Progress is **code written**, **tested locally** and merged into `main` (PR #38; the Flutter app was not built or deployed). Home reads the server greeting and at most three suggestions,
with the activity-calendar streak secondary. Progress reads word stages/review dates and cursor-paginated derived speaking
history, with language/video filters, retry, stale-data notices and bounded polling. It does not compute grades or write word
stages. The old skills/mastery UI and repository have been removed after the owner approved the named files and test changes.
Practice and the remaining Flutter features have not been migrated. No hosted environment has been changed.

Flutter Quick review, group (a), is **code written**, **tested locally**, and merged into `main` at `ddcc113` (PR #50).
Familiarize reads eligible saved words, notebook membership, skips and stored examples without grading or schedule writes;
Review uses the existing server-graded MCQ/cloze endpoints, continues across batches, filters by notebook and supports
removing/restoring words. A pending answer is persisted before sending and replays the same submission ID and body after
a lost response or app restart; account changes clear private state and suppress late responses. Chinese cloze uses Hanzi,
without a pinyin conversion. Flutter's localization delegates follow the support language; a catalog test checks the exact
Vietnamese web strings and prevents untranslated UI literals in this screen. Legacy Review code/tests remain for the
unmigrated activity infrastructure, but the Review route now opens Quick review. Groups (c) and (d) have not started.
This Flutter flow has not been **verified in a real environment**; no dev API, provider, migration or deployment was used.
The existing Watch screen does not consume the `at` timestamp: the context link opens the source video, without jumping
to its sentence. This media limitation remains outside the Quick review migration.

Flutter grammar review, group (b), is **code written**, **tested locally**, and merged into `main` at `4b8b87f` (PR #51).
The separate Grammar entry preserves the notebook/question-type selectors when returning to vocabulary review and does not
read notebooks while in grammar. The initial catalog has no questions; Start sends level and optional topic/grammar keys.
Only the server grades the four-field answer and supplies the correct option, explanation and private per-point totals.
Unknown response outcomes lock the original selection and resend the same attempt ID, option and bank hash. A 409 conflict
or changed bank never silently replaces those selectors; choosing another set explicitly reloads the catalog. Account changes
clear private grammar state and ignore late responses. Unavailable/unapproved banks and non-Vietnamese support show the
content-preparation message. The existing Flutter localization delegate uses exact web strings with a new catalog guard.
No existing test has been modified. This candidate has not been **verified in a real environment**; no dev environment,
AI/provider call, migration or deployment was used. Groups (c) and (d) remain unstarted.

Flutter app locale, navigation, Home and Progress are **code written** and **tested locally** on a branch from
`origin/main` at `35e385c`. `MaterialApp` selects Vietnamese only for support language `vi`, otherwise English, using the
existing `ReviewStrings` delegate. Quick review and grammar inherit that locale; their redundant local overrides are gone.
Navigation, Home and the single Flutter Progress screen use English keys with the exact web Vietnamese catalog; 17 missing
keys were added only to web `vi.ts`. Language names remain `English` and `中文`, as on the web. Server greetings, suggestion
reasons and learning content remain unchanged. English-default Home, Progress and router tests remain unchanged. Only text
expectations in the existing mocked Home/Progress integration case were updated with the owner's explicit approval.
This locale change is not **verified in a real environment** against the hosted API. Other Flutter screens and groups (c)/(d)
remain outside this change; no shared environment, backend, provider, migration or deployment was changed.

Flutter notebooks and Profile, group (c), are **code written** and **tested locally** (started by Codex, finished after its usage limit). Notebooks: list, create, batch import
(at most 50 lines and 8,000 characters per request), one confirmation per proposed topic group (the proposal and the apply calls are separate and nothing is written before
the learner confirms), words above level acknowledged only on an explicit press. Profile: language and declared level (the server's answer is used at once), withdraw or give
voice consent, see and delete personalisation signals, download the data through the system save dialog (native Android and iOS code, no new package), and delete the
account by typing DELETE. A response that arrives after an account switch is ignored and the previous learner's locale is not kept. My words shows the server's stage
instead of mastery. Ten keys were added to the web `vi.ts` (owner-approved exception). Three existing test cases changed with the owner's approval (Mastery 80% became the
server stage; copying the export to the clipboard became the save dialog, and its failure case). `flutter analyze` clean, `flutter test` 428 passed, and a device run on
a task-owned Android emulator at 320dp with 2x text in Vietnamese and English (all HTTP through MockClient, including the real system save dialog and the written file).
2026-10-31, **verified in a real environment** on the development API (through an SSH forward, from a task-owned Android emulator, one disposable learner, deleted afterwards): sign-in, My words with the saved words, creating a notebook, batch import (2 words needing a sense choice, 1 not in the dictionary), Profile, giving and withdrawing voice consent, saving the profile. Not exercised there: the topic proposal (an AI call), the data download, account deletion, and the answers to a sense choice. The iOS code (document picker) was not built or run.

Flutter Agent (d1), the voice screen, is **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 421 passed). It follows the web's current protocol: the help ladder step on the Hint button, Ideas, Explain and Sound natural controls and cards, the learner's one voice consent read from and saved to the server (the Start button stays hidden until it is granted), an optional notebook as the topic, the session summary, and the word-use update read after the session (polled for up to 15 minutes), in Vietnamese with the web's strings. 2026-10-31, **verified in a real environment** on the development API (task-owned Android emulator, one disposable learner, deleted afterwards, microphone permission granted): the consent card and its saving, the notebook list as the topic, the WebSocket handshake, and the server's refusal "Luyện phản xạ chưa mở cho tài khoản này" (Realtime is off) with the topic kept and the consent not asked again. That run found and fixed a defect: the refusal line made the consent and topic block be rebuilt, so consent was read again and the card flashed. Not verified: an actual voice conversation (needs Realtime turned on for a test learner and an approved AI budget), hearing the agent on a device, Ideas/Explain/Sound natural and the summary against the real server (covered only by fake events), and the iOS microphone path. Not started: (d2) Talk about this part on the video screen, (d3) the agent icon on other screens (layout still to be decided). The text conversation and companion memory screens still use the old contract (companion memory was removed from the server on 2026-10-30).

Flutter Watch screen, first slice (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 461 passed). The app now keeps the saved watch position as the web does: it reads the workspace (`GET /workspace`), continues there when the learner has not started or offers "You were at" when they already have, saves at most every 10 s while the position changes and at once on pause, in the background and when leaving (a failed read never overwrites the saved position; a practice tool keeps the position it returns to, and closing it returns the player there), and opens at a given time from a link (`?at=ms`, "See in context"). Looking a word up and each checked Dictation answer are reported to the practice log (best effort, one id per event). The video page shows "Continue mm:ss". Not run against the real server (an account needs a prepared video, which means a transcript made by the server's models) and not run on a device. Still to do on the Watch screen, in this order: the study part and its preparation, the part's questions, grammar explanations, the session summary and coverage, then the agent button on the Watch screen (d2).

Flutter Watch screen, fifth slice (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 497 passed). Finish: with a study part chosen, "Finish" pauses the video and asks the server for a summary of the session, counted from its own practice log (Dictation, Shadowing, questions, words looked up); the summary opens in a sheet (so it never pushes the video off a small screen), says where the learner reached, and "Next" studies the part the server points to and moves the video to its start. One request id per Finish until it succeeds, so a retry is stored once; with no part chosen the server's refusal says to choose one. Practice only. Not run against the real server or on a device. Still to do: the coverage card on the video page, the agent button on the Watch screen (d2), then the Library, JAM and Shadowing.

Flutter Watch screen, fourth slice (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 491 passed). Grammar explanations: the Translation row now also has "Look up a word" and "Grammar explanation" (what selecting words in the transcript does) and "Analyse the whole sentence". A grammar pattern in the transcript (an occurrence with a `grammar_key`) opens its explanation instead of a word sheet. The sheet reads the explanation from the server once per choice, shows the sentence structure, the grammar and the important words, says whether a model wrote it ("AI explanation, unverified") or it is prepared content not yet approved, can widen a selection to the whole sentence and retries a failure; closing it never resumes the video. Grammar is not a word lookup, so it is not written to the practice log. Not run against the real server (the explanation is made by the server's model, an AI call) or on a device. Still to do: the session summary with coverage, the agent button on the Watch screen (d2).

Flutter Watch screen, third slice (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 482 passed). A Questions tab beside Transcript, Dictation and Shadowing: a few comprehension questions about the study part (read again every 5 s while the server prepares them; a note says why when there are none), the app sends only the chosen option with one event id per option (a failed check can be chosen again and is stored once), and the server's answer shows right or wrong, the sentence in the video the answer comes from, an explanation, and a button that plays that sentence. Practice only. The web leaves "Not quite. The answer is …" untranslated, so it is English on both clients. Not run against the real server or on a device. Still to do: grammar explanations, the session summary with coverage, the agent button on the Watch screen (d2).

Flutter Watch screen, second slice (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 470 passed). The study part: the learner chooses the first and the last sentence (either order) and the app saves it by segment ids; the bar shows its time range, sentence count and how far its words are prepared (the app reads again every 5 s while the server prepares them, and offers Try again for a failed retryable, unavailable or busy preparation); the part's rows are marked, "Play part" plays it, and Dictation and Shadowing practise the part (or the whole video when there is none), starting at the sentence being watched. A refused part says why (too long, transcript changed, or could not be saved). Strings use the web's Vietnamese catalog; the two region error messages "That part is too long…" and "The transcript has changed…" have no key in the web's `vi.ts` yet, so they show in English on both clients. Not run against the real server or on a device (same reason as the first slice). Still to do: the part's questions, grammar explanations, the session summary with coverage, and the agent button on the Watch screen (d2).

Flutter Practice, migrated and cleaned (2026-10-31): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 432 passed). Known check and word example practice now answer in one step (`POST /session-activities/{id}/answer`, the server grades it; the submission id is saved first and a lost response is recovered by resending the same id), as Quick review already did; before this, their answers went to `/attempts` and `/assess`, which the server no longer has, so they could not be submitted. A conflict on the same submission id with a different answer is the `SubmissionConflict` the screen already handled (it was mapped from the old `/attempts` path only). **Deleted** (the server removed the video learning-session creation route and the web removed the page): the video Practice screen route and button, the `/video` placeholder page, the unused `/review/session/:id` route, the receipt and complete steps of the pending-answer store (an old record that still has an `attempt_id` is read and the key dropped) and the tests of that code. The plan card's video item now opens the video, as on Home. Not run against the real server: known check and example practice need the server to generate a question with its model (an AI call, not made); the one-step answer itself is the endpoint Quick review already uses.

Flutter Agent, one place (d3): **code written** and **tested locally** (`flutter analyze` clean, `flutter test` 429 passed). The agent is now one `/agent` screen with a Conversation and a Live voice mode, as on the web; an agent button on the main screens opens a small panel over the lower part of the screen (it asks the server nothing until the learner presses Start talking) with a link to the full conversation; the old `/companion`, `/companion/realtime` and `/companion/speak` links redirect. The companion memory screen, its API calls and its models were deleted, and so were the tests of that code (owner-approved: they tested only removed code). The text conversation uses the web's Vietnamese strings and the web's error messages. 2026-10-31, **verified in a real environment** on the development API (task-owned Android emulator, one disposable learner, deleted afterwards): the agent button on Home and Library, the panel waiting for the learner, an old link landing on `/agent?mode=voice&entry=home` in Vietnamese. Not verified: the opening reply of a text conversation with the real model (an AI call, not made), the panel while a video plays (the video player screen has no agent button yet; it belongs with (d2)).

Chinese video coverage keeps its label and percentage with the visible warning "ước tính tiếng Trung chưa được hiệu chuẩn"
beside it in the detail card and Library. The warning uses the language of the server's coverage response; the calculation
and recommendation order are unchanged. This is **code written**, **tested locally**, not **verified in a real environment**.

FR-8.2 transcript grammar is **code written**, **tested locally** and merged into `main`.
Trusted grammar annotations now reach Watch. Learners choose lookup or grammar before selecting text, or analyze the
whole sentence. Three short sections prefer repo-authored Vietnamese drafts; on-demand AI fallback has a shared
source/language/version cache and an unverified label. Grammar requests do not record lookups, word state, rungs or FSRS.
The owner approved the new endpoint, its exact canonical allowlist entries and the cache migration. The migration and the code
are on the development environment since 2026-10-30; no live AI call was made, so the explanation itself is not **verified in a real environment**.

| Step | What it does | PRs |
|---|---|---|
| L1 | Intentional saves enter FSRS eligibility immediately; legacy backlog reads as active, lookup-only/paused/known words stay out of Quick review. No daily new-word gate. Usage ladder (R0-R5), topic notebooks with bulk import and multiple membership, per-video vocabulary coverage (always an estimate) | #2, #26, #30 |
| Profile | Change learning/support language and declared level in Profile; optional level in onboarding. My words keeps Pause/Resume and only reminds about an unset level | #29 |
| Review | Read-only Familiarize cards; server-graded Review continues across batches, due before newest saves, with a notebook filter. FR-5.3 local candidate adds stored cloze sentences, a choice/cloze selector, Hanzi-only Chinese answers, recall/R2 and the existing recall FSRS mode; repeated submissions apply once | #30, #31; FR-5.3 local candidate |
| Agent | One /agent entry for existing text, voice and word-selection modes; floating launcher, Ctrl/Cmd+L and a panel beside/below the current page. Existing consent, word selection, JAM and memory stay. Watch Companion tab remains for its study-region/tool integration | #28 |
| L2 | Voice companion on Gemini Live: the learner picks saved words, consents per session, speaks; no audio is stored. After the session an ID-only worker task checks the learner's actual speech against the selected sense and updates the usage ladder (optional, off by default; temporary text lives in a non-persistent Redis for at most 15 minutes) | #7, #11 |
| Freshness | Cached video word profiles carry a SHA-256 of the transcript text and timing and rebuild when it changes | #12 |
| Transcript grammar | Trusted span or whole-sentence explanations in three sections; curriculum-draft/AI labels, shared content cache, no learner-state write | FR-8.2 candidate |
| L3 | Web Learn page/cards/links retired; links to video context use Watch. Backend L3 and learner_video_words remain for existing video-scoped selection | #14, #16, #27 |
| L4 | `/learning-progress`: word stages, scheduled-review counts and cursor-paginated speaking history (metadata and derived events only) | #19, #20 |
| Cleanup | Plan "B": B1 (AI cost ledger), B3 (mastery, skills, old review session, planner), B4.1-B4.3 (AI free-text grader; one-step `POST .../session-activities/{id}/answer`; assessment tables) are removed from code and database. The per-learner limit on new video imports stays | #1, #3 |

Not done: B2 (drop Celery/Redis/Beat). Celery stays.

Agent notebook topic proposals are **code written**, **tested locally** and merged into `main` (PR #41): learners select up to 50 own saved words,
request up to five proposed topic groups and confirm each group with one click. Viewing/dismissing a proposal never
writes notebooks. Confirmation creates or reuses an own same-language notebook by name and adds membership through
the owner-approved draft RPC, preserving existing members, word status, FSRS and rungs. Existing list/row limits remain.
The two endpoints and exact architecture allowlist additions were approved by the owner. The migration
`apply_notebook_topic_proposal` and the code are on the development environment since 2026-10-30; the confirmation step ran there with
a disposable learner (notebook created, second confirmation added nothing, an unknown word refused). The proposal step, which calls
a model, was not run, so its quality is not **verified in a real environment**. Backend pytest: **2197 passed, 1 skipped**; architecture: **102 passed**;
web typecheck, **509 tests** (two workers), lint (0 errors/3 existing warnings), build/bundle **114.3 / 115 KiB**,
deterministic browser **78 passed**, Node helpers **30 passed**. Automated checks use fake AI and storage.
The first unbounded web run timed out in an existing Agent-shell test; it and the full suite passed with two workers,
without changing that test. The only old test edited is the exact owner-approved endpoint allowlist/contract addition.

Phase 2 (agent in context) is **code written**, **tested locally** with fake AI, Azure and database, and deployed to the
development environment on 2026-10-30 (below). After the deploy only checks that need no learner, AI or Azure call ran in the
development environment: API health, the new routes answer 401 without a token, the new tables are reachable. No learner flow, voice,
Azure or Gemini path is **verified in a real environment**.

| Part | What it does |
|---|---|
| Consent and signals | One revocable voice consent, enforced by the server before every voice session; closed-code personalization signals (interest, goal, error kind, pace, turn length) the learner can view and delete in Profile; the old free-text companion memory is no longer read or written |
| Agent choice of words | In a free conversation the agent picks up to 12 due words of one notebook (topic); the learner may change the topic; the word-selection screen is gone |
| Every conversation counts | Saved words said in any consented conversation are checked (form match, then model for meaning); assistance is derived from what the agent said before each turn; paused words count |
| Help and summary | Server-owned Help ladder, Ideas, Explain, Sound natural, "I don't know" detection; end-of-session summary with counts, words to reuse, weak words and fixed grammar notes |
| Watch and Home | Agent knows the segment being watched (chain re-checked), video pauses when the learner speaks and waits for Resume; Home is a greeting, at most three suggestions and a small streak counting every speaking session |
| Pronunciation | Per-turn audio held in memory only, scored once by Azure against the learner's own words; weak words only, no score |
| Cleanup of the old memory path | The turn-based and realtime companion no longer have any memory code (ports, prompts, ticket fields, `remembered`/`memory_status` messages, quality-eval cases); the end of a conversation only adds follow-ups |
| Vietnamese UI | The interface follows the support language (Vietnamese catalog, about 800 strings, loaded as its own chunk). English text is the key; composed sentences are whole sentences, and labels, error messages built in code, `aria-label`s and captions go through the catalog. A test fails on a missing translation or on Vietnamese typed into a screen. Deliberate exceptions: the privacy notice (Vietnamese legal text awaiting review, Q8), the Chinese coverage warning (the owner's exact wording), the grammar bank content (Vietnamese only) and text returned by the server |
| Account | Self-service account deletion (typed confirmation); export carries consent, signals and speaking sessions |

Migrations applied to the development database on 2026-10-30 (ledger names `agent_consent_signals`, `speaking_activity`,
`transcript_grammar_cache`, `quick_review_cloze`, `drop_companion_memory`, `grammar_review_results`, `apply_notebook_topic_proposal`). The last one, applied after the new code was running
and with the owner's explicit go-ahead, dropped `v3.learner_companion_memory` (4 rows) and `v3.learner_companion_settings` (3 rows)
and removed the memory table from the retention purge; checked afterwards that both tables are gone.

## Development environment (as last recorded)

Not production. Only the owner's tester IPs reach the API; Realtime (voice) is off and the allowed-user list is empty.
The API answers 403 from any other address. The list is the `@tester remote_ip` line of the VM's Caddyfile (`public-acceptance.Caddyfile`); on 2026-10-31 one address was added at the
owner's request (the previous Caddyfile is kept beside it as `.before-ip-change`). When an address changes, the site loads but the API is refused, so the app looks broken.

- Supabase `learning-app` (`sqlcckgdfxyrepqawahn`): the previously recorded migration set was applied, including
  the four cleanup migrations (ledger `20261026114217`-`20261026115215`), L2 events (`20261027033945`), profile hash
  (`20261027075441`) and L3 video words (`20261027081152`). Each was rehearsed in a rolled-back transaction first.
  The database ledger versions differ from the file-name versions; trust the ledger.
- VM `deeplingo-vm` (`asia-southeast1-c`): API and Celery worker run image `deeplingo-main:8f13cc3` built from `main` at `8f13cc3`
  (dependencies and environment unchanged; the image also carries `content/grammar_review`); API
  `https://34-143-205-183.sslip.io/api/v1/v3`. The override is `/home/Lenovo/main-release-8f13cc3/runtime.override.json`, used with the
  existing acceptance compose and `run.env`; the previous overrides (`/home/Lenovo/phase2-release-bfb01fa/` and
  `/home/Lenovo/l4-release-8f0r4s/`) are kept for rollback, but an image cannot undo a schema change. The VM is reached with `gcloud compute start-iap-tunnel` plus OpenSSH.
- Firebase Hosting `project-c9cce631-2bba-4b32-a76` serves the web build of `9b928df` (31 files, dist sha256 `daf80b7e693a`).
- Flutter (`deeplingo_app`) was not deployed or updated.

## Tests (tested locally)

Flutter app locale: static analysis is clean and the full Flutter unit/widget suite passes, including unchanged English-default
Home, Progress, router, Quick review and grammar tests. New locale/catalog regressions fail against the original production
source, then pass with the change. New 320dp/2x regressions also caught ellipsized Home action labels before the layout fix;
Home now keeps its row at normal text size and stacks buttons with wrapping labels at large text sizes. Mocked Android
runs cover vi/en navigation, Home, Progress and speaking history at 320dp/2x, with screenshots visually checked. The existing
Home/Progress integration scenario also passes with only the owner-approved text expectations changed. The isolated AVD
is removed afterwards; other running emulators are untouched. The navigation capsule keeps its existing 1.3x text cap.
Hosted API, iOS and real-device checks are outside these mocked checks. Commands and evidence belong in the PR.

Flutter grammar review: `flutter analyze --no-pub` is clean and the full `flutter test --no-pub` suite passes.
The new grammar widget/localization regressions were observed failing before implementation and passing afterwards.
A mocked Android `flutter drive` scenario passes at 320dp with 2x text, covering filtered Chinese questions, lost-response
replay, separate attempts, a changed-bank 409 and the English-support preparation state; five screenshots were visually
checked. Scoped backend grammar/learner-surface contract tests pass with fake providers and storage. No existing test
was changed. Hosted API, iOS and real-device checks were not run; commands and evidence belong in the PR for group (b).

Flutter Quick review: `flutter analyze --no-pub` is clean; `flutter test --no-pub` passes the full unit/widget suite.
The new widget regressions fail against the production Flutter source at `6f914ab` and pass with this candidate;
the localization guard was also observed rejecting a missing web translation. A mocked Android `flutter drive` scenario
passes at 320dp with 2x text, including read-only examples, notebook filtering, MCQ lost-response replay and Hanzi cloze.
The three screenshots were visually checked. The owner approved changing only the existing router entry test;
all other existing tests stay unchanged. Native media/Watch context seeking, iOS, the hosted API and the old live
product-loop integration tests were not run for this group. Full commands and evidence belong in its PR.

Phase 2 completion merged with `origin/main` at `4356a70` (2026-10-30, isolated worktree, fake AI/ticket settings): backend
`python -m pytest -q` **2305 passed, 1 skipped, 1 failed** (`test_failed_reviewed_artifact_preserved_byte_for_byte`: a Windows checkout turns
the old migration's LF into CRLF; the Git blob matches the expected hash and Linux CI is the reference). Web `npm run typecheck` clean,
`npm test` **510 passed** in 59 files, `npm run lint` 0 errors (3 existing Hooks warnings), `npm run build` and `npm run check:bundle`
**114.5 / 115 KiB**. `npm run test:e2e:deterministic -- --workers=2`: **80 passed** after the owner-approved change to `transcriptGrammar.spec.ts` 
(it now answers the Watch screen's `GET /learner/me/agent/consent` like the other specs; before it, 2 cases failed on that request). Not verified in a real environment.

Flutter Home/Progress: static analysis and the full unit/widget suite pass with mocked services; regression cases failed
against the old screens before implementation. A mocked Android emulator smoke through the real app wiring also passes;
Home and Progress screenshots were visually checked. This is not **verified in a real environment** for the hosted API.
The two existing live product-loop tests have updated Home/Progress
expectations but have not been rerun, and their remaining Review/Practice flow is still legacy. Commands and evidence are in the PR.

FR-5.3 candidate includes `origin/main` at `d0f871f`; checks ran on 2026-10-29/30 in an isolated worktree:
backend `python -m pytest -q` **2206 passed, 1 skipped** (including first-card/due-card cloze cases);
`python -m pytest -q tests/architecture` **102 passed**
(including import-linter). The checkout preserves Git's SQL bytes; the process uses fake AI/ticket settings, no live keys.
Web `npm run typecheck`, `npm run build` and `npm run check:bundle` pass (**114.3 / 115 KiB** initial gzip JS);
`npm test` **509 passed** in 59 files; `npm run lint` **0 errors, 3 existing Hooks warnings**;
`npm run test:e2e:deterministic -- --workers=2` **78 passed**, with every external service mocked;
the four Node helper suites **30 passed**. Recall-event and Unicode-boundary regressions were observed failing before their fixes and passing after.
Existing tests were not modified. SQL was reviewed as a draft; its new RPC body was not executed against a database.
The strict release audit was not rerun for this stage. Full commands, test-change reasons and earlier evidence are in the PRs.

FR-8.2 candidate checked on 2026-10-30 in its isolated worktree: `python -m pytest -q` **2204 passed, 1 skipped**;
`python -m pytest -q tests/architecture` **102 passed**. Web `npm run typecheck`, `npm test` **510 passed** in 59 files,
`npm run lint` **0 errors, 3 existing warnings**, `npm run build`, `npm run check:bundle` **114.6 / 115 KiB**, and
`npm run test:e2e:deterministic -- --workers=2` **78 passed**, including English and 390px Chinese grammar flows.
The annotation regression failed before the projection fix and passed after it. Only the two owner-approved route
allowlist entries changed an existing test; other tests were added. The new SQL table has not been tested on PostgreSQL.

"Backend Quality" is **code written** and merged into `main` (PR #34): Linux, Python 3.13, `requirements.lock`, a fake `.env`,
and the full `python -m pytest -q` in an isolated network namespace. Checkout preserves the original SQL bytes.
Its configuration and SQL hash were **tested locally** during implementation; the full suite has passed in GitHub Actions
on the branch and on `main`.
This verifies the CI runner, not application behaviour in development/production.
The owner's approval of this configuration is recorded in PRD Q9; full workflow and branch CI evidence are in PR #34.
"Web Quality" and "Web Full Product E2E" stay as they are.

The grammar review bank (FR-8.3) is merged into `main` (PR #40): an offline validator, 32 AI-authored questions in DeepLingo's own
catalogue (Q16; English A1 and Chinese HSK1, four points and sixteen questions per language, explained in Vietnamese), a separate
Grammar section in Review, server grading from stored answers and private per-point results. The owner approved eight samples (one
per point) and accepted the 32-question batch on 2026-10-30; the approval is bound to the content hashes. Results are in the learner
export and cascade when the profile is deleted. Word assessment, FSRS and rungs are not used. Automatic checks do not establish
linguistic correctness or complete level coverage. The migration `grammar_review_results` is applied on the development database.

## Verified in a real environment (development, disposable learners, then deleted)

- L1: sign-in and onboarding, targets, named lists and import, Quick review including lost-response replay, video import
  and playback, coverage changing after a recognised word, isolation between learners, hosted web smoke (English and Chinese).
- L2: two bounded Gemini Live sessions per round (English home, Chinese video 390px): selected backlog word, Hint,
  consent and cleanup; a Chinese Hint false-positive was diagnosed and fixed. Post-session analysis: one correct English use
  moved R0 to R3; copied companion speech earned no event (Chinese).
- L3: three English sessions in the video-scoped loop (correct use R0 to R3; wrong meaning and copied model answer earned
  nothing); API ownership, RLS and export of video links.
- L4: four synthetic history rows through the real API and hosted web in English and Chinese (pagination, filters, A to B
  isolation). No AI call.
- 2026-10-30, `main` at `8f13cc3`: a disposable learner (created and removed through Supabase Auth, run inside the API container
  because the public API accepts only tester IPs; no AI, Azure or speech call) ran consent grant/revoke and signals, dictionary
  search and saving three words, Quick review previews (choice and cloze) and a choice session start, topic notebook confirmation,
  the grammar review in English and Chinese (answer, idempotent resend, changed choice and stale bank hash refused with 409, no
  review state written), export, and account deletion with typed `DELETE` (auth user, profile and grammar and consent rows gone).
  Each run ended with no leftover test rows. The Cloze session itself, the browser UI, voice and Flutter were not exercised.
- 2026-10-30, `main` plus the Home read-aloud button, in a browser: the web (run locally from source, API through an SSH tunnel to the development VM) with a disposable
  learner (created through Supabase Auth, deleted through the Delete account screen: auth user, profile, notebooks and library rows gone, shared videos kept).
  Seen working in Vietnamese: Home with the greeting read by the browser's voice (Vietnamese text, `vi`), Review (flip cards, a server-graded choice question, grammar review with a real
  graded answer and explanation), Words and Notebooks, Library (a cached, already prepared video added without new AI work), Watch (transcript, selection mode, tabs), Profile (voice consent
  granted and withdrawn), Progress. Two real model calls: the agent's topic proposal (three Vietnamese groups, one confirmed into a notebook) and a whole-sentence grammar explanation
  (three sections, labelled "AI explanation, unverified"). Found and fixed in this run: the main navigation, the Watch tabs, the session progress count and the session summary lines
  were still English. Not exercised: voice, Azure, Gemini Live.
- 2026-10-30 (later), development API with disposable learners: a Cloze session started through the `quick_review_cloze` function once words came from a cached video's sentences
  (preview showed 2 new cards, the next question was a cloze; the development database holds no stored example sentences, so words saved only from the dictionary have no cloze card). The web
  at 375 px wide had no horizontal overflow on ten screens (Home, Library, Words, Notebooks, three Review modes, Progress, Profile, Agent). A real AI grammar explanation came back with
  titles chosen by the model ("Từ vựng quan trọng"); the service now fixes the three titles for a Vietnamese learner, and the Profile line names the languages instead of showing codes.
- 2026-10-30, voice trial (owner-approved cap US$1.00, estimate about US$0.1; Realtime turned on for one test learner with 120 s sessions and
  a 360 s daily cap, then off again): six Gemini Live sessions through the real web (a Chromium whose microphone played Azure-synthesised
  speech) on the development API, three in English and three in Chinese, each on a cached prepared video. The speech was transcribed correctly in both
  languages, the companion answered in the learner's language, the Ideas and Explain cards appeared, and the summary showed Azure
  pronunciation feedback ("Words to practise saying": read, 喜欢). The post-session analysis credited the English words (water, book) as
  spontaneous use; speaking-activity rows were written for the streak. **Found and fixed:** the Chinese analysis failed twice (the model quotes
  only the sentence that holds the word and the check demanded the whole turn); reproduced with the real analysis model on synthetic text, fixed
  in PR #48, and the next Chinese session completed (the model credited 喝). The test learner and its rows were deleted. Not exercised: a human voice,
  mobile, Sound natural.
- 2026-10-31, Flutter app (`main` at `4b8b87f`, a debug build on an Android emulator, not committed) against the development API through an SSH tunnel, with a disposable
  learner (removed afterwards): sign-in with Supabase, Home, Quick review (flip cards that wrote nothing, a choice question graded by the server, "Đúng"), and the grammar review
  (catalog, question, answer graded by the server with its explanation, in Vietnamese). No AI call. Seen: the bottom navigation and Home of the app are still English
  (only the migrated Review screens are translated), mixed with Vietnamese text from the server. Not exercised: cloze, Chinese, a physical phone, iOS.
- Speech in these sessions was offline synthesis, not a human. Every approved AI budget used so far is spent.

## Not verified

- The Vietnamese translation was written by the agent and checked only by tests; no Vietnamese reader has reviewed it.

- Phase 2 end to end: no human voice or real microphone, no echo test while a video plays, no mobile test; the quality of Azure's
  scores on real speech, whether the model follows the help-ladder cues and calls the note functions only when asked, and the
  Sound natural card (it showed no new card in the run).

- Human speech and microphone quality, positive Chinese word-use evidence, independent use (R4) in a real session, and any
  learning outcome or calibration. No human-learner study has been run.
- Chinese coverage is not trustworthy yet (an HSK 1-2 video scored 88% for an HSK2 learner).
- Full-AI live qualification stays blocked; the bounded smokes do not qualify every AI feature. Voice provider controls are
  process-local and there is no durable spend ledger.
- Large accounts (including existing saved-word/candidate read caps), long transcripts and pagination beyond 20 history rows.
- Word-list licences (CEFR-J, NGSL, HSK 3.0) and the legal review of sharing YouTube transcripts.
- Flutter: the screens migrated so far are listed above; the video Watch screen (saved position and region, region questions, grammar
  explanations, practice log, summary, coverage), the Library details and the speaking screens (JAM, Shadowing) have not been compared with the
  current API and the web. Known check and word example practice are migrated (below) but were not run against the real server.

## Open decisions (owner)

- Scope and budget of the human-voice pilot (deferred; needs an agreed budget and an account allowlist before any paid call).
- Folding modules 6 to 3.
- UI technology for web plus app; who rates calibration samples; recording, storage and retention; content and legal policy.
- Chinese compound levels; keeping coverage labels with a calibration warning is decided (FR-1.4, Q1).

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

## Built (L1), not merged into the base branch

Branch `feat/l1-targets` (pushed): `a1abdc6` targets, daily gate, usage ladder and declared level; `1c81b30` named
word lists and bulk import; `c516484` video word profile and personal lexical coverage.

- Four additive migrations are applied to Supabase `learning-app` (`20261026090000`, `…100000`, `…110000`,
  `…120000`); each was rehearsed in a rolled-back transaction first. Three video profiles were built there.
- Tested locally: backend suite (3036 pass, 57 skip, 3 environment failures in a git worktree: one CRLF hash test and
  two tests that need `.env`), import-linter, web typecheck, unit tests, lint, build.
- Verified on the real database: building and caching word profiles for two English videos and one Chinese video.

## Not verified

- The learner-facing routes and PostgREST repository code have not run against a real learner account.
- Coverage numbers assume the declared level and an empty known set; no real learners yet.
- Chinese coverage is not trustworthy yet (an HSK 1-2 video scores 88% for an HSK2 learner).
- Word-list licences (CEFR-J, NGSL, HSK 3.0) and the legal review of sharing YouTube transcripts.
- The Flutter app may break against the changed contracts (accepted by the owner).

## Cleanup

Branch `chore/cleanup-batch-a` (local): removed one-off scripts, unused dependencies, the unused relevance
service, the legacy `mobile_app/` client, `.opencode/`, and the old plans and review packages; then the old ADRs
and architecture/product documents. Branch `chore/b1-remove-cost-ledger` (local) removes the AI cost ledger and the
acceptance run: 66 files, about 19,000 lines (code, scripts, tests, runbooks); migration
`20261027120000_drop_ai_cost_ledger_b1.sql` is written but NOT applied (deploy the code first, then apply).
The per-learner limit on new video imports stays.
Branch `chore/b3-remove-mastery-planner` (local, on top of B1) removes six-dimension mastery, skill states, the old
planner and candidate scoring, and the old review session (owner choices D1 ii, D2, D3, D4, D5): routes
`/learner/me/skills`, `/learner/me/review-queue`, `/learner/me/review-sessions*` and `POST .../learning-sessions`
are gone; the review forecast and `GET /learner/me/review-forecast` stay; the Study Plan counts due cards with the
forecast's `due_now`. Migration `20261027130000_drop_mastery_review_session_b3.sql` is written but NOT applied
(deploy the code first, then apply); its SQL has never been executed anywhere. Tested locally: backend suite
(2241 pass, 10 skip, 3 environment failures as above), import-linter (19 kept), web typecheck, 392 unit tests,
lint, build and 49 Playwright tests (one run had a single failure that did not reproduce). Not verified: the
PostgREST repository code and the live e2e workflow `web-product-e2e.yml` (its review step was already stale).
Branch `chore/b4-1-remove-semantic-assessment` (local, on top of B3) is B4.1 of the Attempt -> Assessment -> Evidence
replacement (owner approved option B on 2026-10-26): it removes the AI free-text grader (recall, translation and
sentence_build activities, their generators and checks, the semantic Evidence policy, the review decision for them),
the `Evidence` object (the score and the grounded concept now go straight into `ReviewUpdatePolicy`) and the
`AI_SEMANTIC_ASSESSMENT_MAX_RETRIES` setting. No API or schema change. `ActivityEvidencePolicy` (with `MasteryDimension`) stays because it is stored inside activity
payloads, and `AI_SEMANTIC_ASSESSMENT_MODEL` stays because the production provider guard still reads it.
Branch `chore/b4-2-answer-endpoint` (local, on top of B4.1) is B4.2, three commits: the additive migration
`20261027110000_graded_attempt_b4_2.sql` (grading columns on `attempts`, the RPC `submit_graded_attempt`,
`mark_concept_known` and `quick_review_next_snapshot` reading graded attempts; NOT applied, never executed), the
backend (`ActivityAnswerService`, `POST /learner/me/session-activities/{id}/answer` replaces `/attempts` and
`/attempts/{id}/assess`; the first graded answer closes the activity; `Assessment` is no longer written) and the web
(one-step answer, the pending answer ends with its graded result, no translation or sentence_build renderer).
Tested locally: backend suite, import-linter, web typecheck, unit tests, lint, build, Playwright (mocked). Not
verified: the SQL, the PostgREST repository code and Quick review against a real database (`learning-app` has no
MCQ, Quick review, known-check or example-practice activity yet), the live e2e scripts. Deploy order: apply the
migration, deploy the code, then the drops B1 and B3 (file order = apply order: 110000, 120000, 130000), then B4.3.
The backfill of B4.2 takes every binary assessment, applied or not, one attempt per activity (fixed on 2026-10-27,
not yet committed; the old backfill could fail the unique index). B4.3 is `20261027140000_drop_assessments_b4_3.sql`:
it counts what it removes (RAISE NOTICE), returns the two readers to graded attempts only, drops the two old RPCs,
the `assessment_id` columns and the tables `assessment_applications` and `assessments`. Decided by the owner: the
residual assessments are deleted, not archived; the learner export no longer carries an assessment section or feedback
text. Written, NOT applied, never executed. The CAS v6b2d smoke script, its preflight SQL and its live-harness test were deleted (2026-10-27); the
CAS behaviour tests of the application stay.
Kept because code or a tool points at them: module boundaries, database
schema, diagrams, runbooks, privacy notice, the M1 spec (eval manifest), two review documents.

## Open decisions (owner)

- Plan "B" (owner decided 2026-10-26): B1 remove the AI cost ledger and acceptance run and B3 remove mastery,
  skill states, the old planner and the old review session (both done in code, see Cleanup); B4 replace the
  Attempt -> Assessment -> Evidence chain (design approved as option B, B4.1 done in code, B4.2 and B4.3 open); B2 (drop Celery/Redis/Beat) is NOT done: Celery stays.
- B4 decided: `target_events` stays the ladder log only, `attempts` absorbs the grading columns. Still open: does one
  graded answer close an activity (needs a read-only count on `learning-app`), and folding modules 6 -> 3 (after B4.3).
- What the Flutter progress screen shows once mastery is gone.
- UI technology for web plus app; who rates calibration samples; audio storage and consent; voice budget.
- Chinese compound levels and whether to show coverage labels for Chinese.

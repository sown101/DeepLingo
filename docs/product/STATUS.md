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

## Migrations written, NOT applied (file order = apply order)

| File | What it does |
|---|---|
| `20261027110000_graded_attempt_b4_2.sql` | Additive: grading columns on `attempts`, RPC `submit_graded_attempt`, backfill of every binary assessment (one attempt per activity), `mark_concept_known` and the Quick review snapshot read graded attempts (with a legacy branch) |
| `20261027120000_drop_ai_cost_ledger_b1.sql` | Drops the AI cost ledger, including the 8-argument `reserve_ai_budget` overload |
| `20261027130000_drop_mastery_review_session_b3.sql` | Replaces `apply_assessment_application` without mastery or skills; drops mastery, skill states, review materializations and the old review session |
| `20261027140000_drop_assessments_b4_3.sql` | Counts what it removes (RAISE NOTICE); readers on graded attempts only; drops the two old RPCs, the `assessment_id` columns, `assessment_applications`, `assessments` and the enum |

Deploy order (each step needs the owner's approval for its environment): read-only count on `learning-app` (D4 and the
residual assessments) → trial of B4.2 in a rolled-back transaction → apply B4.2 → deploy the code of `main` → apply B1,
then B3 → apply B4.3 only when no instance of the pre-B4.2 code is serving. Residual assessments are deleted with the
table, not archived (owner decision). The learner export no longer has an assessment section or feedback text.
None of these migrations has been executed anywhere.

## Open decisions (owner)

- Plan "B" (owner decided 2026-10-26): B1, B3, B4.1, B4.2 and B4.3 are done in code. B2 (drop Celery/Redis/Beat) is NOT
  done: Celery stays.
- Applying B4.2, B1, B3 and B4.3 to `learning-app`: needs an approval per migration and the counts above first.
- Folding modules 6 -> 3, after B4.3.
- What the Flutter progress screen shows once mastery is gone (the Flutter app still calls removed routes).
- UI technology for web plus app; who rates calibration samples; audio storage and consent; voice budget.
- Chinese compound levels and whether to show coverage labels for Chinese.

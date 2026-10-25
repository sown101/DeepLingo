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
and architecture/product documents. Kept because code or a tool points at them: module boundaries, database
schema, diagrams, runbooks, privacy notice, the M1 spec and cost-cap design (code comments), two review documents.

## Open decisions (owner)

- Replace or keep: six-dimension mastery and skill states, the Attempt -> Assessment -> Evidence chain,
  Celery/Redis, the AI cost ledger and acceptance-run machinery (up to about 22,000 lines with its tests, counted by keyword search), module layout.
- UI technology for web plus app; who rates calibration samples; audio storage and consent; voice budget.
- Chinese compound levels and whether to show coverage labels for Chinese.

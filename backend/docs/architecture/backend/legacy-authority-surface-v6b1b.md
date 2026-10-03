# 6B-1B — Backend legacy authority surface

2026-09-27. Verdict: **PASS WITH DEBT**. A01/A03 legacy HTTP authority
findings are closed; A02 Attempt mutability and A10 receipt/idempotency remain
open for **6B-1C**, which was not begun. No migration, dependency or frontend edit.

## Concrete legacy inventory (before -> after)

The actual mounted inventory was **47 legacy routes**: **32 removed**, **15 public
content reads retained**. No authenticated CurrentUser dependency existed on these
legacy handlers. Client columns refer to active Flutter V2 (deeplingo_app) and
React (deeplingo_web), NOT read-only mobile_app. Source/test search found no active
caller or dedicated legacy route tests before this change. Existing old mobile_app
references do not justify preserving unsafe mutations.

Each candidate's identity, effects, client use, coverage, removal/compatibility and
classification are recorded below; safe public reads are included for completeness.

| Method | Route | Before auth / identity | Before effect | Flutter V2 | React | Coverage before -> after | Safe removal / compatibility needed | Classification |
|---|---|---|---|---|---|---|---|---|
| POST | /api/v1/library/add | none / query user_id / test-user-123 fallback | insert own video association | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/library | none / query user_id / test-user-123 fallback | read own Library/statistics | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/library/ | none / query user_id / test-user-123 fallback | read own Library/statistics | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/library/favorites | none / query user_id / test-user-123 fallback | read own favorites | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| PUT | /api/v1/library/{video_id} | none / query user_id / test-user-123 fallback | update own status/favorite fields | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/library/{video_id}/progress | none / query user_id / test-user-123 fallback | update own watch progress | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/library/{video_id}/favorite | none / query user_id / test-user-123 fallback | toggle favorite | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/library/{video_id} | none / query user_id / test-user-123 fallback | delete learner association | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/vocabulary/groups | none / query user_id | read own groups | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/vocabulary/groups | none / query user_id | create learner group | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| PATCH | /api/v1/vocabulary/groups/{group_id} | none / query user_id | update group | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/vocabulary/groups/{group_id} | none / query user_id | delete group | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/vocabulary/groups/smart | none / query user_id | read personalized review projections | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/vocabulary/saved | none / query user_id | read saved words / optional group membership | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/vocabulary/saved | none / query user_id | insert saved word, membership; DB trigger creates legacy flashcard | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/vocabulary/saved/{saved_word_id} | none / query user_id | delete saved word | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/vocabulary/saved/{saved_word_id}/groups/{group_id} | none / resource IDs only; no owner | insert membership WITHOUT owner checks | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/vocabulary/saved/{saved_word_id}/groups/{group_id} | none / resource IDs only; no owner | delete membership WITHOUT owner checks | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/vocabulary/flashcards/due | none / query user_id | read due flashcards | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/vocabulary/flashcards/rate | none / query user_id | SDK FSRS update + flashcard_reviews from caller rating/is_correct; card lookup not owner-scoped | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/dictionary/lookup | none / optional query user_id | optional saved-word projection + global dictionary cache fill | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/dictionary/ai-enrich | none / none | paid AI call (GET side effect) | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/dictionary/ai-chat | none / none | paid AI call | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/shadowing/score | none / none | legacy paid pronunciation scoring; no canonical durable Evidence | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/videos | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/videos/featured | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| POST | /api/v1/videos/import | none / none | global video/import + background processing | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/videos/{video_id} | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/videos/{video_id}/stream | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/videos/{video_id}/status | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| POST | /api/v1/videos/{video_id}/retry | none / none | global status reset + dispatch | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/videos/{video_id} | none / none | mark global video deleted (claimed admin, no auth) | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/channels/featured | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/channels/ | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/channels/{channel_id} | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| POST | /api/v1/channels/add | none / none | global channel metadata + video sync | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| POST | /api/v1/channels/{channel_id}/sync | none / none | dispatch global sync | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| DELETE | /api/v1/channels/{channel_id} | none / none | delete global channel | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/subtitles/{video_id} | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/subtitles/{video_id}/at/{timestamp} | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/subtitles/{video_id}/search | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/subtitles/{video_id}/highlights | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| POST | /api/v1/subtitles/{subtitle_id}/explain | none / none | AI explanation/cache processing | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |
| GET | /api/v1/subtitles/{video_id}/vocabulary | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/subtitles/{video_id}/statistics | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| GET | /api/v1/subtitles/{video_id}/by-difficulty | none / none | global content read; no learner-state mutation | no | no | none -> read-only router guard | not necessary / public read kept | KEEP PUBLIC READ |
| POST | /api/v1/subtitles/{subtitle_id}/update-analysis | none / none | write global analysis (claimed admin, no auth) | no | no | none -> HTTP removal + OpenAPI | yes / none | REMOVE |

## Compatibility and router treatment

- Removed handler definitions, not just deployment flags. Library, Vocabulary,
  Dictionary and Shadowing are unmounted from main.py and their router files are
  empty, explicitly retired import facades. Remounting those objects cannot restore
  an unsafe endpoint. No HTTP compatibility or unverified admin replacement is kept.
- Removed only import/retry/delete, channel add/sync/delete and subtitle
  explain/update-analysis handlers from the remaining legacy routers. Their 15
  public read routes and paths remain. No full router/package reorganization.
- Removed VocabularyService.rate_card and _state_from_str, including all direct
  SDK scheduling code. Historical schemas/repositories and unmounted organization/
  read services remain inert compatibility source, not learner mutation APIs.
- Fully retired families return **404**. Content mutation URLs overlapping retained
  GET selectors can return **405** with Allow: GET (POST /videos/import,
  DELETE /videos/{id}, POST /channels/add, DELETE /channels/{id}); no handler runs.
  Other removed content mutations return 404. No owner existence/data is disclosed.
- Retained global video/channel/subtitle reads are not permissions to mutate learner
  or global content. This gate is not a fresh public-read privacy/cost certification.

## V3 identity and mutation inventory

V3 routing/services were inspected too, not inferred safe from names. No remaining
request DTO or declared query/path learner identity chooses another principal.
Three previously declared compatibility queries are removed and presence is rejected
with 422, including matching, empty and repeated user_id values. CurrentUser comes
from get_current_user/SupabaseJWTVerifier; missing/invalid Auth still fails with 401.
The same-user success contract is now the request WITHOUT caller user_id.
Unrecognized query fields on other existing V3 routes do not select identity; their
existing server-identity tests remain intact. No caller-ID fallback was introduced.

Base below: /api/v1/v3. IDs select resources; service/repository owner checks remain.
All rows below have existing focused service/API coverage, rerun in the focused or
full suite. Compatibility means the safe URL/input contract remains unless stated.

| Method / route | Auth / identity and resource rule | Effect | Active Flutter / React | Treatment / compatibility |
|---|---|---|---|---|
| GET /language-preferences | JWT CurrentUser.id | own preferences read | no / no (foundation) | MIGRATE: remove compatibility user_id; reject query; safe no-ID read kept |
| GET, PUT /learner/me/language-profile | JWT CurrentUser.id; supported language validation | own preference read/update | yes / yes | MIGRATE: remove query user_id; reject query/body identity; languages unchanged |
| GET /me, /profile, /learner/me, /learner/me/profile, /learner/me/preferences | JWT subject, owner-filtered repositories | own principal/profile/snapshot read | foundation/diagnostics, not legacy dependencies | KEEP AUTHENTICATED; no caller ID contract |
| PUT /learner/me/preferences/{language_code} | JWT owner + supported choice | own non-pedagogical preferences | no / no | KEEP AUTHENTICATED; no client score/mastery target |
| POST /learner/me/initialize | JWT owner + supported choices | initial own profile/skill rows, no assessed gain | yes / yes | KEEP AUTHENTICATED; strict request, no caller ID |
| POST /learner/me/library/videos | JWT owner | owned association/global preparation | yes / yes | KEEP AUTHENTICATED; strict URL input |
| GET /learner/me/library/videos and /{item} | JWT owner-filtered association | own Library/content readiness | yes / yes | KEEP AUTHENTICATED; foreign item returns 404 |
| POST /learner/me/library/videos/{item}/retry | JWT association owner | authorized failed processing retry | yes / yes | KEEP AUTHENTICATED; no foreign dispatch |
| POST /learner/me/library/videos/{item}/learning/retry | JWT association owner | authorized preparation retry | yes / yes | KEEP AUTHENTICATED; same owned resource |
| GET /learner/me/library/videos/{item}/playback, /transcript, /learning-objects/{lo}/concept | JWT association + trusted occurrence/source/support-language chain | safe media/content projections | yes / yes | KEEP AUTHENTICATED; owned selectors, no identity override |
| POST /learner/me/library/videos/{item}/learning-sessions | JWT association owner/readiness | server practice start/resume/session+activities | yes / yes | KEEP AUTHENTICATED; unchanged server selection |
| GET /learner/me/video-learning-sessions/{session}/next | JWT owned session/activity/source chain | materialization/authoritative progression | yes / yes | KEEP AUTHENTICATED; GET is not side-effect-free |
| POST /learner/me/session-activities/{activity}/attempts | JWT owned execution/session chain | canonical raw Attempt insert | yes / yes | KEEP AUTHENTICATED; authority-key rejection unchanged; idempotency deferred |
| POST /learner/me/attempts | JWT owned activity/session chain | OLD numbered Attempt upsert | no / no | A02 OPEN for 6B-1C; do not mistake ownership for immutability |
| POST /learner/me/attempts/{attempt}/assess | JWT owner-scoped Attempt + activity/session chain | trusted Assessment/Evidence + atomic state/event/application | yes / yes | KEEP AUTHENTICATED; caller correctness/rating not grading inputs |
| GET /learner/me/review-queue | JWT own validated language/due candidates | own due preview | yes / yes | KEEP AUTHENTICATED |
| POST /learner/me/review-sessions | JWT owned language/due opportunities | server reservation/start/resume | yes / yes | KEEP AUTHENTICATED; bounded requested size, no client FSRS |
| GET /learner/me/review-sessions/{session} and /next | JWT owned session/activity chain | state projection, materialization/progression | yes / yes | KEEP AUTHENTICATED; foreign session fails closed |
| GET /learner/me/skills, /concepts/{concept}/mastery, /review-states/{concept} | JWT owner + Concept validation | Evidence-derived read projection | skills yes / yes; other foundation reads no / no | KEEP AUTHENTICATED; not a scheduling setter |
| GET /learner/me/relevance/learning-objects/{lo}, /planner/context, /planner/candidates/{lo}, /eligibility/{lo}, /scoring/{lo}, /ordering/{lo} | JWT owner snapshot + trusted content | server diagnostics/candidates | no / no | KEEP AUTHENTICATED; A13 broad proof exposure remains separate |
| POST /learner/me/planner/sessions/{lo} | JWT owner/context + server selection | foundation session/activity assembly | no / no | KEEP AUTHENTICATED; A08 assembly atomicity remains separate |
| GET /learner/me/session-activities/{activity}/generation, /execute; POST /generate, /validate, /persist | JWT owned activity/session and source validation | foundation generation/proof/payload persistence | no direct caller / no direct caller; product uses server /next | KEEP AUTHENTICATED; A13/A09 not redesigned |
| GET /learner/me/review-candidates, /eligibility, /scoring, /selection and /{concept}/{mode}/eligibility, /scoring, /context, /activity-plan | JWT own review candidates/state/source | server due/policy diagnostics | no / no | KEEP AUTHENTICATED; path modes are authorized diagnostics, not client FSRS updates |
| POST /learner/me/review-candidates/{concept}/{mode}/materialize | JWT owned review opportunity/source/version | server reservation/materialization, not client rating | no / no | KEEP AUTHENTICATED; A13 separate |
| POST /videos/ingest | JWT + trusted app_metadata ingestor | GLOBAL ingestion, no learner-on-behalf-of request | no / no | SYSTEM/ADMIN: remove unused body user_id, forbid extras; capability gate retained |
| POST /extraction/candidates, /extraction/resolve, /learning-objects/{lo}/enrich | JWT + trusted app_metadata ingestor | grounded GLOBAL content processing | no / no | SYSTEM/ADMIN: unchanged privileged boundary, not editable user_metadata |
| GET /languages, /videos/{video}, /videos/{video}/transcripts, /transcripts/{transcript}/segments | public, global content only | catalog/source read | languages yes / yes; other foundation reads no / no | KEEP PUBLIC; no learner identity or state writer |

CurrentUser alone is not ownership: Library association, session, activity, Attempt,
review opportunity and preferences remain scoped/re-authorized by their existing
services/repositories. Service role bypasses RLS; no UUID-obscurity or route-guard
assumption substitutes for these checks. No ownership/transaction weakening.

## Every direct FSRS call/import classification

| Location | Before classification | After |
|---|---|---|
| features/vocabulary/service.py rate_card: direct fsrs import + Scheduler.review_card | legacy violation: caller rating/is_correct; flashcard lookup not owner-scoped | removed, no callable rating method |
| features/vocabulary/service.py _state_from_str: fsrs.State import | helper for the violating legacy path | removed |
| domain/services/fsrs_adapter.py: fsrs SDK import + scheduler.review_card | legitimate canonical sole math implementation | unchanged, sole production SDK import |
| domain/services/review_scheduler.py: self.adapter.apply | legitimate trusted ReviewUpdateDecision scheduling boundary | unchanged |
| domain/services/mastery_update.py _review_transition_payload: self.review_scheduler.adapter.apply | legitimate canonical assessment coordinator preparing accepted-policy review target for atomic commit | unchanged; not a caller rating endpoint |
| test/test_v3_review_* and assessment application tests | test-only SDK/adapter exercise and fake persistence | preserved and rerun |
| app migration utilities/dead paths | no other direct SDK scheduling call found | no new SDK/migration scheduler |

Canonical server assessment derives accepted Evidence and ReviewGrade; FSRSAdapter
computes the proposal, and the existing atomic application commits state/event/marker.
New HTTP proof shows caller rating=1/is_correct=false cannot replace a trusted GOOD
result, foreign Attempt cannot trigger scheduling, and assessment retry yields only
one ReviewState mutation, one ReviewEvent and one application marker. Recomputing a
proposal on a reused application is not a duplicate durable mutation. No math,
weights, thresholds, adapter placement or atomic RPC was changed. The old proposed
6B-1B Review-module move in ADR/audit sequencing is not this newly authorized narrow
legacy-surface task; A07 infrastructure-location debt stays open.

## Tests and scope evidence

- Baseline full regression BEFORE production edits: **1069 passed, 6 skipped,
  17 warnings in 15.77s**.
- Two new non-network baseline composition/SDK-boundary probes failed as expected,
  reproducing the mounted unsafe surface and second FSRS SDK owner.
- Changed endpoint/auth/ingestion focused tests: **122 passed**.
- Expanded identity/ownership/Practice/Review/FSRS/atomic-application focus:
  **385 passed / 13 files, 16 warnings in 4.61s**.
- Full backend regression AFTER: **1162 passed, 6 skipped, 16 warnings in 14.19s**.
  93 new regression cases; existing compatibility tests changed intentionally to
  assert removal/rejection instead of acceptance/ignore. No unexplained failure.
- Existing Pydantic class-config, gotrue and FastAPI on_event warnings remain;
  pytest-asyncio fixture-scope startup deprecation is additional. No toolchain upgrade.
- New route table/OpenAPI tests + 64 HTTP requests across all 32 removed routes
  with/without Auth; empty-router alternate-mount guards; source AST verifies sole
  SDK import; matching/cross/empty/repeated query identity rejected before service.
- Protected **236-file** fingerprint BEFORE/AFTER unchanged:
  BD9AD38626B5CC949D1DB4CD5E29BBE04CF0C6760C55EE3F7626C3888E4B9D9B.
  Covers active frontend source/E2E, SQL migrations, requirements/config/JWT/DB
  configuration and canonical Attempt/assessment/scheduling implementation.
  Preexisting dirty-worktree changes (including web 6B-1A) were preserved.
- No frontend production changes: no new Flutter/Web regression was required/run.
  Full backend checks exercise the product-owned contracts; they are not a new
  Android/browser live product run. No backend full-release readiness claim.

## Live/DB gate

No live Auth, learner rows, provider requests or production data mutations were
performed. Six existing opt-in live tests stayed skipped. This change removes
entrypoints and unused identity fields, not repositories, SQL/RPC or FSRS math.
Deterministic real-route/service tests establish the changed authorization gates,
wrong-owner rejection and unique application effects without seeding unsafe legacy
flashcards/groups into a hosted project. A fresh authorized disposable-project/learner
setup and guarded cleanup would be needed for live mutation proof; that setup was
not established in this round. Fake atomic tests are not live PostgreSQL concurrency
or hosted RLS certification. Schema/RPC/state-transaction code is unchanged.

## Deliverable boundaries and next task

Created: test/test_v6b1b_legacy_authority.py and this record.
Production modified: main.py; seven features/*/router.py; vocabulary/service.py;
api/dependencies/auth.py; v3_foundation.py, v3_learner.py, v3_content.py;
domain/models/content_ingestion.py. Existing test_v3_auth.py,
test_v3_language_profile.py, test_v3_content_ingestion.py updated for strict removal.
Canonical architecture/boundaries/authority/audit docs track the closure.
No files/data deleted; old handlers and direct legacy FSRS implementation were removed
from source. Empty router facades are not compatibility mutation semantics.

A01/A03 closed. A02/A10 immutable submission/reconciliation, A06 fallback wiring,
A07 placement, A09 materialization CAS, A11 auth-mode metadata and A13 broad proof
contracts remain open along with other operational/frontend debt. No unrelated fixes.
Recommended next: **6B-1C — Immutable Attempt Submission & Idempotent Reconciliation**.
Do not begin without authorization.

The existing Supabase skill guided CurrentUser/service-role ownership separation;
current official [Supabase security guidance](https://supabase.com/docs/guides/database/secure-data)
confirms server secret/service-role keys bypass RLS. Changelog inspected read-only;
no schema/platform upgrade was needed or performed. Skill guidance does not replace
DeepLingo's constitution or authorize changing database grants.

# 6B-1A — Web learner isolation and server completion authority

2026-09-27. Verdict: **PASS WITH DEBT**. W01 and W02 are closed for the
inspected React implementation; this is not hosted production certification.
Only web runtime/tests and their architecture records changed. Backend, Flutter,
API contracts, DB schema, dependencies and lockfiles are unchanged.

## Reproduction before implementation

New focused AuthProvider and completion tests first produced **8 failures / 5
passes** against the baseline: old-principal cache/receipts survived transitions,
and empty nonterminal activity/inconsistent completion could render completed.
These were synthetic regression counterexamples, not live-account incidents.

## W01: local namespace, not server authority

[AuthProvider](../src/app/AuthProvider.tsx) now owns a disposable learner
QueryClient and AbortController per authenticated principal generation. Login,
direct A-to-B switch, logout and expiry retire the previous scope: clear/cancel
queries, abort transport and remount the feature subtree. Forms, media state,
Practice/Review reducers and Attempt receipts therefore cannot transfer to B.
Same-user session restoration/refresh and normal route changes preserve that
generation's cache and workflow state. A later login after logout starts fresh.

The outer QueryClient retains only the learner-independent language catalog.
Query keys are not blindly prefixed with user_id: isolation is the private
QueryClient lifecycle. Principal identity and cancellation signals are LOCAL
request/cache metadata only, never URL/body/header authority. FastAPI continues
to verify the Bearer JWT and resource ownership; no backend identity contract changed.

[ApiClient](../src/lib/api/apiClient.ts) checks the scope before/after session
lookup and after the response, aborts retired work, and refuses old adapters'
follow-up commands under a different user's token. A late A response/401 cannot
populate B's cache or sign B out. Cancellation cannot undo a server write already
sent: this is isolation, not a new exactly-once/reconciliation protocol.

### Query/state classification

| Existing key/state | Classification and reason |
|---|---|
| language-profile | learner-private preferences/onboarding |
| home/review-queue, home/library, home/skills | learner-private dashboard projections |
| library | learner-private ownership/readiness |
| video-detail/item, playable/item, transcript/item | learner-private owned-item transport, even if underlying video is shared |
| concept/item/learning-object | learner-private owned occurrence/support-language projection |
| progress/skills | learner-private assessment projection |
| Practice/Review state, inputs, receipts, player/dialog state | transient feature state; reset through the keyed learner subtree |
| languages | public catalog; separate outer cache survives account changes |

No TanStack persistence/hydration or learner-query localStorage/sessionStorage
store exists, and none was introduced. Supabase's existing Auth session storage
and auto-refresh remain enabled; that persisted session is not a persisted learner
cache or an authorization boundary. Language/context invalidation beyond the
current onboarding flow is not expanded by this identity-focused round.

### Auth failure/race behavior

- Unresolved restoration hides learner UI; stale initial reads cannot overwrite
  a newer login/logout. SDK event snapshots are consumed synchronously, without
  nested getSession under the Auth callback lock.
- Failed login and signup requiring email confirmation expose no learner scope.
- Logout clears/hides learner state immediately, before its API completes.
  Returned SDK errors are checked. Failure quarantines the UI with safe error
  copy and explicit sign-out retry/reload; old-user refresh events cannot reopen it.
- Failed remote logout does not claim token revocation. Reload can restore the
  SDK session into a fresh isolated cache; password recovery remains separate debt.

## W02: explicit server completion only

[Decoder](../src/features/learningSession/learningSessionModels.ts),
[reducer](../src/features/learningSession/learningSessionReducer.ts) and
[screen](../src/features/learningSession/LearningSessionScreen.tsx) retain the
existing start/resume and authoritative /next contract. The backend already
distinguishes active, completed and materialization_failed; no endpoint was needed.

| Server/transport condition | Web interpretation |
|---|---|
| start planned, missing next activity ID | load /next for the returned server session; not completion |
| planned with null activity | recoverable next failure; retry that same session |
| active with missing/non-executable activity | malformed/recoverable failure; not completion |
| pending materialization/request | loading; no completion claim |
| materialization_failed | recoverable preparation failure |
| transient /next error | recoverable next failure |
| unknown activity renderer | unsupported failure; no replacement/type substitution |
| explicit completed with null activity and consistent server counts | completed UI |
| completed with execution/count inconsistency or wrong session ID | defensive failure; no completion |

Feedback, including assessed or uncertain/unassessed feedback, never adds one to
the displayed completed count. Counts come from server snapshots. Retry uses
/next for the same session and does not start a second session, increment a
local index or choose an activity. Assessment retry still reuses the same receipt;
ambiguous Attempt submission is not automatically retried.

## Verification

- Focused AuthProvider, ApiClient, completion and mounted Practice tests:
  **35 passed** (four files); Auth gateway tests also pass in the full suite.
- Complete Vitest: **157 passed / 17 files**.
- TypeScript check and production build: **PASS**.
- Deterministic Playwright: **12 passed**, including all nine existing cases.
  New real-browser/client wiring proves same-SPA A/logout/B across Home, Library,
  Progress, Review and Practice; B onboarding recheck; and delayed/error/empty
  /next without false completion, followed by explicit server completion.
  Auth/API responses are intercepted synthetic fixtures, not live Supabase/backend.
- Existing build exposure audit: **PASS**, no privileged secrets/source maps or
  unexpected VITE variables. It reports embedded localhost development/fallback
  URLs; the existing production origin guard still rejects development origins.
- Existing initial JS gzip budget: **97.8 KiB / 115 KiB**, PASS.
- Source/payload review: unchanged endpoint commands (preferences, import URL,
  bounded review size, server-issued selectors and raw_response). No caller
  user_id, Concept/LO authority, type/mode choice, score, Evidence, mastery,
  skill/review/FSRS state or completion fields were added.
- Backend/Flutter 399-file runtime/contract fingerprint is unchanged. No backend
  regression or Flutter/device execution was required/run for this web-only patch.

## Debt retained / boundary of closure

No lint command exists; no lint stack was added. React Router future-flag and
Node color-environment warnings are nonblocking. W03 receipt/reload ambiguity,
W04 decoder/media boundaries, W05 password recovery, W06 accessibility and the
remaining W07-W09 work stay separately scoped. No live hosted Auth/RLS/provider,
deployment, shared-device exhaustive race certification or backend hardening is
claimed. The W01/W02 blockers are closed, not every release gate.

The existing Supabase skill was used for session lifecycle guidance;
implementation follows the official
[synchronous event callback](https://supabase.com/docs/reference/javascript/auth-onauthstatechange)
and [signOut error](https://supabase.com/docs/reference/javascript/auth-signout)
contracts. The skill is tooling guidance, not a DeepLingo authority source.

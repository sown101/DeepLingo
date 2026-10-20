# Active frontend architecture

Architecture, authority and debt for both active clients (Flutter `deeplingo_app`,
React `deeplingo_web`). Not a public-release certification. The React learner-isolation
and completion-authority fixes (W01/W02) are described in
[web authority hardening](../../deeplingo_web/docs/web-authority-hardening-v6b1a.md).
Backend ownership is defined in [boundaries](BACKEND_BOUNDARIES.md) and
[data authority](DATA_AUTHORITY.md); do not duplicate those modules in either client.

## Active clients and responsibility

Repository inspection confirms both clients have source, transport adapters, tests
and executable product flows. Neither is a reference implementation of the other.

| Surface | Role | Owns | Must not own |
|---|---|---|---|
| backend | canonical domain/business authority | verified principal, authorized resources, content identity, selection, grading, Evidence, learner/review state and durable progression | trusting browser/mobile state as authority |
| deeplingo_app | active Flutter V2 mobile client | widgets/design system, BLoC workflow state, navigation, platform/media interaction, safe DTO mapping | independent pedagogical calculations or web dependencies |
| deeplingo_web | active React web production client | browser presentation, feature workflows, routes, input, API/cache/auth lifecycle and safe DTO mapping | independent pedagogical calculations or Flutter dependencies |
| mobile_app | read-only legacy reference | historical reference only | new features, contracts or authority precedent |

"Production client" identifies the active product surface; it does not certify a
deployed host, account-recovery flow, funded AI capacity or security readiness.
Both clients submit learner interaction; the same server determines authority.
See [root rules](../../AGENTS.md), [Flutter rules](../../deeplingo_app/AGENTS.md)
and [React rules](../../deeplingo_web/AGENTS.md).

## React: current reconnaissance

Evidence: [package scripts/dependencies](../../deeplingo_web/package.json),
[composition](../../deeplingo_web/src/app/container.tsx),
[entry](../../deeplingo_web/src/main.tsx), [routes](../../deeplingo_web/src/App.tsx).

- React 18, strict TypeScript 5, Vite 5 SPA; not Next.js, SSR or React Native.
  Node >=22; existing lockfile; CI selects Node 24. Versions describe manifests,
  not a new dependency upgrade or vulnerability certification.
- React Router 6 BrowserRouter. Auth is eager; product screens are lazy-loaded
  behind RouteSuspense, root ErrorBoundary, auth and backend-profile UI guards.
- TanStack Query 5 caches server reads. AuthProvider owns a disposable learner
  QueryClient/request scope per principal generation; the outer cache retains only
  public languages. Its keyed subtree resets feature workflows on principal change.
  ContainerProvider composes thin API adapters. Practice and Review have separate
  useReducer workflows; forms/player/dialogs use local state/refs. No Redux/Zustand
  or oversized global pedagogical store was found.
- app owns shell/guards/composition; features owns auth, onboarding, home, library,
  video, concept, learningSession, review and progress. lib owns config, navigation,
  auth gateway, API transport/DTOs and Unicode helpers. features/shared/activities
  already shares renderers, answer/feedback mapping and Attempt/Assessment API.
- Browser auth uses GoTrueClient from @supabase/auth-js 2.117.2, not the full
  supabase-js client. Only Auth calls go to Supabase from this client; learner APIs
  go to FastAPI. No direct pedagogical table/RPC writer was found in web source.
- ApiClient attaches the current Bearer JWT per request, validates relative API
  paths, classifies errors and bounds requests with AbortController. Default 20s,
  assessment 30s, Practice next and Review lifecycle up to 45s. Feature decoders
  map unknown JSON to view values; generic transport casts are not validation.
- Browser configuration is VITE_API_BASE_URL, VITE_SUPABASE_URL and
  VITE_SUPABASE_PUBLISHABLE_KEY only. Production origin checks reject insecure/dev
  API origins. Same-origin /api/v1/v3 or configured HTTPS cross-origin is supported;
  backend CORS, TLS and host response headers remain deployment responsibilities.
  No local credentials were read or printed in this audit.
- Web presentation tokens/components live in src/styles.css, app shell and feature
  components; no external component/design-system package was found. A 900px
  breakpoint collapses Watch layout. Labels/status roles and keyboard occurrence
  taps exist; these are not proof of complete accessibility.

Implemented routes: /signin (signup/signin/confirmation notice), /onboarding,
/home, /library, /library/videos/:libraryItemId, its /watch and /practice children,
/review/quick (Quick review, the review on web since M1 D1), /review (no menu or Home entry since
M1 D1; an open old Review session still resumes there) and /progress (redirects to /home since M1 Q1). Watch embeds YouTube, renders trusted transcript spans and
opens prepared Concept content. Practice and Review share raw submission/assessment; the
session screens (Practice, checks, Quick review) share one runner (`useSessionRunner`) for start,
pending-answer recovery, submit/assess and next.
Password-reset completion is not implemented. Historical live-flow records are in
[web product history](../../deeplingo_web/docs/web-product-v1.md); their old results
and blanket authority claims are not a substitute for the findings in this document.

### Consumed backend surface

Paths below are relative to /api/v1/v3. IDs are selectors the server re-authorizes.

| Feature | Current API use | Learner-controlled input |
|---|---|---|
| onboarding | GET /languages, GET/PUT /learner/me/language-profile, POST /learner/me/initialize | requested supported learning/support languages, profile initialization |
| Home/Library | GET/POST /learner/me/library/videos, GET .../{id}, POST .../{id}/retry and .../{id}/learning/retry | URL, owned item selector, explicit retry |
| Watch/Concept | GET .../{id}/playback, .../{id}/transcript, .../{id}/learning-objects/{lo}/concept; POST .../{id}/lookup (any selected span) | item/occurrence selectors, local media interaction |
| Practice | POST .../{id}/learning-sessions, GET /learner/me/video-learning-sessions/{id}/next | start/resume/next request; no selection payload |
| Quick review | GET /learner/me/quick-review, POST /learner/me/quick-review/sessions, GET /learner/me/quick-review/sessions/{id}/next, POST .../activities/{id}/skip, GET/DELETE /learner/me/quick-review/skips | start/next request, skip and restore selectors; own screen (QuickReviewScreen) over the shared session runner |
| shared activities | POST /learner/me/session-activities/{id}/attempts, POST /learner/me/attempts/{id}/assess | raw_response + durable UUID submission_id; assessment uses returned Attempt receipt |
| Review (old sessions, by URL only since M1 D1) | GET /learner/me/review-queue, POST /learner/me/review-sessions, GET .../{id} and .../{id}/next | bounded max_items, session selector |
| Home | GET /learner/me/activity-calendar, GET /learner/me/quick-review, GET /learner/me/continue-learning (M2.2; the card links to Watch, which resumes from the saved workspace) | read only (the web no longer reads skills or the mastery summary, M1 Q1) |

Adapters are feature-owned; no use of legacy Library/ratings, provider override,
generation proof payloads or client-supplied authoritative user_id was found.
The next GET can materialize server content: do not equate its HTTP verb with
side-effect-free execution. Server-managed lifecycle retry is not blind Attempt retry.

## Target React architecture and migration gap

Principle: feature-first frontend + thin backend contracts + server-owned pedagogy.
Keep the current app/features/lib/features/shared arrangement; do not move folders
just to spell app/features/shared or reproduce backend Clean Architecture layers.

| Area | CURRENT | TARGET | MIGRATION GAP |
|---|---|---|---|
| feature ownership | separate screens/adapters/reducers, shared activity transport/rendering | feature-owned workflows with narrow deliberate shared presentation/transport | preserve existing boundaries; no general store or layer ceremony needed |
| server reads | private QueryClient/request scope per principal generation, separate public catalog | identity/language-scoped disposable cache with safe invalidation/cancellation | W01 closed; future language/context changes retain invalidation requirements |
| workflow progression | explicit server completed status and snapshot counts; empty nonterminal state fails recoverably | explicit server terminal status and authoritative counts | W02 closed by parser/reducer/screen/browser gates |
| contracts | handwritten TS interfaces/decoders and Dart models/repositories | reviewed safe API schema, independently generated transport types if worthwhile | W04 parity fixtures and safe OpenAPI inventory first; no codegen in this round |
| authentication | persistent Supabase session plus UX guards, JWT transport, fail-closed scope lifecycle | shared server auth semantics, client-specific reliable lifecycle/recovery | W01 closed; W05 password recovery remains; no SSR/cookie migration proposed |
| design/testing | web CSS and deterministic tests, separate Flutter system | reusable client-specific visuals, equivalent product semantics and failure coverage | W06/W07; no shared domain package or framework installation |

## Authority audit

Scope is current web src and feature adapters, not a fresh backend security audit.
Read projections may contain IDs, server scores/confidence or versions without making
the client their writer. ReviewReducer's ReviewState/ReviewEvent names refer to local
UI state/events, not database scheduling entities.

| Authority | Current web evidence | Audit conclusion |
|---|---|---|
| user identity | Supabase session used for UX, local scope and JWT transport; no authoritative user_id in commands | server JWT verification owns authority; W01 cache isolation closed without adding identity payloads |
| Concept identity | prepared Concept GET and trusted occurrence selectors | no local semantic/sense identity resolution found |
| LearningObject identity | backend spans, codepoint-to-UTF-16 mapping, all overlapping selectors retained | rendering conversion is not occurrence creation |
| activity selection/type | start/resume/next server responses; renderer switch only | no local selection/materialization algorithm found; unsupported renderer fails rather than awarding completion |
| ReviewMode | DTO enum; no caller mode policy/selection found | backend opportunity/provenance remains authoritative |
| expected answer | learner-safe execution decoders; only raw learner answer submitted | no hidden-answer grading found; translation target_text is a source-expression marker and sentence meaning_hint is permitted prompt content, not hidden grading data |
| score/correctness | server feedback; Progress rounds server score to display percentage | no client grading found; decoder parity/finite-value gaps remain W04 |
| Evidence/mastery | no client Evidence creation/mastery writes | exposure and UI feedback must not imply accepted Evidence |
| LearnerSkillState | read-only skills, sample_count >0 display and practice-estimate label | no skill aggregation/write algorithm found |
| ReviewState/FSRS/due dates | queue/progress snapshots; no FSRS library/date scheduling algorithm | no independent review scheduling found |
| completion | Review and Practice require explicit server completed; Practice rejects inconsistent completion | W02 closed; no local terminal fallback or database mutation |
| pedagogical progression | server next request and snapshot counts; no feedback count increment | no local activity index/type selection or fabricated progress |

Safe execution and feedback must exclude expected response, correct-option index,
rubric, hidden semantic targets, Evidence/state mutation proposals, FSRS internals,
provider configuration and raw diagnostics. Ignoring unexpected fields in a client
decoder does not repair server leakage: safe projection must happen before transport.
API error copy may render server-projected text but must not expose raw diagnostic
detail. No client/provider fallback may weaken the canonical semantic schema.

## Authentication and state ownership

Supabase issues/persists sessions; FastAPI verifies the JWT and enforces resource
ownership, including when service-role persistence bypasses RLS. Browser localStorage,
session.user, route guards and cached is_complete are not authorization boundaries.
[getSession loads attached storage](https://supabase.com/docs/reference/javascript/auth-getsession);
the existing backend verifier remains the business boundary, not a new browser verifier.
Public/publishable keys alone may be bundled; service-role, AI, broker and DB secrets
must never be VITE variables, browser fixtures, logs or built assets.

CURRENT after 6B-1A: logout, expiry, unauthorized response and principal changes retire
the learner QueryClient/request scope and keyed feature subtree. Stale transport and
follow-up commands are fenced; B rechecks backend onboarding. Same-user refresh keeps
the scope. Unresolved restoration/logout hides learner UI; errors quarantine it with
safe retry/reload recovery. Only public languages retains its outer cache. No TanStack
persistence exists; Supabase Auth persistence is not learner-query persistence.
Local principal namespaces are never sent as server authority. Relevant language/resource
invalidation after context changes and backend effects remains required.

Server state: owned profile/Library/content readiness, session activity/count/status,
assessed feedback, learner projections, due opportunities and all durable effects.
Local UI state: form text/selected option, dialog, player position, follow setting,
loading phase and in-flight guards. 6B-1C additionally persists a principal-scoped pending transport record (original raw answer, UUID, activity/session selectors and optional receipt) before POST. Flutter uses awaited SharedPreferencesAsync. [6B-1C-R](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) changed React pending transport from localStorage to strict-durability IndexedDB completion before POST after reproducing an immediate process-stop write-back loss; old localStorage records are same-principal migration input only. Reload/restart recovery re-fetches safe execution and retries the original POST or same-receipt Assessment; clearing waits for parsed feedback. Logout/account changes clear/quarantine and fence pending work. Do not persist hidden grading data, feedback scores or duplicate canonical learner state. [6B-1C live evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) covers PostgreSQL/Android; 6B-1C-R proves real hosted React whole-browser process restart and account isolation. A10 is CLOSED on development evidence, not general power-loss or other-environment certification.

Separate Practice/Review reducers are healthy product orchestration, not automatically
duplicated business authority. Likewise Unicode conversion and transcript segment
resolution are presentation utilities that both languages may implement independently.
Neither frontend imports the other or legacy mobile_app.

## Flutter high-level ownership and cross-client consistency

Flutter uses app composition/guarded GoRouter, core API/session/media adapters,
feature repository mappings/BLoCs/widgets, shared activity rendering, and its own
design_system. Its frontend domain values are transport/UI contracts, not the backend
domain. Keep this structure; this task does not re-audit every Flutter state machine.

Both clients should preserve JWT ownership, supported language requests, trusted span
semantics, raw Attempt -> same-receipt Assessment, uncertainty/no fabricated learning
gain, server terminal statuses and truthful failure/retry policy. Product decisions,
not incidental pixel parity, define intended behavior.
Layouts, typography, navigation affordances, media integration, platform lifecycle,
localization and component organization may differ. Shared semantics do not require
shared source code, runtime dependencies or a shared frontend domain package.

Speaking practice ([ADR-014](adr/014-speaking-practice.md)) exists in both clients:
Shadowing and JAM at `/speaking` (web) or `/speaking/jam` (Flutter). In both clients
Shadowing is a mode of the watch screen (`/library/videos/:id/watch?mode=shadowing`)
sharing the screen's single player; the web's old `/shadowing` route redirects there and
Flutter's was removed. Each client captures microphone audio only after a learner
action, converts it to 16 kHz mono PCM WAV in memory (web AudioWorklet + downsampler;
Flutter `record` PCM stream), uploads it with selectors through its ApiClient multipart
method, and renders server feedback. Neither client grades, persists audio or treats
speaking feedback as learner state; live JAM hints come only from server chunk results.

Dictation on the watch screen of both clients (`?mode=dictation`) is local, sentence-by-sentence
practice in the legacy mobile style: the shared player plays one transcript sentence and
pauses, the learner arranges shuffled words (easy) or types the sentence with a
word-length hint (hard), and the client shows a word diff against the transcript it already
displays. Nothing is submitted: it is not an Attempt, Assessment or Evidence and never
changes mastery or review. Graded dictation remains the server's `dictation` activity.

My words ([ADR-020](adr/020-known-and-saved-words.md)) is in both clients:
- Web: `/words`.
- Flutter: `/words`, opened from Progress.

**Saving a word.** The lookup and concept sheets offer "Add to my words". Saving sends
selectors only:
- a lookup span and the offered `sense_id`;
- a dictionary entry and sense, when the learner adds a word by hand;
- or an occurrence.

The server resolves the Concept.

**"I know this".** On the concept sheet, this opens
`/library/videos/:id/known-check/:learningObjectId`. That route runs the existing practice
runner against `POST .../known-checks`; Flutter gives it its own bloc. The client shows
the server's `known` decision. It never sends a known claim, a score or a list name.

**Examples.** Each saved word on My words has an "Examples" toggle. It reads
`GET /learner/me/words/:conceptId/examples`. When the word has none, "Write an example"
posts an empty body and the server writes and checks one. "Practise this word" opens
`/words/:conceptId/practice` (`POST /learner/me/words/:conceptId/practice`), which runs the
existing practice runner on one server-built "choose the meaning" question; the client never
sends options, answers or a known claim. The client labels AI sentences
"Example written by AI" and shows a dictionary example with its source and licence.

The voice companion ([ADR-018](adr/018-voice-companion-conversation.md), phase 1) exists in
both clients at `/companion?entry=video|review|home[&item=<library item>]`, opened from Home,
a prepared video and Review. Each turn reuses the same capture path, uploads WAV with the
opaque signed session ticket, and renders the server's transcript, reply, Vietnamese line,
correction and hint ladder (opened by the learner one level at a time). Reply audio is played
from memory (web object URL, Flutter `just_audio` in-memory source); playback failure never
blocks the text conversation. Clients never decide correctness or send free text to prompts.

## API contracts: CURRENT / TARGET / MIGRATION GAP

CURRENT: React [dto.ts](../../deeplingo_web/src/lib/api/dto.ts) and feature decoders
are handwritten. Flutter [session models](../../deeplingo_app/lib/features/learning_session/domain/learning_session_models.dart),
[feedback models](../../deeplingo_app/lib/features/shared/activity/domain/activity_feedback.dart)
and API repositories independently decode the same JSON families.
No generator command/pipeline was found in the inspected manifests/scripts.
These duplicate transport definitions, not server business rules.

Concrete drift: Flutter permits absent feedback outcome when deriving it from a
boolean correctness field; React requires an explicit supported outcome. React accepts
some unassessed/non-uncertain combinations Flutter rejects; both are manually maintained.
The [backend feedback schema](../../backend/app/modules/assessment/api/feedback.py)
allows optional outcome, while normal service projections can be narrower.
Review transport enums and Practice status/count contracts likewise need parity tests.
Do not infer either decoder is the canonical specification.

TARGET (future proposal, not implemented): reviewed FastAPI learner-facing OpenAPI ->
typed Dart transport contracts/client and typed TypeScript transport contracts/client.
Keep feature UI mappings and safe runtime validation at client boundaries. Generated
types do not grant authority, replace authorization or enforce runtime JSON by themselves.

GAP: inventory active safe endpoints first; avoid generating internal domain/DB models,
broad foundation/proof responses, hidden answers and server-only proposals into clients.
Define nullable/optional/status/enum semantics and compatibility policy; curate safe
schema subsets, add shared sanitized fixtures and drift checks, then approve generator
versions and review output in separate client packages. No codegen/dependency/shared
package is introduced in 6B-0A.

## Design systems, accessibility and verification strategy

Web reuses its CSS tokens, shell, feedback/error patterns and shared activity components;
Flutter reuses its own tokens/widgets/motion. Business meanings (uncertain, due, saved,
ready, complete) must stay consistent even if visual systems differ.
Expect keyboard access, visible focus, semantic labels, modal focus/escape/restoration,
screen-reader loading/error states, responsive layouts and reduced-motion behavior.
ConceptSheet currently declares a modal without focus lifecycle, and Watch smooth
follow ignores reduced-motion preference; W06 is behavioral debt, not style preference.

Existing web gates: strict typecheck, Vitest/Testing Library unit+component tests,
Vite production build, exposure audit, 115 KiB initial gzip budget, deterministic
Playwright fixtures; no lint script/ESLint setup found. GitHub quality workflows configure mandatory
jobs, but hosted branch-protection requirements were not inspected.
See [CI commands](../../deeplingo_web/docs/ci.md) and
[deployment boundary](../../deeplingo_web/docs/web-boundary.md).

6B-1A adds mounted A -> B cache/receipt isolation, pending-response fencing,
expiry/restoration/logout failure and nonterminal/empty/uncertain Practice gates.
Remaining focused gates: wider malformed/unknown safe DTOs, forbidden authority/leakage,
immutable Attempt ambiguity,
same-receipt assessment retry, span Unicode/overlap, keyboard/modal and narrow viewport.
Use Flutter repository/BLoC/widget tests and analysis for affected mobile contracts.
Backend changes still require server wrong-owner/authority tests and full regression.

Deterministic mocked browser tests prove rendering/contracts, not hosted RLS,
backend persistence, provider capacity or media availability. Existing real Product E2E
scripts are separate manual/release gates with authorized disposable development
learners and guarded cleanup; never delete shared content. No live E2E was run here.

## React debt register

No runtime fix is authorized by this register. MUST items gate web expansion and
relevant public/shared-device use; documentation PASS does not waive them.

| ID / classification | Evidence and risk | Required direction / focused gate |
|---|---|---|
| W01 CLOSED BY 6B-1A | AuthProvider retires private learner cache/request scope and remounts workflows on principal transition; public catalog stays separate. | Mounted same-user, logout/direct switch, expiry/failure/race tests plus browser A->logout->B and B onboarding recheck pass; JWT ownership unchanged. |
| W02 CLOSED BY 6B-1A | Only explicit consistent server completed can terminate Practice; empty/planned/materialization/error remain nonterminal and count estimates were removed. | Decoder/reducer/mounted screen/browser tests pass; retry uses same server session /next; no backend contract change. |
| W03 CLOSED FOR ATTEMPT RECONCILIATION ON DEVELOPMENT | 6B-1C adds shared UUID/raw-response recovery; hosted migration/concurrency and Android native process-death passed. 6B-1C-R isolates localStorage write-back loss, adds strict IndexedDB write-before-POST and proves real same-profile React browser-process restart. | A10 CLOSED on development proof; preserve same-key retry/principal isolation. No reload, synthetic persistence or memory reconstruction was credited as process-death certification; other frontend debt remains separate. |
| W04 SHOULD FIX DURING 6B | handwritten TS/Dart contracts differ; ApiClient generic casts do not validate; parseAudioPayload accepts any string provider/video ID despite old boundary doc's ID-validation claim; Watch message handler checks neither event origin nor iframe source, and commands use wildcard target; feedback score parser lacks explicit finite check. | Safe runtime decoder parity/negative fixtures, trusted media/message constraints and schema inventory before optional codegen. Current message data affects local position only; no server authority or arbitrary-origin exploit is asserted. |
| W05 SHOULD FIX DURING 6B (PARTIAL) | 6B-1A handles restoration/logout errors and expiry as required for W01 isolation; password-recovery completion is still absent. | Keep lifecycle regression gates; password recovery remains separately scoped release work, not closed by W01. |
| W06 SHOULD FIX DURING 6B | Concept modal lacks focus trap/restore/Escape; Watch smooth follow lacks reduced-motion handling; deterministic browser viewport fixed at desktop. | Keyboard/modal, reduced-motion and narrow viewport tests; do not claim WCAG certification. |
| W07 SHOULD FIX DURING 6B (PARTIAL) | 6B-1A adds mounted identity switching and planned/null completion coverage; no configured hooks lint gate despite conditional useEffect in DictationRenderer/useContainer fallback. | Preserve new regression gates; consider narrowly scoped hooks linting separately, no tool installation here. |
| W08 SAFE TO DEFER | Practice/Review have small duplicated renderer switches/feedback presentation while transport and renderers are already shared. | Consolidate only when a demonstrated behavior drift warrants it; separate reducers are not themselves debt. |
| W09 POST-V1 | no automated safe-schema generation/drift pipeline or executable frontend dependency-boundary checks was found. | After safe contracts/feature boundaries stabilize, evaluate small CI checks if drift persists; not a prerequisite for manual W01/W02 fixes. |

No separate frontend ADR is needed: [ADR-003](adr/003-server-owned-learner-authority.md)
already applies server authority to all clients.

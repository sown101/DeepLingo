# DeepLingo Frontend V2 (F2)

Independent Flutter entry point. The legacy `../mobile_app` remains reference-only.
The backend is authoritative for activity selection, answers, assessment and review.

Run with build-time configuration (publishable/anon key only; never service-role):

```powershell
flutter run --dart-define=DEEPLINGO_API_BASE_URL=https://YOUR-API/api/v1/v3 --dart-define=SUPABASE_URL=https://YOUR-PROJECT.supabase.co --dart-define=SUPABASE_PUBLISHABLE_KEY=YOUR-PUBLISHABLE-KEY
```

`app/` and `core/` contain bootstrap, guarded routing, Supabase session
lifecycle, JWT injection, centralized 401 invalidation, repository injection,
and API JSON/error handling. Auth is a functional vertical slice: the existing
production UI dispatches to `AuthBloc`, which owns business state and calls a
narrow `AuthRepository` over `SessionManager`.

Sign-up handles both Supabase outcomes: an immediate session enters the app,
while a null session renders the existing inbox-confirmation presentation.
Password recovery currently relies on the Supabase project's configured
`SITE_URL`. Android/iOS recovery deep-link registration and an in-app
password-reset completion route are intentionally deferred until that product
contract is defined.

F2 adds the authoritative learner language profile. After authentication the
`OnboardingBloc` loads `/learner/me/language-profile` and the backend-supported
language list. Incomplete learners remain in production onboarding; saving both
the learning and explanation languages persists them and lets the guarded
router enter Home. Complete returning learners go directly to Home.

`features/review/application/activity_renderer.dart` is the presentation handoff:
MCQ, CLOZE, DICTATION or unknown execution can be rendered without coupling
review orchestration to any activity-specific widget.

Ownership: Codex owns `core/**`, `app/` infrastructure, `features/*/{data,domain,application}/**`
and integration tests. Antigravity owns `design_system/**`,
`features/*/presentation/**`, visual assets and motion. Structural pages in
`app/app_shell.dart` and `app/router.dart` are replaceable at that boundary.

Support language now means the language used for explanations and semantic
learner responses; it is not necessarily the UI locale. The Flutter domain
stores canonical codes only, while display labels and icons remain presentation
concerns. Assessment responses are the learner-safe feedback projection only
(see [F3 review integration](F3_REVIEW_INTEGRATION.md)).

F2 tests cover profile repository and Bloc behavior, backend-owned language
options, production onboarding wiring, completion-aware routing, session
restoration, JWT authorization, and the existing auth/design-system regressions.
Later slices added review sessions (F3), video Practice, durable Attempt recovery and
non-evidential speaking practice ([ADR-014](../docs/architecture/adr/014-speaking-practice.md)).

On Windows when the Pub plugin cache is on `C:` and the project on `D:`, this
starter disables Kotlin incremental compilation in `android/gradle.properties`
to avoid Kotlin's cross-drive incremental-cache failure.

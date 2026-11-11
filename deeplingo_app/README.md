# DeepLingo Frontend V2 (F2)

Independent Flutter entry point. The old `mobile_app` client was removed and stays in git history.
The backend is authoritative for activity selection, answers, assessment and review.

Run with build-time configuration (publishable/anon key only; never service-role):

```powershell
flutter run --dart-define=DEEPLINGO_API_BASE_URL=https://YOUR-API/api/v1/v3 --dart-define=SUPABASE_URL=https://YOUR-PROJECT.supabase.co --dart-define=SUPABASE_PUBLISHABLE_KEY=YOUR-PUBLISHABLE-KEY
```

For Android release signing, use a private `android/key.properties` with
`storeFile`, `storePassword`, `keyAlias` and `keyPassword`. Keep the file and
the upload keystore out of Git. With the intended API and publishable key in a
local defines file, run `flutter build appbundle --release --dart-define-from-file=<defines.json>`.
Without a signing configuration, the release bundle is unsigned.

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

Support language now means the language used for explanations and semantic
learner responses; it is not necessarily the UI locale. The Flutter domain
stores canonical codes only, while display labels and icons remain presentation
concerns. Assessment responses are the learner-safe feedback projection only
(the review session endpoints were removed from the backend in B3, 2026-10-26; see STATUS).

F2 tests cover profile repository and Bloc behavior, backend-owned language
options, production onboarding wiring, completion-aware routing, session
restoration, JWT authorization, and the existing auth/design-system regressions.
Later slices added video Practice, durable answer recovery and non-evidential speaking
practice. The Flutter review screens still call routes removed in B3 and are not updated yet.

Live device smokes in `integration_test/` are development-only and not run in CI.
They use a disposable development learner (never a service-role key) supplied
through a private defines file alongside the run-time defines above, e.g.
`flutter test integration_test/<file> -d <device> --dart-define-from-file=<private.json>`;
remove that learner afterwards ([Flutter rules](AGENTS.md)).

| File | Extra defines |
|---|---|
| `video_player_smoke_test.dart` | `SMOKE_EMAIL`, `SMOKE_PASSWORD`, `SMOKE_LIBRARY_ITEM` |
| `concept_interaction_smoke_test.dart` | the above plus `SMOKE_LEARNING_OBJECT` |
| `learning_session_product_flow_test.dart` | `V6A8_E2E_EMAIL`, `V6A8_E2E_PASSWORD`, `V6A8_E2E_LIBRARY_ITEM_ID` |
| `home_progress_product_flow_test.dart` | `V6A9_E2E_EMAIL`, `V6A9_E2E_PASSWORD`, `V6A9_E2E_LIBRARY_ITEM_ID` |
| `new_user_signup_v6a10_test.dart` | `V6A10_E2E_EMAIL`, `V6A10_E2E_PASSWORD` |
| `full_new_user_product_v6a10_test.dart` | the above plus `V6A10_E2E_ONBOARDED`, `V6A10_E2E_PRACTICE_COMPLETED` |
| `manual_video_smoke.dart` | `SMOKE_EMAIL`, `SMOKE_PASSWORD`; an entrypoint for manual touch/lifecycle checks (`flutter run -t integration_test/manual_video_smoke.dart`) |

On Windows when the Pub plugin cache is on `C:` and the project on `D:`, this
starter disables Kotlin incremental compilation in `android/gradle.properties`
to avoid Kotlin's cross-drive incremental-cache failure.

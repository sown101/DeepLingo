# 5L-3 Authenticated Android Product Loop Smoke

> Historical smoke evidence. OpenCode references describe the former provider
> used for this test, not a supported current runtime option. See
> [the current provider policy](semantic-provider-environment-policy-v5l2.md).

## Verdict

**PASS WITH DEBT.** A real authenticated Android learner completed a
server-authoritative mixed review session against the development FastAPI
backend, hosted development Supabase, and OpenCode Go. The resulting attempts,
assessments, assessment applications, mastery, skills, review states, and
review events were persisted, and the app reached both completion and an empty
review state.

The remaining debt is runtime quality rather than a contract or persistence
failure: OpenCode generated several structurally valid MCQs that failed the
existing grounding/semantic validator before a later retry passed, semantic
feedback took tens of seconds, and exact audible/sample-level DICTATION timing
was not certified by emulator automation.

## Environment

- Date: 2026-09-21
- Backend environment: `development`
- Backend: real FastAPI process on the development workstation
- Android backend URL: development Dart define using `10.0.2.2:8000`
- Database/Auth: authorized hosted development Supabase project
- Semantic provider: `AI_PROVIDER=opencode_go`
- Semantic model: `glm-5.3-flash`
- Provider API shape: OpenAI-compatible, strict structured output through the
  existing `LLMProvider` adapter
- No production infrastructure was contacted.
- No database migration was created.

## Android target and build

The actual Flutter V2 entrypoint ran on the Android emulator
`Medium_Phone_API_36.1` (`emulator-5554`). A split x86_64 debug APK was used for
the installed smoke because the emulator data partition could not fit the
approximately 157 MB universal debug APK. This was a packaging-only test
adjustment; the final normal debug APK build also passed.

Clean and final Flutter gates:

- `flutter pub get`: pass; five newer incompatible package versions reported
- `flutter analyze`: pass, no issues
- `flutter test`: pass, 101 tests
- `flutter build apk --debug`: pass

## Backend runtime

The real backend ran on `0.0.0.0:8000`; Android reached it through `10.0.2.2`.
The existing health endpoint returned `healthy` with Supabase and Neo4j
connected and reported the `development` environment.

The final runtime used a small local launcher that reads the owner-managed
OpenCode credential outside the repository, exports development-only provider
configuration for the child process, and never prints the key. Runtime logs
recorded six successful OpenCode chat-completion responses, no provider HTTP
errors, no API 5xx response, and no matches for configured secret labels or
authorization-header values.

## Auth and onboarding

A uniquely named `DEV_E2E_ANDROID` account was created through the Supabase Auth
admin development mechanism. Credentials and JWTs were not printed. The app
was launched at its real Splash/Auth/Sign In route and the account was entered
through the production sign-in UI.

Reinstall/relaunch with application data retained restored the authenticated
Supabase session and routed directly to onboarding, proving the
`SessionManager`/router restore path.

The learner selected English as the learning language and Vietnamese as the
support language through the real onboarding UI. The first save exposed a real
ordering defect: the language preference write ran before the required profile
row existed and the hosted database rejected it by foreign key. The smallest
coherent fix makes onboarding call authenticated learner initialization before
updating the language profile. The UI was rebuilt and the same flow then saved
successfully, routed to Home, and database inspection confirmed:

```text
learning language = en
support language = vi
is_complete = true
```

## Review fixture

After profile completion, a guarded development-only helper seeded five
distinct due review states and their real trusted content graph:

| Review mode | Activity |
|---|---|
| `concept_to_meaning` | MCQ |
| `meaning_to_concept` | CLOZE |
| `audio_to_text` | DICTATION |
| `text_to_meaning` | TRANSLATION |
| `production_prompt` | SENTENCE_BUILD |

The fixture included Concepts, LearningObjects, transcript segments, a
transcript, translations, a public YouTube source for the DICTATION window,
concept mastery, and review states. The helper refuses non-development use,
requires an explicit seeding flag, verifies the exact configured project, and
scopes cleanup by the temporary user plus a unique marker.

Before the session there were no attempts, assessments, assessment
applications, review events, or review sessions. All five mastery rows and all
five review states were at version 0.

## Learner flow and activity outcomes

The learner opened Review from the production bottom navigation and started
the session through the production UI. The server assembled one mixed session
of five activities. One `ReviewBloc` retained the server session across every
activity, feedback state, and transition.

### MCQ

OpenCode MCQ materialization was variable: several real responses were rejected
by the unchanged strict activity validator and the app showed the generic safe
"Review paused / This activity is unavailable" state. A later retry produced a
grounded four-option MCQ. The learner selected the known correct option,
received server-declared Correct feedback, and continued. The persisted path
produced recognition evidence.

No schema, grounding check, retry bound, or leakage gate was weakened. A
separate guarded diagnostic generation passed structure, source grounding,
semantic correctness, and evidence policy, confirming provider-output
variability rather than malformed fixture content.

### TRANSLATION

The screen displayed the source context, highlighted `putting it off`, showed
Vietnamese response guidance, accepted multiline text, and did not display the
hidden contextual meaning or reference translation. The deliberately unrelated
response `river bank` reached the real semantic provider and produced the
learner-visible Incorrect branch.

### SENTENCE_BUILD

The screen displayed the canonical target `carry something out`, its Vietnamese
meaning hint, English production guidance, and a multiline field. The hidden
source occurrence was not visible. The original response
`We carried the project out successfully.` reached the real semantic provider
and produced the Correct branch.

### DICTATION

The renderer showed a four-second trusted YouTube source window. Play enabled
replay, progress moved, and replay worked. The app was backgrounded and
foregrounded during this activity; it returned to the same activity with the
session and playback UI state intact. Text submission produced Correct feedback
and listening evidence.

Automation could verify seek/replay/progress/lifecycle behavior but could not
aurally certify the precise content or sample-accurate pause boundary. Existing
controller tests cover trusted-start seeking and end-boundary pause behavior.

### CLOZE

The provider-generated cloze was grounded in `I kept putting it off.` and asked
for the missing word. Submitting `putting` produced server-declared Correct
feedback and recall evidence.

## Semantic runtime behavior

Both required semantic branches passed through real OpenCode calls:

- TRANSLATION: unrelated answer -> rejected/Incorrect
- SENTENCE_BUILD: legitimate original target-expression use -> accepted/Correct

Provider identity, prompts, confidence, rationale, semantic target, contextual
meaning, and reference translation were not exposed to Flutter. The canonical
structured schema, extra-field prohibition, bounded timeout, leakage checks,
and prompt-injection defenses remained unchanged.

The live assessment calls completed within the configured provider timeout but
learner-visible feedback was slow, observationally about 30-40 seconds in this
run. AI MCQ materialization also required retries before a valid grounded result
was accepted.

## Lifecycle, retry, and continuity

The Android background/foreground check did not create a duplicate attempt or
lose the active review item. Materialization retries occurred before attempt
submission and safely reused the reservation.

A post-attempt assessment failure was not injected because no existing safe
development failure switch was available. This optional live case remains
covered by automated Flutter tests proving that assessment retry reuses the
same attempt ID. It was not claimed as a live result.

## Learner-safe API and authority audit

Representative Android requests and backend responses were inspected alongside
the production client serializers and leakage tests. Flutter sent only the
activity-specific learner response. It did not send an authoritative user ID,
concept override, review mode, score, evidence, FSRS rating, provider, or model.

Learner execution and feedback responses did not contain expected-response
payloads, semantic rubrics, reference translations, grading-only contextual
meaning, ReviewState/FSRS internals, provider prompts/confidence/rationale, JWTs,
or service-role material. Runtime errors remained generic; no database,
PostgREST, provider, token, or stack-trace detail appeared in the Android UI.

## Persistence verification

Immediately after the primary five-item session, hosted-database inspection
showed:

```text
Attempts                5
Assessments             5
AssessmentApplications  5
ReviewEvents            5
Assessment-linked events 5
Learning session        completed
```

Each of the five materializations was active. Every review event covered the
expected explicit mode, and every assessment had exactly one application and
at most one review event.

All mastery dimensions required by the round received real evidence. After the
primary session, recognition, recall, listening, and production were 0.5 on
their respective concepts. Comprehension had one sample but score 0.0 because
the TRANSLATION response was intentionally incorrect.

Skill aggregation changed only according to existing policy. After the primary
session:

| Skill | Score | Confidence | Samples |
|---|---:|---:|---:|
| grammar | 0.5 | 0.142 | 1 |
| listening | 0.5 | 0.150 | 1 |
| reading | 0.25 | 0.271 | 2 |
| vocabulary | 0.75 | 0.277 | 2 |
| pronunciation | 0.0 | 0.0 | 0 |
| speaking | 0.0 | 0.0 | 0 |

The five exact ReviewStates each moved from version 0/reps 0/new to version
1/reps 1/learning. The intentionally incorrect translation recorded one lapse
and a one-minute due interval; the other primary results recorded no lapse and
ten-minute due intervals.

Because the mixed session and provider calls lasted longer than the shortest
intervals, the incorrect TRANSLATION and later the original MCQ naturally
became due again during the smoke. Both follow-ups were completed through the
normal UI. The final audit then showed seven attempts, assessments,
applications, and assessment-linked review events, with no duplicate mutation.
The translation comprehension score became 0.5 over two samples; recognition
became 0.75 over two samples. Three sessions were server-declared completed.

## Completion and empty state

The fifth feedback advanced through the server `next` route to the production
"Review complete / Your progress has been saved" UI. After consuming the two
legitimately re-due items, starting Review again returned the production
"You're all caught up / There are no review items due right now" state. No fake
activity was displayed.

## Android UX observations

- No overflow was observed on MCQ, TRANSLATION, SENTENCE_BUILD, DICTATION,
  CLOZE, feedback, completion, or empty-state screens.
- Multiline fields remained usable with the Android keyboard and the submit
  button stayed visible.
- Loading, disabled-submit, correct, incorrect, completion, paused/retry, and
  empty states rendered safely.
- Target highlighting and language guidance were clear.
- The Home content area was visually sparse for this fixture, although bottom
  navigation and Review entry were functional.
- Dark theme was not exercised.
- Screenshots were captured outside the repository for review-session,
  semantic-activity, dictation, feedback, completion, and empty-state evidence.

## Cleanup

Cleanup returned `status=clean` with no errors. It removed only the temporary
Auth user and the known user-scoped/uniquely marked fixture data, including
attempts, assessments, applications, review events, sessions, activities,
materializations, review states, mastery, skill states, preferences, profile,
concepts, learning objects, transcript content, and video. The external runtime
state file containing temporary credentials was deleted. No unrelated
development data was targeted.

## Code and configuration changes

Backend production code and schema were unchanged. Added development tooling:

- `scripts/smoke_android_product_loop.py`
- `scripts/run_v5l3_backend.ps1`

Flutter production change:

- onboarding now initializes the authenticated learner/profile before saving
  the language selection.

Flutter test change:

- repository coverage now verifies the initialize-then-update request order,
  request bodies, and bearer-token use.

No credentials, provider keys, JWTs, temporary learner identifiers, or project
secrets are stored in these files.

## Regression

Backend:

- `python -m pytest`: 940 passed, 6 opt-in live-provider tests skipped
- `python -m compileall app test`: pass
- `git diff --check -- app docs test supabase requirements.txt scripts`: pass
- `python -m pip check`: no broken requirements

Flutter:

- `flutter pub get`: pass
- `flutter analyze`: pass, no issues
- `flutter test`: pass, 101 tests
- `flutter build apk --debug`: pass

## Remaining debt and readiness

- OpenCode AI activity generation is not consistently accepted by the existing
  strict MCQ validator; retries recovered, but the variability and learner wait
  are development-provider debt.
- Semantic feedback latency is high for an interactive review product.
- DICTATION source-window behavior passed visual/device interaction checks, but
  exact audible/sample-level timing still needs a human device pass.
- The optional live post-attempt assessment-failure retry and live
  partial/uncertain semantic branches were not exercised.
- The short learning intervals can mature while a long provider-backed session
  is still in progress; behavior is correct but can surprise the learner.
- Production semantic-provider selection remains intentionally deferred.

Product Loop V2 is **PROVEN WITH DEBT**. The Adaptive Learning Core V1 is
**READY FOR FINAL AUDIT**. The recommended next phase is:

```text
Adaptive Learning Core V1 — Final Architecture & Product Audit
```

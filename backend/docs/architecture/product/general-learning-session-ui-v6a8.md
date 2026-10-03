# 6A-8 — General Learning Session UI

## Architecture and ownership

Flutter V2 now has `features/learning_session/{data,domain,application,presentation}`.
The app-scoped `LearningSessionBloc` owns video Practice orchestration and is
separate from `ReviewBloc`. Both features use the shared, learner-safe
`ActivityExecution`, `ActivityRenderer`, composite registry, typed answer and
assessment-feedback models, CLOZE/DICTATION widgets, and bounded YouTube
source-window playback. Review-specific queue, ReviewMode, session lifecycle,
and assessment provenance remain in the Review feature. Compatibility exports
preserve the existing Review imports and renderer tests.

## Server contract and state machine

The Video Detail CTA reads the backend `learning_status` field:

| Backend status | Learner presentation |
| --- | --- |
| `not_started`, `processing` | Preparing learning material |
| `ready` | Practice |
| `no_content` | No practice items are available |
| `failed` | Product-safe preparation failure |
| unknown | Practice availability temporarily unavailable |

No LearningObject count is used to infer readiness. A Practice tap sends only
the Library item identity to
`POST /learner/me/library/videos/{library_item_id}/learning-sessions`.
Start returns a summary, not an execution, so the client then calls
`GET /learner/me/video-learning-sessions/{session_id}/next`. A resumed session
uses the returned server session ID and server-selected execution; route leave
and return reuses the single app-scoped BLoC and asks the server to resume.

The BLoC stages are idle, starting, loadingNext, ready, submittingAttempt,
assessing, showingFeedback, completed, unsupportedActivity, and error. It does
not calculate activity indices, select a next type/Concept, grade answers, or
infer completion. Feedback remains visible until the learner selects Continue,
which calls `/next`.

## Attempts, assessment, and error recovery

Learning Session and Review share the same API Attempt/Assessment adapter:

- CLOZE and DICTATION submit only `{"raw_response":{"text":"…"}}`.
- Attempt responses are decoded to the Attempt ID; assessment is a separate
  request to `/learner/me/attempts/{attempt_id}/assess`.
- Learner feedback decodes only status, outcome, correct, score, and
  feedback_text. The UI does not expose expected answer, evidence, mastery,
  skills, ReviewState, FSRS, or provider metadata.
- Assessment retry retains and reuses the same Attempt ID, including when the
  learner leaves a route and returns or opens a different video in the same
  app process. It never creates another response merely to retry assessment.
- Start, `/next`, and materialization failures have distinct retry actions.
  A materialization failure retries the same durable session activity without
  substituting another type.
- An unknown execution uses the shared defensive renderer and cannot submit.

The current backend has no learner-facing attempt lookup/reconciliation route
for an ambiguous Attempt-creation timeout. The BLoC therefore pauses that
session activity and never offers a submit retry; its in-memory guard survives
route changes and same-process resume. After an operating-system process
restart, the client cannot know whether the POST committed, so the guard is
lost. This remains explicit recovery debt until a server-authoritative
Attempt-reconciliation contract exists.

## Shared presentation and lifecycle

The existing Review activity renderers were moved to
`features/shared/activity/presentation`; Review keeps thin exports and continues
to use its own shell/BLoC. The shared renderer registry includes MCQ, CLOZE,
DICTATION, TRANSLATION, SENTENCE_BUILD, and UnknownActivity. CLOZE treats the
backend's six-underscore marker as one blank. DICTATION reuses the existing
bounded YouTube player, trusted source identity/timing, play and replay
controls, and pauses playback when the app backgrounds.

Active route leave asks “Leave practice? Your session will stay available to
resume.” It does not mark the server session complete. Completion displays
“Practice complete” and “Your progress has been saved.”, then returns to Video
Detail; it does not route directly to Review.

## Android runtime and persistence proof

The guarded E2E used the real Flutter V2 Android app and emulator, a disposable
Supabase Auth learner, the running FastAPI service, hosted development
Supabase, and the already naturally prepared video. Setup used the regular
authenticated learner/profile and Library APIs to associate the existing
video. It did not seed LearningObjects, Concepts, or ReviewStates.

Observed in the app: sign in → Library → ready Video Detail → Practice → CLOZE
→ server feedback → DICTATION → trusted source-window play/replay → server
feedback → server-reported completion → Back to video. The app returned to
Video Detail after completion.

The post-run service-role verification found one completed LearningSession,
two SessionActivities (CLOZE and DICTATION), two Attempts, two Assessments, two
AssessmentApplications, two ConceptMastery rows, six LearnerSkillState rows,
two ReviewStates, and two ReviewEvents. No per-assessment duplicate
application/event was present. One learned Concept appeared in the authenticated
normal Review queue. The two authoritative ReviewState `due_at` values were
`2026-09-24T17:43:45.129546+00:00` and
`2026-09-24T17:44:08.701802+00:00`; Flutter did not alter FSRS timing.

Guarded cleanup completed and removed the disposable learner, Library
association, sessions, attempts, assessments, applications, mastery/skills,
ReviewStates, and ReviewEvents. Shared naturally prepared video content was
retained.

## Verification

- `flutter pub get` — passed.
- `flutter analyze` — no issues.
- `flutter test` — 191 passed.
- `flutter build apk --debug` — passed.
- Focused backend 6A-7/6A-7B contract tests — 23 passed; no backend production
  code or schema changed in this round.
- Android authenticated product-flow E2E — passed with persisted backend
  verification and cleanup.
- `mobile_app/**` — unchanged.

## Remaining debt and 6A-9 handoff

Attempt creation is append-only and cannot be reconciled after an ambiguous
network timeout across an app process restart; the client deliberately locks
that activity rather than risking a duplicate. The UI's app-scoped guard covers
route transitions and same-process resumes, but a general server readback or
idempotency contract is still needed for cold-start recovery.

Next: **6A-9 — Home / Progress Integration**. It can consume server-owned
Mastery, Skill, and Review summaries; it must not move those responsibilities
into Flutter.

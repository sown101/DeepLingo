# F3 Review Session Production Integration

> Obsolete: the review session endpoints were removed in B3 (2026-10-26). Kept for history; see docs/product/STATUS.md.

The Flutter client uses only learner-facing `/api/v1/v3` routes. It stores the
server session ID, safe progress, current learner-visible execution, completion
status, and safe assessment feedback. It does not decode or retain candidates,
review-state identity/version, learning-object identity, expected answers,
mastery, FSRS, validator, evidence, or materialization internals.

## Lifecycle

`ReviewBloc` is the single business-state owner:

`idle → loadingSession → ready → submittingAttempt → assessing → showingFeedback → loadingNext → ready/completed`

`POST /learner/me/review-sessions` creates or resumes. Every next activity comes
from `GET /learner/me/review-sessions/{id}/next`; completion is accepted only
from the server response. MCQ sends `selected_option`; CLOZE and DICTATION send
`text`. The feedback sheet is populated only by the assessment endpoint.

## Retry classification

- Queue preview and session state: **SAFE RETRY** (read-only GET).
- Start/resume: **SAFE EXPLICIT RETRY** (backend resumes an active session).
- Attempt creation: **RELOAD STATE FIRST**. It is append-only and has no client
  idempotency key, so the Bloc never automatically resubmits after an ambiguous
  network failure.
- Assessment: **SAFE RETRY** using the same attempt ID. Assessment persistence
  and assessment application are attempt/assessment-idempotent.
- Next: **SAFE RETRY**. Backend materialization/resume remains authoritative.

An unresolved product debt remains after an ambiguous attempt response: the
current learner API cannot discover an unassessed attempt receipt. Reloading is
safe, but a later learner-initiated resubmission can create a second attempt.

## Assessment feedback

The backend assessment route now returns only `status`, `correct`, `score`, and
`feedback_text`. Correct answers are not revealed because no intentional safe
reveal contract exists. Internal feedback, evidence, mastery, skill state,
review scheduling, and diagnostics are excluded at the FastAPI response model.

## DICTATION playback

The production adapter uses the YouTube IFrame player, cues the trusted video
ID/window, seeks to `start_ms`, monitors player position at 50 ms intervals, and
pauses near `end_ms`. Replay always seeks to the same server-provided start.
Provider, initialization, seek, network, and availability failures become a
recoverable playback error and are never submitted as learner evidence.

YouTube/WebView scheduling and network buffering mean the end boundary is not
sample-accurate. No FFmpeg clipping is used. Device precision remains runtime
quality debt until an Android device/emulator smoke test is available.

# 6A-7 — Video to learning session

The activity-selection and CLOZE-generation sections below record the
original 6A-7 result. The current server policy and uncapped completion proof
are in [6A-7B learning activity policy](learning-activity-policy-v6a7b.md).

## Contract and entrypoint

`POST /api/v1/v3/learner/me/library/videos/{library_item_id}/learning-sessions`
accepts an empty body and derives the learner from the authenticated JWT. The
Library association must belong to that learner. The global Video must be
`learning_status=ready` with a positive usable-object count, and the learner's
support language must match the prepared language. Missing ownership is 404;
unready or unsupported material is a learner-safe 409. The client cannot
select Concepts, LearningObjects, activity types, scores, or ReviewModes.

The server's candidate universe is the video's prepared LearningObjects on
its original transcript. Each occurrence must have an exact source span, a
same-language Concept, and the support-language enrichment for that Concept
sense with a nonempty explanation. Historical unresolved or unenriched rows
are excluded. Prepared content stays global; learner preference, skill state,
ConceptMastery, and relevance are loaded from authoritative learner records.

`PlannerService.order_candidates_for_learning_objects` runs the existing
CandidateGenerator, EligibilityEvaluator, CandidateScorer, DiversitySelector,
and Sequencer over this bounded pool. Candidate identity and the existing
unknown-Concept discovery relevance are unchanged. Selection is by Concept
identity, not surface spelling, so different senses remain independent. The
video entrypoint adds a one-per-Concept limit to avoid teaching repeated
occurrences of the same sense in one short session; the preexisting
same-activity diversity limit remains in force. The V1 policy chooses at most
three activities and permits MCQ, CLOZE, and DICTATION. WATCH is redundant
after a watch-to-practice entry. Existing NOTICE execution does not present
the prepared contextual meaning/explanation and is deferred until that
learner-facing contract is integrated. TRANSLATION and SENTENCE_BUILD remain
review modes, not first-learning candidates.

## Durable session and progression

The result is an existing `LearningSession(type=practice)` with
`goal.origin=video_learning`, not a review session or a parallel table.
Review provenance is false and no ReviewState ID/version is fabricated. An
atomic, service-role-only PostgreSQL function rechecks Library ownership,
readiness, occurrence grounding, and enrichment, then inserts the session
and its SessionActivities in one transaction. A partial unique index permits
only one planned/active session per `(user_id, video_id, origin)`; concurrent
double taps and response-lost retries resume that session. Completed sessions
are never rewritten. A new start after completion may create a new session.

The start DTO contains only session ID, status, creation/resume flag, count,
and next activity ID. `GET /api/v1/v3/learner/me/video-learning-sessions/
{session_id}/next` owns progression. It checks the authenticated owner and
current Library association, chooses the first unassessed activity, and uses
the existing generation → validation → persistence → execution path lazily.
Only the existing execution DTO is exposed; expected answers and planner
diagnostics remain server-side. A materialization failure is fail-closed and
retryable. Committed AssessmentApplication records, not client claims, mark
activities complete. When all are complete, the server persists session
`status=completed` and returns a completed DTO.

The ordinary Attempt and Assessment endpoints remain the only response and
grading protocol. Their evidence drives ConceptMastery and LearnerSkillState
through the existing assessment application transaction. No video-specific
grading or mastery write exists.

## First learning to Review

An eligible, genuinely assessed first-learning activity can initialize one
ReviewState for its policy-derived ReviewMode: MCQ → concept-to-meaning,
CLOZE → meaning-to-concept, DICTATION → audio-to-text. The state is first
represented as NEW/version 0, then the existing Python FSRSAdapter computes
the first transition. A focused service-role-only RPC inserts that initial
state and calls the existing atomic AssessmentApplication RPC in the same
transaction. Mastery, skill, state, ReviewEvent, and application therefore
commit together; a conflicting or replayed application cannot double-apply
FSRS. The RPC verifies assessment/attempt/session provenance and the trusted
activity-to-mode mapping. No ReviewState is created on session start, mere
materialization, uncertain/no-evidence assessment, or high-confidence partial
evidence that the existing policy excludes from FSRS. Existing review-origin
paths retain their prior behavior.

## Runtime gate and handoff

The guarded smoke uses the naturally prepared public video from 6A-6. It
creates only a disposable authenticated learner and Library association,
never a Concept, LearningObject, or ReviewState fixture. It checks concurrent
start/resume identity, zero pre-assessment ReviewStates, normal Attempt and
Assessment endpoints, first ReviewState/Event creation, assessment retry
idempotency, server completion, mastery/skill persistence, and later review
queue visibility. All disposable learner data is removed afterward. The
explicit qualified OpenRouter development model is used; there is no
provider fallback. A guarded API process may set `ALLOW_TEST_SEEDING=true`,
`V6A7_SMOKE_MAX_ACTIVITIES=1`, and `V6A7_SMOKE_DETERMINISTIC=true` in development
to reduce the live smoke to one deterministic DICTATION. This isolates the
session/evidence/review gate from development OpenRouter CLOZE availability;
it never changes the production three-activity MCQ/CLOZE/DICTATION policy or
accepts a client-selected cap/type. The live result and any environmental
limitations must be reported alongside this document rather than inferred
from unit tests.

On 2026-09-24, the guarded development run against the naturally prepared
YouTube video (10 usable LearningObjects) passed with the deterministic,
one-activity smoke guard. Two concurrent authenticated starts and a retry
resolved to one durable session. Before assessment there was no ReviewState.
The server delivered one DICTATION, the ordinary Attempt/Assessment path
recorded an incorrect result, and the first accepted evidence created one
ReviewState at version 1 and one ReviewEvent. Reassessing the same Attempt
did not advance the version or add an event. The server then reported the
session completed; one ConceptMastery row, six skill-state rows, and the
ReviewState were persisted. The learned Concept appeared in the normal
authenticated review queue. The disposable learner and Library association
were removed and cleanup was verified.

The unguarded three-activity path also proved natural-content session start,
MCQ materialization/assessment, and first-review idempotency in earlier
runs. Its CLOZE materialization repeatedly failed closed with the current
qualified development OpenRouter model; development Supabase connections
also intermittently reset during otherwise valid API requests. The bounded
deterministic smoke proves the 6A-7 content → evidence → review integration,
not that the default AI-generated CLOZE path is reliable. Before a general
learning-session UI depends on the default three-activity policy, CLOZE
generation reliability or an explicit server-side non-CLOZE policy needs a
separate production decision. No schema or grading validation was relaxed,
and the live smoke did not use a provider fallback.

Flutter is intentionally unchanged in 6A-7. 6A-8 can connect the existing
Video Detail readiness state to this practice entrypoint and share the
Review activity renderers for a general Learning Session UI. Android CTA and
activity playback remain a separate runtime gate. The production AI provider
and broker deployment configuration remain outside this backend round.

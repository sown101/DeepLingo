# Review Session Orchestration - 5H-1

Round 5H-1 introduces the learner-facing review session orchestration layer.

## Responsibility

The review session orchestrator turns the existing adaptive review pipeline into a mobile-safe session contract:

```text
CurrentUser.id
+ trusted language preference
+ server-selected review opportunities
-> one review LearningSession
-> many reserved SessionActivities
-> first/next activity delivery
```

The queue preview is ephemeral and read-only. Starting a session recomputes the queue from trusted server state, creates or resumes one active review session for the authenticated user and language, reserves the selected opportunities into that session, materializes the first activity, and leaves later activities for lazy materialization.

## API Boundary

New protected v3 learner endpoints:

- `GET /api/v1/v3/learner/me/review-queue`
- `POST /api/v1/v3/learner/me/review-sessions`
- `GET /api/v1/v3/learner/me/review-sessions/{session_id}`
- `GET /api/v1/v3/learner/me/review-sessions/{session_id}/next`

The client supplies only safe planning intent: `max_items` and, optionally, a target language that must match the authenticated user's language preferences. The client cannot submit candidates, concept ids, review state ids, modes, scores, source versions, activity ids, expected answers, mastery, skill state, or learner relevance.

## Persistence Boundary

The orchestration service may create or resume `LearningSession(type='review')` and reserve `SessionActivity` rows. It does not write attempts, assessments, evidence, mastery, skill state, review state transitions, generated payloads outside the existing materialization path, or session activities from client-provided candidates.

The database boundary is:

- `v3.start_or_resume_review_session(...)` creates or returns the active 5H review session for a user and language.
- `v3.reserve_review_materialization(p_payload jsonb)` can now reserve an opportunity into a trusted existing review session.

The reservation RPC validates that the session belongs to the user, language, and review type before inserting an activity. The older single-candidate materialization path remains compatible because the same RPC still creates its own one-activity review session when no trusted session id is supplied.

Round 5H-1B removes the obsolete `review_materializations_session_unique` constraint introduced when review materialization was one opportunity per session. The durable idempotency invariant remains the logical review opportunity: user, concept, review mode, review state, and source review-state version.

## Activity Provenance

Round 5H-1 adds activity-level review provenance to `v3.session_activities`:

- `review_origin`
- `review_mode`
- `review_state_id`
- `source_review_state_version`
- `review_provenance_version`

This is the source of truth for mixed-mode multi-activity review sessions. `LearningSession.goal` still carries a 5H session policy marker and planning intent, but it is not the review-mode authority for new activities.

`ReviewUpdatePolicy` now checks activity-level provenance first. Legacy single-activity review sessions can still fall back to session-goal provenance. Review-origin activities with missing or invalid provenance fail closed.

## Completion

Session completion is derived from committed assessment application, not from raw attempts. An activity counts as complete only when the authenticated learner has an attempt, an assessment for that attempt, and an assessment application record for that assessment.

Start/resume reconciles active 5H sessions before returning them. If an active session is already complete by authoritative assessment-application evidence, it is marked completed and start continues to either create a new session from current opportunities or return the clean nothing-due response.

## Non-Responsibilities

This round does not implement new review scoring, FSRS changes, new review modes, new activity generation strategies, audio, translation, production, speaking, shadowing, background jobs, Redis, outbox, Neo4j, mobile changes, or legacy public-schema changes.

## Known Debt

- Live Supabase migration execution must be verified in an environment with Supabase CLI or direct Postgres access.
- The one-active-session invariant is scoped to 5H review sessions through the new session policy marker to avoid disturbing historical rows.
- Activity reservation and lazy materialization can still leave retryable failed materializations; expiry and abandonment policy remains future work.
- The queue preview intentionally hides internal scores, so clients cannot assume it is an immutable start contract.
- Concurrent lazy `/next` calls can duplicate generation work before converging on one persisted activity payload.

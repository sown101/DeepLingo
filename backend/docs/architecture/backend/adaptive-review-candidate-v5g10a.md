# Adaptive Review Candidate v5G-10A

Round 5G-10A introduces read-only adaptive review candidate generation.

It answers one narrow question:

`Which existing ReviewStates are currently available as review opportunities?`

It does not rank, schedule, mutate, generate activities, choose LearningObjects, or update learner state.

## ReviewState vs ReviewCandidate

`ReviewState` is persistent scheduling state stored in `v3.review_states`. It remains the source of truth for FSRS-compatible scheduling fields such as `fsrs_state`, `due_at`, `reps`, `lapses`, `stability`, and `difficulty`.

`ReviewCandidate` is an ephemeral domain/API value derived from a trusted ReviewState. It is not persisted and has no database table.

The 10A candidate payload exposes only:

- deterministic candidate identity
- concept id
- review mode
- review state id
- trusted concept language
- candidate status
- due timestamp
- persisted FSRS state enum
- overdue duration when applicable

It does not expose raw FSRS card objects, prompt payloads, answers, mastery scores, learner relevance, or ranking scores.

## Status Semantics

`NEW` means a ReviewState is in `fsrs_state = new`, has `reps = 0`, and is available at or before the trusted clock. A NEW state is never labeled overdue in 10A, even if its `due_at` is in the past.

`DUE` means a non-new ReviewState is due exactly at the trusted clock.

`OVERDUE` means a non-new ReviewState has `due_at < now`. `overdue_by_seconds` is the positive UTC duration between the trusted clock and `due_at`.

Future states with `due_at > now` are not candidates.

## Time Semantics

The domain service uses timezone-aware UTC internally. Tests inject a fixed `now` value. Runtime calls use `datetime.now(UTC)` when no trusted clock is injected.

Naive datetimes are rejected. Non-UTC aware datetimes are converted to UTC before comparison and response serialization.

## Deterministic Identity

Candidate identity is deterministic:

`{user_id}:{concept_id}:{review_mode}`

The same ReviewState observed twice produces the same ReviewCandidate identity. No random UUID is generated for candidates.

## Read-Only Boundary

The repository loads ReviewState rows for the authenticated user. The domain service interprets those rows into ReviewCandidates.

10A does not write:

- ReviewState
- ReviewEvent
- Assessment
- ConceptMastery
- LearnerSkillState
- LearningSession
- SessionActivity

## FSRS Boundary

Candidate generation does not call `FSRSAdapter`, `fsrs.Scheduler.review_card`, or any transition method. It reads persisted ReviewState fields only.

FSRS transition execution remains owned by:

`ReviewScheduler -> FSRSAdapter -> fsrs==6.3.1`

## Mastery And Skill Boundary

ConceptMastery and LearnerSkillState are not queried for candidate availability. Mastery and skill state may later influence review priority, but they do not redefine FSRS due state in 10A.

## Planner Boundary

`ReviewCandidate` remains separate from `PlannerCandidate`.

`PlannerCandidate` is an opportunity to perform an activity on a LearningObject. `ReviewCandidate` is an opportunity to review a Concept/ReviewState. 10A does not modify planner context, candidate generation, eligibility, scoring, selection, sequencing, or session assembly.

## Language And Security

Language comes from the trusted server-side relationship:

`ReviewState -> Concept -> Concept.language_code`

Clients cannot override `user_id`, language, mastery, priority, rating, due date, stability, difficulty, reps, lapses, or FSRS state.

The protected endpoint is:

`GET /api/v1/v3/learner/me/review-candidates`

It uses `CurrentUser.id` as the only user identity and supports only a structural `limit` query parameter.

RLS exists for `v3.review_states` and `v3.review_events`. The backend also uses service-role Supabase access in trusted paths, so RLS existence must not be confused with request-scoped database authorization. Application ownership checks remain required.

## Known Limitations

- 10A does not select a LearningObject for review content.
- 10A does not rank candidates by overdue duration, relevance, mastery gap, difficulty, or learning value.
- 10A does not implement adaptive review sessions.
- Supabase CLI and `psql` are not required for this no-migration round; RLS/schema checks are static in local validation when those tools are unavailable.

## Future Work

Later rounds may add structural review eligibility, review priority scoring, LearningObject selection for review content, review activity generation, review session assembly, and calibrated HARD/EASY mappings. Those responsibilities should consume ReviewCandidate rather than changing ReviewState into a ranking object.

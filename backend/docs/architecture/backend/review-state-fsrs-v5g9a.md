# Review State And FSRS Foundation v5G-9A

Round 5G-9A introduces the v3 domain foundation for review scheduling.

It adds scheduling state and repository/service contracts only. It does not implement adaptive review selection, planner integration, mobile UI, speech review, assessment-to-review-grade mapping, or broad scheduling behavior.

## ConceptMastery vs ReviewState

`ConceptMastery` answers how well a learner currently knows or can use a concept.

`ReviewState` answers when and in what scheduling context that concept should be reviewed.

These are independent:

- high mastery can still be due for review
- low mastery can be not due yet
- mastery dimensions are not stored in review state
- FSRS fields are not stored in concept mastery
- ReviewState creation does not mutate ConceptMastery

`MasteryUpdater` remains the only concept mastery mutation authority.

## ReviewState vs ReviewEvent

`ReviewState` is the current scheduling row for a user, concept, and review mode.

`ReviewEvent` is append-only scheduling history. It records a future transition's before/after scheduling snapshots, rating, timestamp, and optional attempt link. It is not the current state and is not updated after creation.

ReviewEvent does not duplicate attempts, assessments, learner responses, prompts, hidden answers, model metadata, or mastery fields.

## ReviewState vs Attempt

`Attempt` stores raw learner behavior for a session activity.

ReviewState does not store response payloads, submitted answers, client metadata, attempt numbers, or attempt status. A future review policy may decide that an assessed attempt should produce an FSRS grade, but 5G-9A does not implement that mapping.

## ReviewState vs Assessment

`Assessment` stores evaluation output for an attempt.

ReviewState does not store assessment scores, assessor type, feedback, raw AI diagnostics, or semantic evidence. A future policy round may map assessment/evidence outcomes to FSRS ratings.

## Review Mode

Review mode is scheduling context and direction. It is not a mastery dimension, skill, language, learner score, or activity type.

The current v3 enum supports:

- `concept_to_meaning`
- `meaning_to_concept`
- `audio_to_text`
- `text_to_meaning`
- `production_prompt`
- `shadowing_prompt`

The domain default is `concept_to_meaning`, the smallest current review context that fits vocabulary/concept recall. The table key is `(user_id, concept_id, review_mode)` so the same concept can later have independent schedules for audio, production, or other modalities.

## FSRS Dependency

The selected library is `fsrs==6.3.1`, also known as py-fsrs.

Observed local API:

- package: `fsrs`
- version from package metadata: `6.3.1`
- scheduler: `fsrs.Scheduler`
- card: `fsrs.Card`
- state enum: `Learning`, `Review`, `Relearning`
- rating enum values: `Again = 1`, `Hard = 2`, `Good = 3`, `Easy = 4`

5G-9A does not execute FSRS scheduling transitions. The library/version is pinned and documented so future rounds can use the genuine implementation instead of invented formulas or SM-2-like approximations.

## State Representation

Current scheduling state lives in `v3.review_states` with relational columns:

- `id`
- `user_id`
- `concept_id`
- `review_mode`
- `stability`
- `difficulty`
- `elapsed_days`
- `scheduled_days`
- `reps`
- `lapses`
- `fsrs_state`
- `due_at`
- `last_reviewed_at`
- `created_at`
- `updated_at`

`stability` and `difficulty` are relational numeric columns, not JSONB. Because py-fsrs 6.x allows a new card to have no mature stability/difficulty yet, DeepLingo represents an immature card as:

- `fsrs_state = 'new'`
- `stability = 0`
- `difficulty = 0`
- `elapsed_days = 0`
- `scheduled_days = 0`
- `reps = 0`
- `lapses = 0`
- `last_reviewed_at = null`

Once a future FSRS transition is implemented, mature card state must come from py-fsrs, not custom formulas.

## Initialization Semantics

Initial review state is conservative:

- user comes from `CurrentUser.id`
- concept comes from a trusted server lookup
- review mode defaults to `concept_to_meaning`
- state is `new`
- reps and lapses are zero
- no fake mature stability or difficulty is created
- `due_at` is set to the server initialization time unless an internal server caller supplies a trusted timestamp
- `last_reviewed_at` is null

ReviewState is not automatically created merely because a LearningObject exists, a Concept exists, WATCH occurred, NOTICE occurred, or an activity payload was generated.

## Due Semantics

`due_at` is the next scheduling timestamp used by future due-review queries.

The schema includes an index for efficient due lookup:

```sql
review_states_due_idx on v3.review_states (user_id, due_at, fsrs_state)
```

5G-9A adds repository support for listing due states by authenticated user and timestamp, but it does not implement adaptive selection, ranking, or planner integration.

## Review Events

`v3.review_events` is reused as the append-only history table.

It stores:

- `review_state_id`
- optional `attempt_id`
- `review_mode`
- FSRS rating integer `1..4`
- `previous_scheduling_state`
- `resulting_scheduling_state`
- `reviewed_at`
- `created_at`

The JSONB snapshots are scheduling snapshots only. They are not core current-state fields and must not contain answers, prompts, raw AI diagnostics, or model metadata.

There are no update or delete repository methods for review events in 5G-9A.

## Ownership And Security

Review state is scoped by `CurrentUser.id`.

Clients cannot control:

- `user_id`
- concept ownership
- stability
- difficulty
- due date
- reps
- lapses
- FSRS state
- scheduling timestamps
- review event snapshots

The proof endpoint is read-only:

```text
GET /api/v1/v3/learner/me/review-states/{concept_id}
```

It accepts only a path concept id and optional `review_mode`. It returns the current user's review state when present, or an explicit absent status.

There is no endpoint for arbitrary FSRS mutation in 5G-9A.

## RLS

`v3.review_states` and `v3.review_events` have RLS enabled.

Authenticated users have read policies limited to their own rows:

- review state rows where `auth.uid() = user_id`
- review events whose parent review state belongs to `auth.uid()`

There are intentionally no authenticated insert, update, or delete policies for ReviewState or ReviewEvent in 5G-9A. Server/service-role code owns scheduling writes.

## Legacy Flashcard Separation

Legacy tables and feature code remain separate:

- `flashcards`
- `flashcard_reviews`
- `user_vocabulary_progress`

The new v3 review foundation does not read from or write to those tables. It does not couple FSRS to flashcards.

## Future Review-Grade Mapping

5G-9A defines `ReviewRating` values that correspond to FSRS ratings:

- `again`
- `hard`
- `good`
- `easy`

It does not map assessment correctness, semantic evidence, mastery score, or activity outcome to these grades. That mapping belongs to a future policy round.

## Future Planner Integration

Future planner rounds may read ReviewState to identify due opportunities.

5G-9A does not change candidate generation, eligibility, scoring, diversity, sequencing, or session assembly.

## Known Limitations

- `TD-5G9A-01`: FSRS transitions are not executed yet.
- `TD-5G9A-02`: assessment/evidence-to-review-rating mapping is undefined.
- `TD-5G9A-03`: no atomic ReviewState plus ReviewEvent transition transaction exists yet.
- `TD-5G9A-04`: review event JSONB leak checks are shallow in SQL; the Python domain model rejects nested forbidden keys.
- `TD-5G9A-05`: existing v3 migration files were already present in the workspace before this round; 5G-9A tightens the review-specific constraints/docs and adds backend domain contracts.

## Explicitly Not Implemented

5G-9A does not implement adaptive review selection, review scheduling execution, FSRS state transitions, mastery-to-FSRS calibration, planner ranking, planner selection, mobile UI, speech review, Neo4j changes, legacy flashcard integration, arbitrary review-state mutation endpoints, or broad scheduling behavior.

# Activity Attempt Foundation v5G-7

Round 5G-7 records raw learner execution only.

## Boundary

Attempt, Assessment, and Mastery remain separate concepts:

- Attempt: what the learner submitted or did during an executable activity.
- Assessment: whether and how well that submission satisfies the activity.
- Mastery: what assessed evidence means for the learner model.

5G-7 implements only Attempt. It does not assess correctness, calculate scores, create evidence, update `ConceptMastery`, update `LearnerSkillState`, schedule FSRS, or invoke `MasteryUpdater`.

## Endpoint

`POST /api/v1/v3/learner/me/session-activities/{session_activity_id}/attempts`

The path identifies the planned and materialized `SessionActivity`. The request body supplies only raw learner response data and optional execution telemetry.

## Trusted Ownership Chain

The server resolves and verifies the complete chain:

`CurrentUser.id -> LearningSession.user_id -> SessionActivity.session_id -> SessionActivity -> LearningObject -> Concept -> TranscriptSegment`

`CurrentUser.id` is the only authoritative user identity. The client cannot supply `user_id`, session ownership, concept, learning object, language, activity type, score, relevance, mastery, skill state, evidence, or assessment values.

The endpoint reuses the existing 5G-6 execution delivery boundary. An attempt can only be submitted when the target `SessionActivity` is materialized, executable, supported, and owned by the authenticated user.

## Request Contract

`AttemptSubmission` accepts:

- `raw_response`: object containing the learner's submitted response or interaction telemetry.
- `started_at`: optional client-observed start time.
- `submitted_at`: optional client-observed submit time.
- `duration_ms`: optional non-negative client-observed duration.
- `client_metadata`: optional object for non-authoritative telemetry.

The model forbids extra fields. Timing is shape-validated only; `submitted_at` cannot be earlier than `started_at`.

## Raw Response Semantics

5G-7 validates structure only:

- `MCQ`: requires integer `selected_option` within the delivered option range.
- `CLOZE`: requires non-empty learner-entered `text`.
- `DICTATION`: requires non-empty learner-entered `text`.
- `WATCH`: may include object-shaped `exposure` and list-shaped `playback_events`.
- `NOTICE`: may include boolean `noticed` and string `note`.

The service rejects response fields that attempt to smuggle assessment or answer authority, such as `score`, `correctness`, `assessment`, `evidence`, `mastery`, `expected_answer`, `expected_response`, or `correct_option`.

## Response Contract

The response returns:

- `attempt_id`
- `session_activity_id`
- `attempt_number`
- `activity_type`
- `status`
- `submitted_at`
- minimal round metadata

It does not return expected answers, correct answers, raw activity payloads, `expected_response_payload`, validation diagnostics, materialization provenance, model metadata, assessment results, evidence, scores, mastery, or skill state.

## Persistence

The write path is intentionally narrow:

`POST attempt -> ActivityAttemptService -> AttemptRepository.insert_for_user -> v3.attempts`

Attempts are append-only. The service uses a plain insert, not the older assessment route's upsert behavior. A repeated learner submission creates another attempt when the schema has no explicit idempotency key.

The persisted row uses existing `v3.attempts` fields:

- `activity_id`
- `user_id`
- `attempt_number`
- `status`
- `response_payload`
- `started_at`
- `submitted_at`
- `duration_ms`
- `client_metadata`

No database migration is required.

## Duplicate And Retry Semantics

The current schema has `unique(activity_id, user_id, attempt_number)` but no explicit client submission id or idempotency key. Identical raw responses are valid repeated learner attempts and are not deduplicated.

Because next attempt number is computed before insert, concurrent duplicate submission races may hit the unique constraint. 5G-7 does not fake race-safe idempotency with timestamps or response hashes.

## Security Guarantees

- JWT identity is authoritative.
- Cross-user activity access is rejected through the trusted execution boundary.
- The endpoint is not an answer side channel.
- No legacy public-schema access is introduced.
- No LLM, generator, validator, assessment, mastery, skill, FSRS, review, Neo4j, or mobile path is invoked.

## Technical Debt

- `TD-5G7-01`: race-safe attempt numbering needs a database-side operation or explicit idempotency key.
- `TD-5G7-02`: the older `/learner/me/attempts` mastery route still uses upsert semantics for its legacy assessment flow.
- `TD-5G7-03`: WATCH and NOTICE telemetry contracts may need stricter shape definitions once product analytics are formalized.

## Explicitly Not Implemented

5G-7 does not implement assessment, scoring, evidence creation, mastery updates, skill aggregation, FSRS scheduling, review-state mutation, generation, validation, answer checking, prompt generation, expected-answer generation, mobile integration, Neo4j integration, or legacy public-schema changes.

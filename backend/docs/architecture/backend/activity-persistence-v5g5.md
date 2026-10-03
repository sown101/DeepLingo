# DeepLingo Backend Architecture - Round 5G-5

## Responsibility

Round 5G-5 introduces the first generated activity persistence boundary.

```text
ValidatedActivity
-> ActivityPersistenceService
-> SessionActivityRepository
-> v3.session_activities
```

The persistence layer stores a validated activity payload on the existing `v3.session_activities` row. It does not create a separate generated activity table.

## Trusted Input

`ValidatedActivity` is the only accepted domain input. Raw `GeneratedActivity`, raw LLM output, and client-provided trusted fields are not persistence inputs.

The protected HTTP endpoint accepts an untrusted generated activity candidate only because there is no persisted server-side handoff object yet. The router validates that candidate first and passes only the server-created `ValidatedActivity` into `ActivityPersistenceService`.

## Persistence Boundary

The only generated activity payload write path is:

```text
ActivityPersistenceService
-> SessionActivityRepository.update_materialized_payload
-> v3.session_activities.prompt_payload
-> v3.session_activities.expected_response_payload
-> v3.session_activities.status
```

The router does not call Supabase update directly. The generator and validator do not write generated payloads.

## Ownership Chain

The authenticated user is always `CurrentUser.id`.

Ownership is resolved through:

```text
CurrentUser.id
-> LearningSession.user_id
-> SessionActivity.session_id
```

Client-provided `user_id`, `session_id`, `learning_object_id`, `concept_id`, language, source text, expected answer, and evidence policy are ignored or rejected.

## Source Chain

Before writing, the service rebuilds trusted server context through:

```text
SessionActivity
-> LearningSession
-> LearningObject
-> Concept
-> TranscriptSegment
```

The validated activity must match the trusted session activity, activity type, learning object, concept, transcript segment, and language. The application owns authoritative source references.

## Activity Lifecycle

The existing `v3.activity_status` enum contains:

- `planned`
- `active`
- `completed`
- `skipped`

There is no `generated`, `validated`, or `materialized` enum value. 5G-5 therefore stores materialized planned activities as `active` after payload persistence. This avoids a migration and keeps the lifecycle inside the current schema.

## Idempotency Model

For 5G-5, the invariant is:

```text
one SessionActivity = one materialized activity payload
```

Behavior:

- no existing payload -> persist payload, status `persisted`
- identical existing payload -> no write, status `reused`
- different existing payload -> no write, status `conflict`, reason `activity_already_materialized`

The deterministic idempotency identity is derived from:

- authoritative `session_activity_id`
- generation version
- validation version
- persistence version

No random request IDs or timestamps are used.

## Atomicity And Concurrency

The current implementation uses Supabase/PostgREST table reads and a single-row update. It does not claim that the read/compare/update sequence is transactionally race-free.

The current schema has no payload fingerprint column, idempotency key, generated payload version, or compare-and-set RPC. Therefore concurrent requests that race between read and update are not fully protected at the database level.

Technical debt:

- `TD-5G5-01`: Add a v3 PostgreSQL RPC or schema-level compare-and-set mechanism that atomically materializes a validated activity only when the existing payload is empty or identical.

## Expected Responses

Expected responses remain trusted and policy-bound:

- WATCH -> `null`
- NOTICE -> `null`
- DICTATION -> trusted transcript text
- MCQ -> validated `correct_option`
- CLOZE -> validated source-grounded `answer`

Persistence does not regenerate, reinterpret, or repair expected responses.

## Evidence Policy

The service consumes the existing Round 4E ActivityEvidencePolicy through the trusted generation context.

Generated payloads cannot redefine evidence dimensions. 5G-5 does not create evidence, attempts, assessments, mastery updates, or skill updates.

## API

```text
POST /api/v1/v3/learner/me/session-activities/{session_activity_id}/persist
```

Endpoint flow:

```text
CurrentUser
-> ActivityValidationService.validate(...)
-> ValidatedActivity
-> ActivityPersistenceService.persist(...)
-> SessionActivityRepository.update_materialized_payload(...)
```

Persistence never calls the generator and never repairs invalid generated content.

## Failure Behavior

The service fails closed for:

- missing session activity
- wrong owner
- unsupported validation version
- activity type mismatch
- source chain mismatch
- language mismatch
- missing trusted LearningObject, Concept, or TranscriptSegment
- expected response tampering
- persistence repository failure
- conflicting existing payload

No partial-success response is returned for failed repository writes.

## Security Model

RLS policies on `v3.learning_sessions` and `v3.session_activities` already scope rows by authenticated ownership. The backend also verifies ownership before persistence. The service does not access legacy public-schema tables and does not write outside `v3.session_activities`.

## Known Technical Debt

- `TD-5G5-01`: No DB-level race-free idempotency/compare-and-set boundary exists yet.
- `TD-5G5-02`: No explicit `materialized` activity status exists; 5G-5 uses `active`.
- `TD-5G5-03`: No dedicated provenance column exists, so minimal materialization provenance is stored inside `prompt_payload._materialization`.

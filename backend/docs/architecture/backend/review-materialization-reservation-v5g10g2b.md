# Review Materialization Reservation - 5G-10G-2B

Round 5G-10G-2B makes review activity materialization idempotent at the learning-domain boundary.

## Responsibility

The review materialization endpoint still accepts only route intent:

```text
CurrentUser.id
+ concept_id
+ review_mode
```

The server resolves the trusted review candidate, context, activity plan, LearningObject, activity type, and current ReviewState snapshot.

One materializable review opportunity is identified by:

```text
user_id
+ concept_id
+ review_mode
+ review_state_id
+ source_review_state_version
```

This lets retries and concurrent delivery for the same ReviewState version converge to one executable activity, while a later ReviewState version creates a new legitimate review opportunity.

## Persistence Model

`v3.review_materializations` is the durable reservation table. It stores:

- authenticated user
- concept
- review mode
- source ReviewState id
- source ReviewState version
- reserved LearningSession
- reserved SessionActivity
- materialization status

The unique constraint on the opportunity identity is the database concurrency guard. `LearningSession.goal` still carries review provenance for the current one-review-activity-per-review-session model, but it is not the idempotency authority.

## Reservation RPC

`v3.reserve_review_materialization(p_payload jsonb)` is the short atomic boundary.

It:

- verifies the ReviewState belongs to the user and still matches the source version
- verifies concept/language and LearningObject/source identity
- returns an existing reservation when one exists
- otherwise creates the review LearningSession, one planned SessionActivity, and the review_materializations row atomically

Generation, validation, payload persistence, and execution delivery happen after the reservation transaction commits. No LLM call or external work occurs inside the RPC.

## Lifecycle

Statuses:

- `reserved`: session/activity exist, payload may not yet be materialized
- `failed`: a retryable generation/validation/persistence failure happened after reservation
- `active`: the SessionActivity has a persisted executable payload

Retries for `reserved` or `failed` reuse the same SessionActivity. Retries for `active` skip generation and return the existing execution DTO.

## Failure Semantics

Generation, validation, or persistence failure no longer deletes the reserved LearningSession or SessionActivity. The reservation remains retryable and is marked `failed`.

Execution delivery failure after successful activation does not invalidate the active materialization. The activity remains active and a later retry can return the same execution DTO.

## Stale Source Version

`source_review_state_version` is provenance and an idempotency token. It is not an attempt-time stale rejection rule.

If a review activity was materialized from ReviewState version 5, then another valid learner observation advances ReviewState to version 6 before the learner answers the old activity, the old activity remains valid learner evidence under v1 policy. The 5G-10G-1 assessment application layer reloads current learner state and applies effects through CAS retry.

## Security

The client cannot provide:

- review_state_id
- source_review_state_version
- review_materialization_id
- learning_session_id
- session_activity_id
- learning_object_id
- activity type
- payload
- expected answer
- materialization status

The RPC is `SECURITY INVOKER`, has a constrained search path, and grants execution only to `service_role`. The new table has RLS enabled and authenticated users receive read access only for their own rows.

## Non-Goals

This round does not implement attempt HTTP idempotency, materialized activity expiry, stale activity rejection, mixed-mode review sessions, activity-level review-mode columns, new review modes, audio infrastructure, translation/production/shadowing review, FSRS changes, assessment transaction redesign, Redis, outbox, Celery redesign, Neo4j, mobile changes, or legacy cleanup.

## Remaining Debt

- Activity-level review provenance is needed if future review sessions can contain multiple modes.
- Materialization expiry/abandonment policy remains undefined.
- Client HTTP idempotency keys may still be useful for request delivery, but they are not domain authority.
- Live Supabase migration execution must be verified outside this local environment.

# DeepLingo Backend Round 5F: Session Assembly

Round 5F is the adaptive planner materialization boundary.

The pipeline is:

```text
5A PlannerContext
  -> 5B Candidate Generation
  -> 5C Eligibility
  -> 5D Scoring
  -> 5E Diversity + Sequencing
  -> 5F Session Assembly
  -> LearningSession + SessionActivities
```

5F may persist `LearningSession` and `SessionActivity` rows. It does not make new pedagogical decisions.

## Responsibility

`SessionAssembler` receives trusted `CandidateSequencingEvaluation` from 5E and creates:

- one `v3.learning_sessions` row
- one `v3.session_activities` row per ordered candidate

It preserves the exact 5E membership and order. `OrderedCandidate.sequence_position` becomes `SessionActivity.position`.

## Non-Responsibilities

5F does not:

- generate candidates
- evaluate eligibility
- recalculate scores
- recalculate relevance
- recalculate mastery or skills
- call an LLM
- generate exercises
- generate prompts
- generate expected answers
- create attempts
- create assessments
- mutate `ConceptMastery`
- mutate `LearnerSkillState`
- mutate `ReviewState` or FSRS state
- create Neo4j or mobile changes

## Persistence Boundary

Domain assembly lives in `app.domain.services.session_assembly.SessionAssembler`.

Repository writes live in:

- `LearningSessionRepository.create_for_user`
- `SessionActivityRepository.create_many`
- `LearningSessionRepository.delete_for_user` for best-effort cleanup after activity persistence failure

The persisted session stores planning intent:

- authenticated `user_id`
- target language
- session type
- planning goal
- time budget
- max activities
- small planner metadata

It does not store the full `PlannerContext`, dynamic mastery, relevance, or candidate score values as source-of-truth session state.

The persisted activities store:

- `session_id`
- `position`
- `activity_type`
- `learning_object_id`
- `concept_id`
- empty `prompt_payload`
- null `expected_response_payload`
- `planned` status

## Transaction Investigation

The current repository infrastructure uses Supabase Python/PostgREST table calls. Official docs expose table inserts and RPC calls, but this codebase has no existing planner/session RPC that wraps `learning_sessions` plus `session_activities` in a single PostgreSQL transaction.

Sequential Supabase API calls are not claimed to be atomic.

Current behavior:

1. Insert `learning_sessions`.
2. Insert all `session_activities`.
3. If activity insertion fails, attempt to delete the session. The FK cascade removes activities if any were inserted.

This is compensating cleanup, not a strict transaction.

Smallest correct follow-up architecture: add a v3 RPC, for example `v3.create_planned_learning_session(...)`, implemented as a PostgreSQL function that validates ownership and inserts the session plus all activities inside one database transaction.

## Idempotency Investigation

The current schema has no planner request idempotency key, client operation id, or unique planner materialization constraint. `session_activities` has a unique `(session_id, position)` constraint, but that only protects positions inside one session.

5F therefore does not claim retry-safe idempotency. Adding idempotency correctly requires a migration with a stable operation key or request fingerprint scoped to `user_id`.

## Security

`CurrentUser.id` is the only authoritative user identity.

The API does not accept client-submitted candidate ids, concept ids, learning-object ids, scores, relevance, mastery, skill state, selected candidates, or ordered candidates. The server runs the trusted pipeline and materializes only its own output.

Supabase RLS already scopes `learning_sessions` by `user_id` and `session_activities` through the owning session.

## API

```text
POST /api/v1/v3/learner/me/planner/sessions/{learning_object_id}
```

The endpoint accepts only planning intent and existing planner constraints. It returns `SessionAssemblyResult` with the persisted session, activities, and assembly metadata.

## Future Work

Round 5G or a production-hardening round should add the transactional RPC and idempotency key support before exposing retries at scale.

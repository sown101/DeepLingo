# Atomic Assessment Application & ReviewState Serialization v5G-10G-1

Round 5G-10G-1 introduces a database-backed application boundary for learner-state effects derived from one authoritative `Assessment`.

## Fixed Correctness Issues

Before this round, `Assessment` existence was treated as equivalent to learner-state effects being complete. That was unsafe:

```text
Assessment persisted
-> crash
-> retry sees existing Assessment
-> mastery / skill / review effects skipped forever
```

The review state transition also used an unconditional update, so two legitimate assessments for the same review state could compute from the same old FSRS card and overwrite each other.

## Final Flow

`Attempt` remains the durable raw learner-input boundary.

```text
Attempt
-> authoritative Assessment
-> Python computes Evidence
-> Python computes ConceptMastery target
-> Python computes LearnerSkillState target(s)
-> Python computes ReviewUpdateDecision
-> Python FSRSAdapter computes ReviewState target
-> v3.apply_assessment_application commits all effects atomically
-> assessment_applications marks completion
```

The SQL function is an atomic persistence boundary only. It does not evaluate answers, infer evidence, map skills, choose review mode, grade reviews, or compute FSRS.

## Durable Application Identity

New table:

```text
v3.assessment_applications
```

Key invariant:

```text
UNIQUE (assessment_id)
```

This distinguishes:

```text
assessment exists
```

from:

```text
assessment effects are fully applied
```

Retries can safely process an existing assessment whose application marker is absent.

## Optimistic Concurrency

The migration adds server-side `version` columns to:

```text
v3.concept_mastery
v3.learner_skill_states
v3.review_states
```

Python reads current snapshots, computes target values, and sends both target values and expected versions to the RPC. The RPC updates rows only when expected versions still match. Conflicts abort the transaction, the service reloads current state, recomputes in Python, and retries with a bounded limit.

## FSRS Boundary

FSRS remains exclusively in Python:

```text
FSRSAdapter -> fsrs==6.3.1
```

PostgreSQL persists the resulting `ReviewState` target only after checking the expected review-state version.

## Atomic Effects

The RPC commits these together:

```text
ConceptMastery target
LearnerSkillState target(s)
ReviewState target
ReviewEvent
assessment_applications row
```

For no-review-update assessments, no fake `ReviewEvent` is created. For no-evidence assessments, application completion can be marked with no learner-state effects.

## HTTP Wiring

`app/api/routers/v3_mastery.py` now wires:

```text
ReviewScheduler
AssessmentApplicationRepository
```

so the production assessment route follows the same closed-loop architecture proven by service tests.

## Security

The RPC uses `SECURITY INVOKER`, and execution is granted to `service_role`. Authenticated users receive read access to their own application rows only. Backend `CurrentUser.id` remains the authority used to construct the RPC payload; clients do not submit mastery, skill, review state, FSRS, score, or review-mode targets.

Live RLS/RPC verification was not performed locally because Supabase CLI and `psql` are not installed in this environment.

## Non-Goals

This round does not implement:

```text
review materialization idempotency
attempt HTTP idempotency
new ReviewModes
new ActivityTypes
audio infrastructure
semantic/production review enablement
FSRS formula changes
event sourcing
outbox/queues
Redis
Neo4j
mobile changes
legacy public-schema redesign
```

## Remaining Debt

Remaining debt:

```text
review materialization idempotency
activity-level review provenance for future mixed-mode review sessions
trusted audio infrastructure
unsupported semantic/production review modes
polysemous MCQ grounding hardening
live Supabase migration/RPC verification
```

# DeepLingo Backend Round 4D-2: Mastery Update Foundation

## Purpose

Round 4D-2 establishes the deterministic learner evidence pipeline:

```text
Activity
   ↓
Attempt
   ↓
Assessment
   ↓
Evidence
   ↓
MasteryUpdater
   ↓
ConceptMastery
```

These objects stay separate. Attempt is raw user behavior. Assessment is an evaluation of an Attempt. Evidence is the normalized signal extracted from the Assessment. ConceptMastery is the persistent per-user estimate.

Separately, future work may add:

```text
Evidence
   ↓
future SkillAggregator
   ↓
LearnerSkillState
```

And review scheduling remains separate:

```text
ConceptMastery
   ↕
ReviewState / FSRS
[separate system]
```

## Schema Audit

Existing v3 schema supports this round without migrations:

- `v3.learning_sessions`: owns learner sessions by `user_id`.
- `v3.session_activities`: grounds activities to `concept_id` and/or `learning_object_id`.
- `v3.attempts`: stores raw user interaction, keyed uniquely by `(activity_id, user_id, attempt_number)`.
- `v3.assessments`: stores deterministic assessment rows for attempts.
- `v3.concept_mastery`: stores per-user concept mastery dimensions and `overall`, `confidence`, `state`, `sample_count`.
- `v3.learning_objects`: links contextual evidence to Concepts.

No table exists for separately persisted Evidence. Evidence is therefore an internal domain value object and is also copied into `assessments.feedback` for auditability.

## RLS

RLS was inspected and left unchanged. Existing policies isolate:

- attempts by `user_id = auth.uid()`
- learning sessions by `user_id = auth.uid()`
- session activities through the owning learning session
- assessments through the owning attempt
- concept mastery by `user_id = auth.uid()`

The service also enforces `CurrentUser.id` before every user-owned operation.

## Attempt

Attempt represents raw interaction with an existing activity. The API creates Attempts through:

`POST /api/v1/v3/learner/me/attempts`

The request accepts `activity_id`, response payload, timing, attempt number, and client metadata. It does not accept `user_id`; ownership always comes from the verified JWT.

Attempt creation validates that the activity belongs to the current user's learning session.

## Assessment

Assessment answers what the Attempt demonstrated. Round 4D-2 supports only deterministic assessment:

- `mcq`: `selected_option == correct_option` gives `1.0`, otherwise `0.0`.
- `cloze`: normalized exact `answer` match gives `1.0`, otherwise `0.0`.
- `dictation`: normalized exact `text` match gives `1.0`, otherwise `0.0`.

Unsupported activity types produce `no_evidence`. WATCH is exposure and does not substantially update mastery.

The proof endpoint is:

`POST /api/v1/v3/learner/me/attempts/{attempt_id}/assess`

## Evidence

Evidence is an internal value object with:

- `user_id`
- `concept_id`
- `attempt_id`
- `assessment_id`
- `activity_id`
- `learning_object_id`
- mastery dimension
- evidence score
- weight
- confidence
- provenance

Evidence is grounded server-side:

`Attempt -> SessionActivity -> LearningObject? -> Concept`

The client cannot submit an arbitrary `concept_id` for mastery updates.

## MasteryUpdater

Each evidence item updates only its own mastery dimension:

- recognition updates recognition
- comprehension updates comprehension
- listening updates listening
- recall updates recall
- production updates production
- speaking updates speaking

No dimension is copied into another dimension.

## Update Formula

For the evidence dimension:

```text
old_weight = max(sample_count, 1)
evidence_weight = 1

new_dimension_score =
  (old_dimension_score * old_weight + evidence_score * evidence_weight)
  /
  (old_weight + evidence_weight)
```

Scores are clamped to `0..1` and rounded to three decimals.

Overall is a simple average of the six mastery dimensions because `v3.concept_mastery.overall` exists. Richer overall semantics are deferred.

## Confidence

Confidence is not correctness and not mastery score. It increases conservatively with meaningful observations:

```text
new_confidence =
  old_confidence + (1 - old_confidence) * 0.15 * evidence_confidence
```

Round 4D-2 deterministic evidence uses `evidence_confidence = 0.6`.

## Sample Count

`sample_count` increments once per validated evidence item applied to a concept. It does not increment for GET requests, profile reads, preference reads, session opens, WATCH activities, or unsupported assessments.

## State

State transitions are conservative:

- no evidence: `unknown`
- first evidence: `introduced`
- limited repeated evidence: `familiar`
- repeated stronger evidence: `understood`
- `mastered` requires high overall, high confidence, and at least five samples

A single WATCH or a single correct answer cannot mark a concept mastered.

## Idempotency

Attempts use the existing unique key `(activity_id, user_id, attempt_number)`.

Assessments do not have a unique constraint on `attempt_id`. The service checks for an existing assessment for the Attempt and reuses it without reapplying mastery. This prevents ordinary retry double-counting at the application boundary.

Residual limitation: concurrent duplicate assessment creation is not fully protected by a database constraint. A future migration should add a uniqueness model if concurrent assessment processing becomes necessary.

## Transaction Boundary

The current repository infrastructure does not provide a multi-table transaction/RPC. Round 4D-2 validates and computes before writing mastery, and tests verify a failed mastery write does not leave a partial mastery row. However, assessment insertion and mastery update are not one database transaction. A future RPC should wrap deterministic assessment insertion plus mastery upsert if strict all-or-nothing semantics are required.

## Authorization

All APIs derive user identity from `CurrentUser.id`. The client cannot select another learner with query, path, or body `user_id`.

User A cannot:

- create attempts for User B's activity
- read or assess User B's attempt
- update User B's mastery
- create evidence for User B

## API

Added:

- `POST /api/v1/v3/learner/me/attempts`
- `POST /api/v1/v3/learner/me/attempts/{attempt_id}/assess`

Existing read API remains:

- `GET /api/v1/v3/learner/me/concepts/{concept_id}/mastery`

## Deferred To Round 4D-3

Round 4D-2 does not implement:

- skill aggregation
- learner skill updates from evidence
- learner relevance
- adaptive ranking
- session planning
- exercise generation
- AI assessment
- speech scoring
- FSRS/review scheduling
- background jobs

## Current Limitations

- Evidence is not persisted in a dedicated table.
- `assessments.attempt_id` has no uniqueness constraint, so concurrent duplicate protection is application-level only.
- Assessment plus mastery update is not wrapped in a database transaction.
- Deterministic assessment is intentionally narrow and prefers no evidence over fabricated scores.

## Integrity and Known Production Limitations

Mastery write-path inventory:

- `app/domain/services/mastery_update.py`: `MasteryUpdater.apply()` is the only business-level path that calculates and applies ConceptMastery transitions.
- `app/repositories/v3/concept_mastery.py`: `ConceptMasteryRepository.upsert_for_user()` persists already-calculated mastery state. It contains no scoring, confidence, sample-count, or state-transition formula.
- `app/domain/services/learner_model.py`: reads ConceptMastery only.
- `app/api/routers/v3_learner.py`: exposes ConceptMastery reads only.
- `app/api/routers/v3_mastery.py`: delegates attempt creation and assessment to `MasteryEvidenceService`; it does not calculate or persist mastery directly.

The invariant is:

```text
Assessment
   ↓
Evidence
   ↓
MasteryUpdater
   ↓
ConceptMasteryRepository
   ↓
v3.concept_mastery
```

Duplicate assessment behavior:

- First supported assessment creates an Assessment, derives Evidence, and updates ConceptMastery.
- A repeated sequential request for the same Attempt reuses the existing Assessment and returns `status = "reused"`.
- Reused assessments do not call `MasteryUpdater` again and do not increase score, confidence, or `sample_count`.

Current idempotency is application-level. Because `v3.assessments` does not have a unique constraint on `attempt_id`, concurrent requests can still race between the read and insert. DB-level uniqueness is required for full race-safe idempotency.

Partial failure behavior:

- If Assessment persistence succeeds but ConceptMastery persistence fails, the service raises `MasteryPersistenceError`.
- The API returns an explicit error rather than a false successful assessment result.
- With the current repository infrastructure, the persisted Assessment cannot be rolled back automatically. This must become one transactional unit of work before production-scale mastery processing.

Evidence provenance:

- Evidence contains `attempt_id`, `assessment_id`, `concept_id`, `activity_id`, `learning_object_id` when available, dimension, score, confidence, weight, and provenance such as `deterministic_mcq`.
- Evidence copied into `assessments.feedback.evidence` includes the application-generated `assessment_id`, so the reason for a mastery change remains traceable without a new evidence table.

Concept grounding:

- The server grounds Evidence through `Attempt -> SessionActivity -> LearningObject? -> Concept`.
- If both `session_activities.concept_id` and `session_activities.learning_object_id` exist, they must agree.
- Arbitrary client-supplied Concept IDs are not accepted for mastery updates.

WATCH semantics:

- `watch` remains exposure, not strong mastery evidence.
- WATCH without a deterministic assessment returns `no_evidence`.
- WATCH does not create an Assessment, Evidence, or ConceptMastery update.

Future infrastructure requirement:

- Add a DB-level uniqueness rule for the intended assessment cardinality, likely one deterministic assessment per Attempt.
- Add a transaction/RPC that validates assessment idempotency, inserts Assessment, and upserts ConceptMastery atomically.
- Consider a dedicated Evidence table only after the evidence lifecycle is finalized.

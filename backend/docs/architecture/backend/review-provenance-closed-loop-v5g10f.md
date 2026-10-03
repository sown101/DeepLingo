# Review Provenance & Closed-Loop Hardening v5G-10F

Round 5G-10F hardens the adaptive review loop by carrying trusted review-mode provenance from review activity materialization into downstream review scheduling.

## Responsibility

Review-origin activities now follow this authority chain:

```text
ReviewActivityPlan.review_mode
-> LearningSession.goal.origin = review
-> LearningSession.goal.review_mode
-> ReviewUpdatePolicy
-> ReviewUpdateDecision.review_mode
-> ReviewScheduler
-> ReviewState(user_id, concept_id, review_mode)
```

`ReviewScheduler` continues to receive a typed `ReviewUpdateDecision`. It does not interpret `ActivityType` and it does not run FSRS math directly; FSRS remains behind `FSRSAdapter`.

## Provenance Storage

No database migration was introduced. The current `SessionActivity` schema has no safe activity-level metadata/provenance column, and storing review authority in `prompt_payload` or `expected_response_payload` would mix trusted scheduling identity with learner-facing/generated activity data.

The narrow 5G-10F design stores review provenance in existing server-owned `LearningSession.goal`:

```json
{
  "origin": "review",
  "review_mode": "concept_to_meaning",
  "review_provenance_version": "review-provenance-v1"
}
```

This is acceptable for the current materialization invariant: Round 5G-10E-3 creates one review `SessionActivity` per review `LearningSession`. If future review sessions can contain multiple review activities with different modes, the provenance must move to a typed activity-level persistence field.

## Policy Behavior

Review-origin behavior:

```text
LearningSession.type == review or goal.origin == review
-> require typed goal.review_mode
-> reject missing, malformed, or ActivityType-inconsistent review_mode
-> use explicit ReviewMode for ReviewUpdateDecision
```

Ordinary activity behavior is retained:

```text
non-review activity
-> ActivityType fallback policy
-> MCQ        -> concept_to_meaning
-> CLOZE      -> meaning_to_concept
-> DICTATION  -> audio_to_text
```

The ordinary fallback exists for non-review learning activities only. It is not authoritative provenance for review-origin activities.

## Fail-Closed Rule

If an explicitly review-origin activity has missing, malformed, unsupported, or inconsistent review provenance, `ReviewUpdatePolicy` returns `NO_UPDATE` with `invalid_review_mode`. It does not infer `ReviewMode` from `ActivityType`, and `ReviewScheduler` performs no FSRS transition or `ReviewEvent` append.

Existing multi-write behavior remains unchanged. If review scheduling is skipped because provenance is invalid, earlier assessment, mastery, and skill writes may already have occurred. This round does not add a transaction boundary.

## Supported Review Mappings

Materialization support remains unchanged:

```text
concept_to_meaning -> MCQ
meaning_to_concept -> CLOZE
```

Unsupported review modes remain fail-closed:

```text
audio_to_text
text_to_meaning
production_prompt
shadowing_prompt
```

Ordinary `DICTATION -> audio_to_text` review scheduling behavior is retained where the existing non-review policy and `ReviewState` support it. This round does not add audio review materialization.

## Closed Loop

The 5G-10F integration tests prove:

```text
review materialization
-> execution delivery
-> attempt submission
-> deterministic assessment
-> evidence
-> mastery update
-> skill aggregation
-> explicit ReviewMode decision
-> FSRS transition
-> ReviewState update
-> ReviewEvent append
```

Correct MCQ produces recognition evidence and updates `concept_to_meaning` with `GOOD`. Incorrect MCQ updates the same state with `AGAIN`.

Correct CLOZE produces recall evidence and updates `meaning_to_concept` with `GOOD`. Incorrect CLOZE updates the same state with `AGAIN`, and does not update `concept_to_meaning`.

## Security

`CurrentUser.id` remains the only user authority. Attempts, assessments, activity execution, and review scheduling all resolve ownership server-side through the session/activity relationship.

Client input cannot control:

```text
user_id
review_mode
review_state_id
review_rating
concept_id
activity_type
expected answer
score
FSRS rating
```

## Non-Responsibilities

Round 5G-10F does not implement:

```text
new ReviewModes
new ActivityTypes
audio infrastructure
review materialization idempotency
full PostgreSQL transaction RPC
FSRS formula changes
rating heuristics beyond GOOD/AGAIN
semantic/production review mode enablement
candidate scoring or selection changes
mobile changes
Neo4j
legacy public-schema cleanup
```

## Remaining Debt

Remaining known debt after 5G-10F:

```text
multi-write transactionality across Attempt/Assessment/Mastery/Skill/ReviewState/ReviewEvent
race-safe review materialization idempotency
activity-level review provenance if future sessions contain mixed review modes
polysemous MCQ sense hardening
trusted audio infrastructure
unsupported semantic/production review modes
live Supabase verification unavailable in this local environment
```

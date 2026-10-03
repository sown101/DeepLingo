# DeepLingo Backend Round 5D: Candidate Scoring

Round 5D adds deterministic scoring for already eligible `PlannerCandidate` values.

The pipeline boundary is:

```text
5B generated PlannerCandidates
  -> 5C EligibilityEvaluation
  -> 5D CandidateScorer
  -> ScoredCandidates
```

5D does not rank, sort, select, sequence, assemble sessions, generate exercises, call an LLM, persist scores, or mutate learner state.

## Domain Semantics

`CandidateScore` is an ephemeral planner computation. It contains a normalized `total_score`, inspectable factor breakdown, `scoring_version`, and diagnostics.

`ScoredCandidate` pairs the original eligible `PlannerCandidate` with its `CandidateScore`. It has no database identity and no position.

## Formula

Scoring version: `v1`.

Available factors are weighted and renormalized:

```text
total_score = sum(value * effective_weight for available factors)
```

Configured weights:

- `learner_relevance`: `0.85`
- `goal_activity_fit`: `0.15`

All scores are bounded by model validation to `0.0 <= score <= 1.0`.

## Factors

`learner_relevance`

- Source: trusted `LearnerRelevanceResult.priority_score` from Round 4D-4.
- Meaning: learner/content relevance signal.
- Range: `0.0..1.0`.
- Normalization: already normalized by 4D-4.
- Weight: `0.85`.
- Overlap with 4D-4: yes. This factor intentionally consumes 4D-4 instead of recomputing mastery gap, skill gap, learning value, or difficulty fit.

`goal_activity_fit`

- Source: explicit Round 5D goal/activity policy.
- Meaning: how well this activity type supports the requested `PlanningGoal`.
- Range: `0.0..1.0`.
- Normalization: static policy values.
- Weight: `0.15`.
- Overlap with 4D-4: no. This is activity-specific planner context, not content relevance.

## Missing Factors

Missing factors are marked `unavailable`, omitted from the weighted sum, and remaining available factor weights are renormalized.

Missing relevance is not treated as `0`, average, weak mastery, or high priority.

## Relationship To 4D-4

Round 4D-4 `LearnerRelevance` already includes:

- mastery gap
- skill gap
- learning value
- difficulty fit

Round 5D does not add separate score components for those same signals. It consumes the 4D-4 `priority_score` as the dominant planner signal.

## Double-Counting Analysis

Learning value and difficulty are content-level properties already folded into 4D-4 relevance. Concept mastery and learner skill state are also already represented by 4D-4 factor semantics. Adding them again in 5D would double-count learner/content relevance, so the 5D factor list keeps them inside `learner_relevance`.

## Goal-Aware Behavior

Goal/activity fit is explicit and narrow:

- `listening`: strongest for `dictation`, moderate for `watch`/`notice`.
- `vocabulary`: strongest for `mcq`/`cloze`, useful for `notice`.
- `review`: strongest for assessable generated activities.
- `discovery`: strongest for `watch`/`notice`.
- `balanced`: no extra goal-specific contribution.
- `production`: no current 5B-generated production activity has an explicit fit.

Unsupported or undefined goal/activity pairs are marked unavailable.

## Mastery And Difficulty Semantics

Unknown mastery is not interpreted by 5D as mastery `0`. If 4D-4 emits discovery relevance for unknown mastery, 5D consumes that relevance result without changing its meaning.

Difficulty is content difficulty, not learner ability. 5D does not define a separate difficulty formula; it relies on the existing 4D-4 difficulty-fit factor when relevance is available.

## Activity-Type Contribution

Activity type only affects `goal_activity_fit`. There is no intrinsic value table such as `dictation > mcq`. Activity evidence policy is kept distinct from candidate value.

## Determinism

Candidate scoring uses no current time, random numbers, hidden mutable state, LLMs, embeddings, or external services. Identical candidates, trusted context, and request goals produce identical scores.

## No Ranking

5D preserves the input order from eligibility evaluation. It does not sort by `total_score`, apply top-N selection, assign positions, or create session sequence numbers. Diversity, sequencing, and ordering belong to Round 5E.

## Read-Only Boundary

The scorer does not call repositories and does not write:

- `ConceptMastery`
- `LearnerSkillState`
- `ReviewState`
- `UserLanguagePreference`
- `LearningObject`
- `Concept`
- `Attempt`
- `Assessment`
- `LearningSession`
- `SessionActivity`

The proof endpoint is:

```text
GET /api/v1/v3/learner/me/planner/scoring/{learning_object_id}
```

It authenticates with `CurrentUser.id`, builds trusted server context, generates candidates through 5B, evaluates eligibility through 5C, attaches trusted 4D-4 relevance, and returns score breakdowns without persistence.

## Future 5E Boundary

Round 5E may use these scores as input to diversity and sequencing. It remains responsible for ordering decisions and must not reinterpret 5D output as an already-ranked list.

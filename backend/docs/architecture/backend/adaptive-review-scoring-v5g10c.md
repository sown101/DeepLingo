# DeepLingo Backend Round 5G-10C: Adaptive Review Candidate Scoring

Round 5G-10C scores already-eligible adaptive review candidates.

Pipeline:

```text
ReviewCandidate
-> ReviewEligibilityService
-> ReviewScoringService
-> ReviewCandidateScore
```

## Responsibility

`ReviewScoringService` assigns a deterministic, inspectable priority score to each eligible review candidate. It does not select candidates, order candidates, create sessions, generate activities, or update review scheduling state.

The scorer first asks Round 5G-10B eligibility whether the candidate is structurally eligible. Ineligible candidates are returned with `score = null`, `factors = null`, and `metadata.scoring = not_applied`; they are never represented as low-scored eligible work.

## Non-Responsibilities

This round does not perform:

- candidate selection
- session planning
- activity generation
- attempt or assessment creation
- ConceptMastery mutation
- LearnerSkillState mutation
- ReviewState mutation
- FSRS transitions
- LearnerRelevance recalculation
- LLM or AI calls
- database migrations
- mobile or Neo4j changes
- legacy public-schema access

## Inputs

Trusted inputs are loaded server-side:

- `CurrentUser.id`
- Round 5G-10A `ReviewCandidate`
- Round 5G-10B `ReviewCandidateEligibility`
- existing `ConceptMastery`
- existing `LearnerSkillState`
- existing `ReviewState.due_at` expressed through `ReviewCandidate.overdue_by_seconds`

Client-supplied user identity, score, mastery, skill state, relevance, language, due status, and candidate identity are not authoritative.

## Output

`ReviewCandidateScore` contains:

- candidate identity and review mode
- eligibility result
- `score` for eligible candidates only
- explicit factor objects
- `scoring_policy_version = review-scoring-v1`
- factor source and reason metadata

## Scoring Policy

Configured weights:

| Factor | Weight |
| --- | ---: |
| `mastery_gap` | 0.30 |
| `skill_gap` | 0.15 |
| `relevance` | 0.15 |
| `learning_value` | 0.15 |
| `difficulty_fit` | 0.10 |
| `overdue_signal` | 0.15 |

Missing factors are represented as unavailable with `value = null`. Available weights are renormalized across only the available factors; missing factors are not treated as zero.

`overdue_signal` uses:

```text
overdue_by_seconds / (overdue_by_seconds + 604800)
```

where `604800` seconds is the explicit v1 normalization constant, equal to seven days. New and due candidates receive an available overdue signal of `0`.

## Factor Sources

`mastery_gap` is `1 - ConceptMastery.<dimension>` using the review-mode dimension mapping.

`skill_gap` is `1 - LearnerSkillState.score` where a deterministic review-mode-to-skill mapping exists.

`relevance`, `learning_value`, and `difficulty_fit` remain owned by Round 4D-4 `LearnerRelevance`. Current review candidates do not identify a trusted `LearningObject`, so 5G-10C marks these factors unavailable rather than inventing a content association or recalculating relevance.

## Relationship To 4D-4 LearnerRelevance

4D-4 remains the authority for relevance, learning value, and difficulty fit. Round 5G-10C does not duplicate those calculations. A later round can make these factors available by adding a trusted review-candidate-to-learning-object association or a dedicated review relevance read model.

## Relationship To FSRS

FSRS produces and updates review state. Round 5G-10C only reads due/overdue information already exposed by the review candidate layer. It does not preview or apply FSRS transitions.

## API

Protected proof endpoints:

- `GET /api/v1/v3/learner/me/review-candidates/scoring`
- `GET /api/v1/v3/learner/me/review-candidates/{concept_id}/{review_mode}/scoring`

Both use `CurrentUser.id` as the sole authoritative user identity.

## Future Work

Future rounds may add:

- calibrated review-specific factor weights
- a trusted review/content relevance bridge
- selection and sequencing for adaptive review candidates
- review-session assembly
- idempotent review session materialization
- mobile delivery integration


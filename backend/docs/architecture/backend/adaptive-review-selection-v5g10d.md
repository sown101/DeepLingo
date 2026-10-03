# DeepLingo Backend Round 5G-10D: Adaptive Review Candidate Selection

Round 5G-10D selects a final bounded set of scored adaptive review candidates.

Pipeline:

```text
ReviewState
-> ReviewCandidate
-> ReviewCandidateEligibility
-> ReviewCandidateScore
-> SelectedReviewCandidate
```

10D selects `ReviewCandidates`.
10D does not select `LearningObjects`.

Selection is ephemeral. A selected candidate is not considered reviewed until the learner completes the corresponding activity and an accepted assessment produces a review transition.

## Responsibility

`ReviewSelectionService` consumes the trusted Round 5G-10C `ReviewCandidateScoreList`, excludes candidates that are not eligible or have no valid score, ranks eligible scored candidates, applies the v1 diversity policy, and returns `ReviewSelectionResult`.

This is the first adaptive review round that may rank candidates and choose a bounded selected set.

## Non-Responsibilities

10D does not:

- generate review candidates
- decide eligibility
- recalculate scores
- select `LearningObjects`
- create `LearningSession`
- create `SessionActivity`
- generate activities
- create attempts
- create assessments
- update `ReviewState`
- create `ReviewEvent`
- update `ConceptMastery`
- update `LearnerSkillState`
- run FSRS transitions
- call LLMs or ML rankers
- modify planner architecture
- modify mobile or Neo4j
- read legacy flashcard tables

## Selection Policy

Policy version: `review-selection-v1`.

The v1 policy is:

- rank by `ReviewCandidateScore.score DESC`
- tie-break deterministically by `concept_id ASC`, `review_mode ASC`, `candidate_id ASC`
- skip ineligible candidates
- skip eligible candidates with missing score
- select at most one candidate per concept
- stop at `max_candidates`
- preserve the original 10C score

There is no randomization, shuffle, epsilon-greedy exploration, ML ranker, or hidden priority score.

## Budget

`ReviewSelectionRequest` accepts only:

- `max_candidates`

`max_candidates` is bounded from `1` through `REVIEW_SELECTION_MAX_CANDIDATES`, currently `50`.

No time budget is implemented in 10D because the current review domain does not have a trusted duration model.

## Diversity

The v1 hard diversity rule is one selected candidate per concept. This favors concept coverage over repeated same-concept review in one batch.

A concept can legitimately have multiple review modes, but v1 chooses only the highest-ranked mode for that concept in a single selection result. This is a policy decision, not a database invariant.

Review mode diversity is not a hard limit in v1. Multiple selected candidates may share the same review mode when their 10C scores justify it.

## Security

`CurrentUser.id` is the only authoritative user identity. Clients may request a bounded `max_candidates`, but they cannot provide candidate IDs, concept IDs, scores, priority, mastery, skill gap, relevance, learning value, difficulty fit, overdue signal, user ID, or language.

The endpoint executes the trusted server pipeline:

```text
candidate generation
-> eligibility
-> scoring
-> selection
```

It does not accept a client-submitted candidate list.

## Multi-Language Semantics

10D follows the existing trusted candidate and scoring layers. It does not add new language-selection policy or accept client language overrides. Review candidates are generated and scored for the authenticated user through existing server-side repositories and services.

## Limitations

The v1 selector is intentionally simple and deterministic. It is not calibrated against outcome data and does not optimize session duration, review mode balance, exploration, fatigue, or production/listening mix.

Future rounds may add:

- trusted time-aware selection
- calibrated ranking weights
- review mode balancing as an explicit separate policy
- exploration experiments
- review-session materialization
- review-to-activity integration


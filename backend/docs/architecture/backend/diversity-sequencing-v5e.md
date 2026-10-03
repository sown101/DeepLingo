# DeepLingo Backend Round 5E: Diversity And Sequencing

Round 5E consumes Round 5D `ScoredCandidate` output and produces ordered planner candidates for inspection.

The pipeline boundary is:

```text
ScoredCandidates
  -> DiversitySelector
  -> SelectedCandidates
  -> Sequencer
  -> OrderedCandidates
```

5E does not generate candidates, evaluate eligibility, calculate scores, recalculate relevance, persist sessions, create activities, generate prompts, call an LLM, or mutate learner state.

## Domain Models

`SelectedCandidate` wraps a `ScoredCandidate` with `selection_reason` and selection metadata.

`CandidateSelectionEvaluation` contains selected candidates, unselected scored candidates, rejected eligibility candidates forwarded from 5C/5D, and selection metadata.

`OrderedCandidate` wraps a `SelectedCandidate` with `sequence_position`, `sequencing_reason`, and sequencing metadata.

`CandidateSequencingEvaluation` is the proof endpoint response. It contains ordered candidates plus unselected and rejected candidates for debugging.

## DiversitySelector

The selector uses deterministic greedy constrained selection. It is score-aware, but it is not a descending score sort.

Selection version: `v1`.

Supported diversity dimensions:

- `activity_type`
- `concept_id`

Current policy:

- Same activity type hard limit: `1`.
- Same concept soft penalty: `0.05` per already selected candidate for that concept.
- Primary signal remains `CandidateScore.total_score`.
- Ties are broken deterministically by score and candidate id.

The selector enforces `PlannerConstraints.max_activities` as a selection budget. If fewer candidates are available than the requested budget, it returns fewer candidates and fabricates nothing.

## Sequencer

The sequencer receives only `SelectedCandidate` values. It does not change membership.

Sequencing version: `v1`.

Current explicit activity order for 5B-generated activity types:

```text
watch -> notice -> mcq -> cloze -> dictation
```

Tie-breakers:

- higher score first within the same activity order
- candidate id

This ordering is pedagogical: exposure and noticing come before assessable recognition or listening-production-adjacent activities. It is not a candidate ranking pass.

## Relationship To 5D

Round 5D remains the scoring authority. 5E consumes `ScoredCandidate.score.total_score` but does not inspect or recompute mastery gap, skill gap, learning value, difficulty fit, relevance, or goal-fit scoring factors.

## Relationship To 4D-4

Round 4D-4 `LearnerRelevance` remains upstream of 5D. 5E does not call relevance scoring and does not define a second relevance model.

## Security Boundary

Identity comes only from `CurrentUser.id`.

Client-provided learner state, relevance, score, mastery, skill, language ownership, and hidden scoring weights are not accepted. The proof endpoint only accepts safe planner request fields already represented by `PlannerRequest` and `PlannerConstraints`.

## Read-Only Boundary

5E has no database writes and no persistence model. It does not write:

- `ConceptMastery`
- `LearnerSkillState`
- `ReviewState`
- `LearningSession`
- `SessionActivity`
- `Attempt`
- `Assessment`

No database migration is required.

## Proof Endpoint

```text
GET /api/v1/v3/learner/me/planner/ordering/{learning_object_id}
```

The endpoint authenticates the current user, builds trusted planner context, runs 5B candidate generation, 5C eligibility, 5D scoring, 5E diversity selection, and 5E sequencing. It returns inspectable ephemeral planner output without persistence.

## Future Boundary

Round 5F may assemble `LearningSession` and `SessionActivity` records from ordered candidates. Until then, `sequence_position` is proof output only and is not stored.

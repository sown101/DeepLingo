# DeepLingo Backend Round 5C: Candidate Eligibility / Filtering

## Purpose

Round 5C adds deterministic eligibility filtering for already-generated planner candidates.

```text
LearningObject
    ↓
Candidate Generation
    ↓
Eligibility / Filtering
    ↓
Future Scoring
```

Eligibility answers:

```text
Which generated opportunities are valid for this trusted learner/session context?
```

It does not answer which candidate is best.

## Generation vs Eligibility

Candidate generation asks: what opportunities can exist?

Eligibility asks: which opportunities are structurally and contextually valid?

Scoring asks: how valuable is each eligible candidate?

Sequencing asks: in what order should candidates appear?

Session assembly asks: which activities become persisted session rows?

Round 5C stops after eligibility.

## Domain Results

`EligibilityResult` contains:

- candidate id
- status
- boolean eligibility
- explicit reasons
- candidate

`EligibilityEvaluation` contains:

- user id
- target language
- eligible candidates
- rejected candidate results
- all per-candidate results
- metadata

The result is not persisted.

## Rejection Reasons

The focused reason codes are:

- `wrong_language`
- `target_language_mismatch`
- `missing_source`
- `invalid_learning_object`
- `missing_concept`
- `unsupported_activity`
- `missing_required_context`
- `invalid_constraint`
- `other_structural_reason`

Multiple independent failures can be returned for one candidate.

## Language Validation

Eligibility compares trusted server-side values:

- `PlannerContext.target_language_code`
- `PlannerContext.language_preference.language_code`
- `PlannerCandidate.language_code`

The evaluator does not trust client language as authorization and does not silently rewrite candidate language. Mismatches reject the candidate or context explicitly.

## Provenance Validation

Eligibility validates candidate provenance:

- candidate LearningObject id matches embedded LearningObject id
- candidate concept id matches LearningObject concept id
- LearningObject has source video and transcript segment provenance
- LearningObject has evidence text
- dictation candidates have source timing

5C does not repair or enrich invalid content.

## ActivityEvidencePolicy Relationship

Eligibility reuses Round 4E `ActivityEvidencePolicy`.

Evidence policy is not eligibility. A `no_evidence` policy does not automatically mean a candidate is invalid. For example, `watch` and `notice` can be eligible even though they do not produce mastery evidence.

Activities without a structural 5B generation rule are rejected as unsupported for this stage.

## Session Constraints

`PlannerConstraints` validation remains owned by the request/domain model. In 5C:

- invalid time budgets are rejected by model validation
- invalid max activities are rejected by model validation
- `max_activities` does not truncate candidates
- time budget does not optimize or rank candidates

No deterministic session-type incompatibility rules are defined yet, so 5C does not reject candidates solely by session type.

## Mastery And Relevance Boundary

5C does not use mastery, skill state, relevance, priority, difficulty fit, mastery gap, or skill gap as generic thresholds.

That is intentional. Thresholding and scoring belong to 5D and later. Eligibility remains structural/contextual.

## Determinism

Eligibility is deterministic:

- no randomness
- no LLM
- no current time
- no hidden mutable state
- same candidate plus same PlannerContext gives the same result

## Security

Identity comes from `CurrentUser.id`.

Clients cannot provide:

- user id
- mastery
- relevance
- skill state
- candidate score
- priority
- evidence policy
- trusted language ownership

The proof endpoint is:

```text
GET /api/v1/v3/learner/me/planner/eligibility/{learning_object_id}
```

It authenticates, builds trusted planner context, generates candidates through 5B, evaluates eligibility, and returns an ephemeral result.

## Persistence

Eligibility results are not persisted. There is no eligibility table and no planner candidate table.

## Future 5D Boundary

5D may score eligible candidates using relevance and other trusted factors. 5C does not compute, recalculate, or threshold those scores.

## Deferred Work

Round 5C does not implement:

- candidate scoring
- relevance recalculation
- ranking
- priority
- weighted scoring
- mastery-gap scoring
- skill-gap scoring
- difficulty-fit scoring
- diversity
- sequencing
- session optimization
- LearningSession persistence
- SessionActivity persistence
- activity generation
- exercise generation
- prompt generation
- expected answer generation
- LLM
- mastery updates
- skill updates
- attempts
- assessments
- FSRS
- review scheduling
- Neo4j
- mobile
- legacy migration
- database migrations

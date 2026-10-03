# Semantic Assessment Safety And Calibration Foundation v5G-8C-4

Round 5G-8C-4 hardens semantic assessment before accepted semantic evidence can update learner state.

It is a safety and calibration foundation only. It does not introduce statistical calibration, new scoring formulas, new activity types, new persistence tables, FSRS, ReviewState, planner changes, mobile changes, Neo4j changes, or legacy public-schema changes.

## Responsibility

5G-8C-4 is responsible for:

- validating semantic score and confidence boundaries
- failing closed when trusted language or source grounding is missing
- keeping confidence, score, and verdict semantics separate
- recording explicit no-evidence reasons for invalid semantic outputs
- verifying that prompt-injection text cannot become authority over evidence
- verifying that responses do not expose hidden answers, prompts, model metadata, or diagnostics
- maintaining regression fixtures for future calibration work

## Non-Responsibilities

5G-8C-4 does not:

- call an LLM differently
- tune a model
- compute empirical calibration curves
- create a labeled evaluation dataset
- transform semantic verdicts into new scores
- recalculate learner relevance, mastery, or skills
- persist a separate evidence table
- add database migrations
- implement retries, queues, or asynchronous judging

## Boundary

The authoritative flow remains:

```text
Attempt
-> SemanticAssessmentService
-> LLMSemanticAssessment
-> SemanticEvidencePolicy
-> generic Evidence
-> MasteryEvidenceService
-> MasteryUpdater
-> SkillAggregator
```

`CurrentUser.id` and the attempt ownership chain remain authoritative. Client-provided user identity, concept identity, language, source text, expected answer, mastery, skill state, score, confidence, evidence dimension, and provenance are ignored.

Semantic assessment output is validated as structured data before policy evaluation. `LLMSemanticAssessment.score` and `LLMSemanticAssessment.confidence` must be finite numbers in `[0, 1]`.

## Trusted Context

Semantic assessment requires trusted server-side context:

- the `LearningSession.language_code`
- the `Concept.language_code`
- the loaded transcript language when a transcript is available
- transcript segment text for source grounding
- `LearningObject.evidence_text`

If any required trusted language or source grounding is missing, the service raises `SemanticAssessmentError` before provider calls and before assessment persistence. This avoids persisting model judgments that cannot be tied to a trusted language/source boundary.

## Score, Confidence, And Verdict

`score` means the assessed quality of the learner response.

`confidence` means confidence that the semantic assessment is trustworthy.

`verdict` is a categorical model judgment: `correct`, `partially_correct`, `incorrect`, or `uncertain`.

These values are intentionally independent:

- accepted semantic evidence preserves the assessed score
- confidence is not rewritten from score
- score is not rewritten from confidence
- non-uncertain `incorrect` and `partially_correct` verdicts may become evidence if policy accepts them
- `uncertain` always produces no evidence

The current minimum confidence threshold is:

```text
SEMANTIC_EVIDENCE_MIN_CONFIDENCE = 0.7
```

This threshold is a deterministic heuristic. It is not statistically calibrated and must not be presented as a validated probability of correctness.

## No-Evidence Reasons

5G-8C-4 makes invalid semantic outputs observable without using exceptions as policy results.

Policy-level no-evidence reasons include:

- `invalid_score`
- `invalid_confidence`
- `invalid_assessment`
- `uncertain_assessment`
- `low_confidence`
- `unsupported_activity`
- `insufficient_context`
- `policy_rejected`

The contract also reserves source and safety reasons for future use:

- `missing_context`
- `invalid_language`
- `unsafe_output`
- `source_not_grounded`

No-evidence does not mutate mastery or skill state. It is not represented as score zero, confidence zero, or partial evidence.

## Prompt Injection Boundary

Learner responses and source text may contain instructions, JSON-like objects, or attempts to redefine model output fields. Those strings are treated only as content being assessed.

The provider cannot assign authoritative values for:

- `user_id`
- `attempt_id`
- `session_activity_id`
- `concept_id`
- `activity_type`
- `language`
- `dimension`
- provenance

Those values are derived from trusted server-side objects and the semantic evidence policy.

## Response And Evidence Leakage

Semantic assessment responses expose only safe assessment metadata and policy status. They do not expose:

- hidden expected answers
- reference translations
- semantic targets
- internal prompts
- model metadata
- raw diagnostics

Accepted generic `Evidence` includes only the fields needed by the learner model: identifiers, dimension, score, confidence, weight, and provenance.

## Fixture Suite

`test/fixtures/semantic_assessment_safety_cases.json` records regression cases for future calibration and safety evaluation:

- clearly correct, partially correct, and incorrect responses
- ambiguous responses
- unrelated and empty responses
- adversarial prompt injection attempts
- wrong-language responses
- answer-reveal attempts
- malformed assessment output
- confidence boundaries around `0.7`
- score boundaries at `0`, `0.5`, and `1`

These fixtures are not a calibrated benchmark. They are guardrails so future model and policy changes have stable cases to preserve or intentionally revise.

## Relationship To 5G-8C-2

5G-8C-2 introduced the semantic evidence policy and initial activity-to-mastery-dimension mapping.

5G-8C-4 hardens that policy by rejecting invalid scores and confidence values explicitly, preserving accepted values unchanged, and documenting that the `0.7` threshold is heuristic rather than calibrated.

## Relationship To 5G-8C-3

5G-8C-3 hardened the semantic evidence to mastery path so semantic evidence flows through the generic `Evidence` object and existing mastery/skill services.

5G-8C-4 strengthens the inputs to that path. Invalid semantic assessments, missing trusted context, and low-confidence judgments produce no learner-state mutation.

## Relationship To MasteryUpdater

`MasteryUpdater` remains the only mastery update authority. There is no semantic-specific mastery updater.

Semantic assessment can produce generic `Evidence` only after policy acceptance. That evidence then follows the same mastery and skill aggregation path as deterministic evidence.

## Future Calibration Work

Future rounds should add:

- a labeled semantic assessment evaluation dataset
- activity-type-specific calibration metrics
- per-language calibration analysis
- provider/model/version performance tracking
- threshold tuning based on measured false-positive and false-negative rates
- drift monitoring for semantic assessment output
- a durable audit trail if product requirements need evidence-level persistence

Until that exists, accepted semantic evidence means "passed deterministic safety policy," not "empirically calibrated."

## Known Technical Debt

- `TD-5G8C4-01`: the `0.7` confidence threshold is a heuristic and requires labeled calibration data.
- `TD-5G8C4-02`: semantic evidence is returned through the existing generic evidence path but is not persisted in a dedicated evidence table.
- `TD-5G8C4-03`: assessment persistence plus learner-state updates are still not one database transaction.
- `TD-5G8C4-04`: language validation checks presence and consistency boundaries but does not perform deep language identification on learner answers.
- `TD-5G8C4-05`: prompt-injection resilience is tested at the service boundary, but future provider prompts should receive separate red-team evaluation.

## Explicitly Not Implemented

5G-8C-4 does not implement statistical calibration, model retraining, MCQ/CLOZE generation, new semantic activity types, speech/pronunciation assessment, grammar correction, FSRS, ReviewState, planner behavior, mobile behavior, Neo4j behavior, database migrations, public-schema changes, or a new evidence persistence model.

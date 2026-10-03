# Semantic Evidence Policy v5G-8C-2

Round 5G-8C-2 implements the deterministic policy that converts a validated semantic assessment into either accepted learner evidence or explicit `NO_EVIDENCE`.

## Purpose

Semantic assessment answers: what does the evaluator believe about the learner response?

Semantic evidence policy answers: is that evaluation trustworthy and relevant enough to become learner evidence?

The LLM never decides whether learner state changes. The policy is deterministic application code.

## Boundary

The flow remains:

`Attempt -> Assessment -> SemanticEvidencePolicy -> Evidence | NO_EVIDENCE -> MasteryEvidenceService -> MasteryUpdater -> ConceptMastery / SkillAggregator`

`SemanticEvidencePolicy` is pure domain logic. It does not call Supabase, repositories, FastAPI, an LLM provider, `MasteryUpdater`, or `SkillAggregator`.

## Supported Activities

The policy applies only to semantic text activities already supported by 5G-8B:

- `RECALL`
- `TRANSLATION`
- `SENTENCE_BUILD`

Unsupported activity types return `NO_EVIDENCE` with `unsupported_activity`.

## Verdict Handling

`correct`, `partially_correct`, and `incorrect` may become accepted evidence when confidence and context checks pass.

`uncertain` always returns `NO_EVIDENCE` with `uncertain_assessment`.

Incorrect answers can still be evidence because a trustworthy wrong answer is useful learner-state information.

Uncertain answers are not evidence because the assessment itself is not trustworthy enough to update learner state.

## Confidence Threshold

`SEMANTIC_EVIDENCE_MIN_CONFIDENCE = 0.7`

This is an initial conservative product policy heuristic, not a statistically calibrated probability.

Confidence below the threshold returns `NO_EVIDENCE` with `low_confidence`. A high score never overrides low confidence.

## Score Handling

Accepted evidence preserves the validated semantic assessment score exactly.

The policy does not multiply score by confidence and does not derive confidence from score.

## Activity-To-Dimension Mapping

The policy uses only existing `MasteryDimension` values:

| Activity | Dimension | Rationale |
| --- | --- | --- |
| `RECALL` | `recall` | Learner demonstrates retrieval of the trusted intended meaning. |
| `TRANSLATION` | `comprehension` | Learner demonstrates understanding of source meaning in a target-language response. |
| `SENTENCE_BUILD` | `production` | Learner produces a constrained text response using the intended meaning. |

One semantic assessment produces at most one mastery evidence dimension in this round.

## Decision Table

| Activity | Verdict | Confidence | Result |
| --- | --- | --- | --- |
| `RECALL` | `correct` | high | accepted, `recall` |
| `RECALL` | `partially_correct` | high | accepted, `recall` |
| `RECALL` | `incorrect` | high | accepted, `recall` |
| `RECALL` | `uncertain` | any | `NO_EVIDENCE`, `uncertain_assessment` |
| `RECALL` | non-uncertain | low | `NO_EVIDENCE`, `low_confidence` |
| `TRANSLATION` | `correct` | high | accepted, `comprehension` |
| `TRANSLATION` | `partially_correct` | high | accepted, `comprehension` |
| `TRANSLATION` | `incorrect` | high | accepted, `comprehension` |
| `TRANSLATION` | `uncertain` | any | `NO_EVIDENCE`, `uncertain_assessment` |
| `TRANSLATION` | non-uncertain | low | `NO_EVIDENCE`, `low_confidence` |
| `SENTENCE_BUILD` | `correct` | high | accepted, `production` |
| `SENTENCE_BUILD` | `partially_correct` | high | accepted, `production` |
| `SENTENCE_BUILD` | `incorrect` | high | accepted, `production` |
| `SENTENCE_BUILD` | `uncertain` | any | `NO_EVIDENCE`, `uncertain_assessment` |
| `SENTENCE_BUILD` | non-uncertain | low | `NO_EVIDENCE`, `low_confidence` |
| unsupported activity | any | any | `NO_EVIDENCE`, `unsupported_activity` |

## No-Evidence Rules

The policy uses the reasons defined by 5G-8C-1:

- `unsupported_activity`
- `insufficient_context`
- `invalid_assessment`
- `uncertain_assessment`
- `low_confidence`

`incorrect` is never used as a no-evidence reason.

## Provenance

Accepted evidence preserves trusted identifiers through `SemanticEvidenceProvenance`:

`Assessment -> Attempt -> SessionActivity -> LearningObject -> Concept`

The client never supplies provenance.

## Security

The policy does not accept client score, confidence, verdict, mastery dimension, concept, language, or provenance. Those values are derived from trusted server-side context and validated semantic assessment output.

Accepted evidence contains only generic evidence fields. It does not contain expected answers, reference answers, reference translations, prompts, model names, raw LLM output, or hidden validator diagnostics.

## Mastery Integration

`SemanticAssessmentService` now emits accepted generic `Evidence` when the semantic policy allows it.

`MasteryEvidenceService` remains the existing compatibility boundary that applies evidence through `MasteryUpdater` and then `SkillAggregator`.

There is no `SemanticMasteryUpdater` and no direct semantic call to `ConceptMasteryRepository`.

## Duplicate Behavior

Sequential duplicate assessment behavior remains unchanged: an existing assessment returns `reused` and mastery is not applied again.

The database still lacks a uniqueness constraint on `v3.assessments.attempt_id`, so concurrent duplicate creation remains known debt.

## Technical Debt

- `TD-5G8C2-01`: `0.7` confidence threshold needs calibration with product data.
- `TD-5G8C2-02`: translation-as-comprehension and sentence-build-as-production may need refinement after learner analytics and curriculum review.
- `TD-5G8C2-03`: concurrent duplicate assessment remains race-prone without a database uniqueness constraint or transactional RPC.
- `TD-5G8C2-04`: semantic evidence remains ephemeral inside assessment feedback; no dedicated evidence table exists.

## Non-Goals

5G-8C-2 does not implement a new mastery algorithm, semantic skill mappings, FSRS, review scheduling, speaking assessment, pronunciation scoring, speech recognition, grammar correction, expected-answer generation, a generic LLM judge, database migrations, mobile changes, Neo4j changes, planner changes, generated activity changes, or legacy public-schema changes.

# Semantic Assessment Foundation v5G-8B

Round 5G-8B adds source-grounded semantic assessment for text activities where exact matching is insufficient.

## Deterministic vs Semantic

5G-8A owns deterministic exact-match assessment for `MCQ`, `CLOZE`, and `DICTATION`.

5G-8B introduces an LLM-backed semantic assessor for activities whose learner response may be correct as a paraphrase or natural-language equivalent:

- `RECALL`
- `TRANSLATION`
- `SENTENCE_BUILD`

The LLM is an assessor of the learner response. It is not the authority for activity identity, concept identity, source, language, expected answer, evidence policy, mastery, skill state, review state, or FSRS.

## Trusted Context

Semantic assessment reconstructs the trusted chain server-side:

`CurrentUser.id -> Attempt -> SessionActivity -> LearningSession -> LearningObject -> Concept -> TranscriptSegment -> materialized activity payload -> trusted expected response/context`

The learner response comes from the immutable `Attempt`. Equivalent client-provided query or body fields are ignored.

## Endpoint

Semantic assessment uses the existing assessment endpoint:

`POST /api/v1/v3/learner/me/attempts/{attempt_id}/assess`

No duplicate semantic endpoint is introduced. The existing compatibility service chooses semantic assessment only for supported semantic activity types when the required provider and trusted repositories are available.

## LLM Boundary

The flow is:

`Attempt -> SemanticAssessmentService -> LLMProvider.generate_structured -> validation -> AssessmentRepository.insert -> v3.assessments`

The prompt is versioned as `semantic-assessment-v1` and separates:

- trusted task context
- learner response data
- evaluation instructions

Learner text is delimited and explicitly treated as data to reduce prompt-injection risk.

## Structured Output

The LLM must return `LLMSemanticAssessment`:

- `verdict`: `correct`, `partially_correct`, `incorrect`, or `uncertain`
- `score`: `0.0` to `1.0`
- `confidence`: `0.0` to `1.0`
- `rationale`: concise learner-safe explanation
- `evidence_alignment`: concise learner-safe alignment summary

The model output is strict and rejects extra authority fields such as user IDs, activity IDs, concept IDs, expected answers, mastery, skill state, relevance, priority, review state, or FSRS.

## Score vs Confidence

`score` means how well the response satisfies the task.

`confidence` means how confident the assessor is in that judgment.

They are stored separately. Confidence is not learner ability, mastery confidence, or skill confidence.

## Activity Semantics

`RECALL` evaluates whether the response demonstrates the trusted intended meaning.

`TRANSLATION` evaluates semantic equivalence against trusted source/context/reference translation data.

`SENTENCE_BUILD` evaluates the intended meaning and explicit trusted constraints only.

SPEAKING, SHADOWING, ROLEPLAY, pronunciation, and speech-recognition workflows are not supported by this text semantic assessor.

## Uncertainty

`uncertain` is a first-class result. It is persisted with no overall score and no evidence. High-confidence uncertain output is rejected as internally inconsistent.

Provider failures, malformed output, unsafe output, missing trusted context, or missing semantic targets fail closed and do not create successful assessments.

## Persistence

Semantic assessment writes only through:

`SemanticAssessmentService -> AssessmentRepository.insert -> v3.assessments`

It does not mutate Attempt, SessionActivity, LearningObject, Concept, transcript data, ConceptMastery, LearnerSkillState, ReviewState, or FSRS state.

No database migration is required.

## Mastery Integration

The existing public assessment endpoint still uses `MasteryEvidenceService` for 4D-2 compatibility.

For semantic activity types, the compatibility path delegates to `SemanticAssessmentService`.

As of Round 5G-8C-2, `SemanticAssessmentService` passes validated semantic assessments through the deterministic semantic evidence policy. Accepted semantic evidence flows back through the same `MasteryEvidenceService`, `MasteryUpdater`, and `SkillAggregator` path used by deterministic evidence.

No second mastery path is introduced. `MasteryUpdater` remains the only business boundary for ConceptMastery mutation, and `SkillAggregator` remains the skill-state boundary.

## Answer Secrecy

Assessment responses do not expose:

- trusted expected answer
- reference translation
- raw materialized payload
- internal prompt
- provider/model metadata
- validator diagnostics
- raw generation provenance
- raw AI diagnostics

Learner-facing rationale remains generic and must not reveal hidden reference text verbatim.

## Idempotency

Sequential duplicate assessment requests reuse an existing Assessment for the Attempt. Concurrent duplicate assessment remains known technical debt because `v3.assessments.attempt_id` has no database unique constraint.

## Failure Modes

The service handles:

- provider timeout/failure
- malformed structured output
- invalid verdict, score, or confidence
- unsafe authority fields
- unsupported activity type
- insufficient trusted semantic target
- cross-user or missing attempt
- unmaterialized activity
- prompt injection attempts in learner response

Failed semantic assessment does not create a successful Assessment.

## Technical Debt

- `TD-5G8B-01`: semantic evidence policy is intentionally absent for mastery until a future round defines dimensions and weights.
- `TD-5G8B-02`: concurrent duplicate assessment creation remains race-prone without a database uniqueness constraint or transactional RPC.
- `TD-5G8B-03`: answer-reveal policy is still undefined, so feedback stays conservative.
- `TD-5G8B-04`: semantic prompt quality will need product tuning and evaluation before broad release.

## Explicitly Deferred

5G-8B does not implement speaking assessment, pronunciation assessment, speech recognition, shadowing scoring, roleplay scoring, generic grammar correction, unrestricted LLM judging, expected-answer generation, a new mastery algorithm, FSRS, review scheduling, learner relevance, planner changes, mobile changes, Neo4j changes, legacy public-schema changes, or speculative migrations.

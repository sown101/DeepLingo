# DeepLingo Backend Round 4E: Activity Evidence Policy Foundation

## Purpose

Round 4E centralizes activity assessment and evidence semantics:

```text
Activity
   ↓
ActivityEvidencePolicy
   ↓
Evaluator
   ↓
Assessment
   ↓
Evidence
   ├──→ MasteryUpdater
   └──→ SkillAggregator
```

The policy layer answers: what evidence can this activity produce?

It does not answer how evidence changes learner state. `MasteryUpdater` owns ConceptMastery mutation. `SkillAggregator` owns LearnerSkillState mutation.

## Core Distinctions

Assessment is not Evidence.

Evidence is not Mastery.

`no_evidence` is not score `0.0`.

WATCH is not mastery evidence.

An incorrect deterministic response produces score `0.0` evidence. An unsupported or malformed activity response produces `no_evidence` and must not update ConceptMastery or LearnerSkillState.

## ActivityEvidencePolicy

`ActivityEvidencePolicy` defines:

- activity type
- expected response type
- evaluator type
- allowed evidence dimensions
- evidence weight
- assessment confidence
- modality requirements
- whether evidence can be produced
- no-evidence reason

Policy objects are immutable semantic configuration from the caller's perspective. Resolving a policy does not write learner state.

## Policy Registry

Every established v3 activity type has exactly one registered policy:

- watch
- notice
- mcq
- cloze
- dictation
- recall
- translation
- sentence_build
- speaking
- shadowing
- roleplay
- review

Unknown activity types fail safely.

## Implemented Evaluators

Only trustworthy deterministic evaluators are implemented.

| Activity | Evaluator | Expected trusted field | Submitted field | Evidence |
| --- | --- | --- | --- | --- |
| mcq | deterministic_mcq | `correct_option` | `selected_option` | recognition |
| cloze | deterministic_cloze | `answer` | `answer` | recall |
| dictation | deterministic_dictation | `text` | `text` | listening |

MCQ uses exact option equality.

CLOZE and DICTATION use exact matching after normalization.

## Unsupported Activities

These currently produce `no_evidence`:

- watch
- notice
- recall
- translation
- sentence_build
- speaking
- shadowing
- roleplay
- review

SPEAKING, SHADOWING, and ROLEPLAY need a future speech, listening, or conversational evaluator before evidence is safe. WATCH remains exposure only.

## Normalization

Text evaluation normalization is:

```text
NFKC Unicode normalization
strip leading/trailing whitespace
casefold
collapse internal whitespace
```

Punctuation is preserved. Words are not removed. There is no fuzzy matching.

## Confidence

Assessment confidence means confidence that the evaluator correctly assessed the response. It is not user confidence, mastery confidence, or skill confidence.

The deterministic v1 evaluators use:

```text
assessment_confidence = 1.0
```

because exact matching against trusted expected values is fully deterministic when required fields exist.

## Weight

Score, confidence, and weight remain distinct:

- score: observed performance
- confidence: evaluator certainty
- weight: influence strength of this observation

The v1 evidence weight is:

```text
evidence_weight = 1.0
```

Weight is not derived from score or confidence.

## Expected-Answer Trust

Expected answers come only from trusted server-side `SessionActivity.expected_response_payload`.

Clients may submit raw activity responses only. Clients cannot provide:

- user_id
- concept override
- expected answer
- score
- correctness
- confidence
- evidence
- skill
- modality
- language
- mastery
- priority

Payload fields such as client-submitted `correct_option`, `score`, `evidence`, `skill`, or `modality` are ignored by policy evaluators.

## Assessment And Evidence

Evaluators produce `DeterministicAssessment`.

Evidence is derived separately from:

```text
DeterministicAssessment + ActivityEvidencePolicy
```

Evidence dimensions are policy-controlled. Evaluators do not invent dimensions.

## Duplicate Assessment Behavior

Round 4E preserves Round 4D-2.1 duplicate behavior. If an attempt already has an assessment:

- status is `reused`
- no new assessment is inserted
- no new evidence is created
- MasteryUpdater does not run again
- SkillAggregator does not run again
- sample counts do not inflate

Known limitation: `v3.assessments.attempt_id` still lacks a database uniqueness constraint, so concurrent duplicate assessment remains a future migration concern.

## Security Boundary

The production flow remains:

```text
submit raw attempt
   ↓
server loads authorized SessionActivity
   ↓
server resolves policy
   ↓
server evaluates trusted expected data
   ↓
server derives Evidence
   ↓
MasteryUpdater and SkillAggregator update learner state
```

Identity is `CurrentUser.id` only. Session ownership is checked before assessment.

## Relationship To Other Layers

`MasteryUpdater` reads Evidence and updates ConceptMastery. ActivityEvidencePolicy does not know mastery state or formulas.

`SkillAggregator` reads Evidence and updates LearnerSkillState. ActivityEvidencePolicy does not know skill scores or aggregation formulas.

Learner Relevance scores candidate usefulness. Round 4E does not consume relevance and does not produce priority.

Future Adaptive Session Planner may combine LearningObjects, relevance scores, learner state, and activity policies. Round 4E does not implement planning.

## Known Limitations

- No AI, LLM, speech, or human evaluator is implemented.
- TRANSLATION and SENTENCE_BUILD remain no-evidence until deterministic semantics are explicitly designed.
- REVIEW remains no-evidence because review mode-specific semantics are not yet represented in SessionActivity.
- WATCH exposure analytics belong to a future dedicated model.
- Assessment, mastery update, and skill aggregation are still not wrapped in a single database transaction.
- Concurrent duplicate assessment is not fully race-safe without a future database constraint.

## Deferred Work

Round 4E does not implement:

- Adaptive Session Planner
- candidate ranking
- candidate selection
- session generation
- activity generation
- exercise generation
- AI assessment
- speech AI
- Azure Speech
- FSRS or ReviewState changes
- gamification
- Neo4j
- mobile
- legacy migration
- database migrations, tables, columns, indexes, triggers, constraints, or RPCs

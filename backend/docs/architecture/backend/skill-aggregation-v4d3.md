# DeepLingo Backend Round 4D-3: Skill Aggregation Foundation

## Purpose

Round 4D-3 creates the deterministic boundary between concept-level evidence and language-skill-level learner state.

```text
Evidence
   |
   |--> MasteryUpdater -> ConceptMastery
   |
   `--> EvidenceSkillMapper -> SkillContribution -> SkillAggregator -> LearnerSkillState
```

ConceptMastery is state for a specific Concept. LearnerSkillState is a broader estimate for `(user_id, language_code, skill)`. The aggregator consumes Evidence; it does not reread ConceptMastery as if mastery were a new observation.

## Schema Audit

Existing schema supports this round without migrations:

- `v3.learner_skill_states`: `(user_id, language_code, skill)` primary key plus `score`, `confidence`, `sample_count`.
- `v3.concept_mastery`: concept-level learner state, not used as skill evidence.
- `v3.assessments`: stores assessment feedback and evidence provenance.
- `v3.learning_objects`: grounds evidence to a Concept when an activity references a LearningObject.
- `v3.concepts`: provides trusted `language_code` and `type`.
- `v3.languages`: public language metadata.

No new evidence table, skill taxonomy, columns, triggers, RPCs, or migrations were added.

## Skill Taxonomy

Only the existing `v3.skill_type` values are used:

- listening
- reading
- vocabulary
- grammar
- speaking
- pronunciation

## SkillContribution

`SkillContribution` is an observation, not the final skill score. It contains:

- user_id
- language_code
- skill
- evidence_score
- evidence_confidence
- evidence_weight
- evidence_dimension
- attempt_id
- assessment_id
- concept_id
- learning_object_id where available
- provenance

## Mapping Rules

The mapper is conservative:

- recognition -> vocabulary
- recognition from text-based activities -> vocabulary and reading
- comprehension from dictation -> listening
- comprehension from text-based activities -> reading
- listening -> listening
- recall on grammar concepts -> grammar
- recall on other concepts -> vocabulary
- production from oral activities -> speaking
- production from grammar concepts or sentence-build activities -> grammar
- speaking -> speaking
- pronunciation -> pronunciation
- unsupported or ambiguous mappings -> no contribution

Text-based activities are MCQ, cloze, translation, sentence build, and review. Oral activities are speaking, shadowing, and roleplay.

## Aggregation Formula

For each contribution and each affected `(user_id, language_code, skill)` row:

```text
old_weight = max(sample_count, 1)

new_score =
  (
    old_score * old_weight
    +
    contribution_score * contribution_weight
  )
  /
  (
    old_weight + contribution_weight
  )
```

Scores are clamped to `0..1` and rounded to three decimals.

## Confidence

Confidence remains distinct from score. It is confidence in the skill estimate, not correctness and not user self-confidence.

```text
new_confidence =
  old_confidence
  +
  (1 - old_confidence) * 0.15 * contribution_confidence
```

Confidence is clamped to `0..1`.

## Sample Count

`sample_count` increments once per meaningful SkillContribution for that specific skill row. If one evidence item legitimately maps to two skills, that is one observation per affected skill row. Unsupported evidence, duplicate assessments, GET requests, profile reads, mastery reads, and WATCH without assessment do not increment skill `sample_count`.

## Language Isolation

Language comes from trusted domain data, specifically the Concept loaded by the server. Clients cannot submit skill labels or language-specific skill state mutations. English vocabulary does not affect Japanese vocabulary, and vocabulary does not affect listening unless the mapper explicitly emits that contribution.

## Duplicate Prevention

Round 4D-3 reuses Round 4D-2.1 duplicate assessment protection. Sequential duplicate assessment requests return the existing assessment and do not re-run `MasteryUpdater` or `SkillAggregator`.

The current schema still has no unique constraint on `assessments.attempt_id`, so concurrent duplicate assessment processing is not fully race-safe without a future migration.

## Transaction Limitation

Assessment, mastery update, and skill aggregation are not wrapped in a single database transaction because the current repository infrastructure has no transaction/RPC boundary. The service validates before writing and avoids false success on known mastery failures, but production-scale processing should move the whole unit of work into a transaction or RPC.

## Write Path

LearnerSkillState writes follow:

```text
Evidence
   ↓
EvidenceSkillMapper
   ↓
SkillContribution
   ↓
SkillAggregator
   ↓
LearnerSkillStateRepository
   ↓
v3.learner_skill_states
```

The repository persists calculated state and contains no aggregation formula.

## Deferred Work

Round 4D-3 does not implement:

- adaptive session planning
- exercise generation
- learner relevance
- difficulty adaptation
- FSRS or ReviewState changes
- review scheduling
- gamification
- AI or LLM assessment
- speech scoring
- Neo4j
- mobile changes
- legacy table access
- background jobs
- Round 4D-4 adaptive ranking


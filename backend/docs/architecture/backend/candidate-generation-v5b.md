# DeepLingo Backend Round 5B: Candidate Generation

## Purpose

Round 5B adds deterministic candidate generation for the Adaptive Session Planner.

```text
LearningObject
    ↓
CandidateGenerator
    ↓
PlannerCandidate
```

Candidate generation transforms trusted LearningObjects into possible future learning opportunities. It does not decide whether the learner should receive those opportunities.

## LearningObject vs PlannerCandidate

`LearningObject` is a contextual, evidence-backed learning opportunity from real content.

`PlannerCandidate` is a possible way to turn a LearningObject into a future activity opportunity.

They are not the same thing. One LearningObject may produce multiple candidates, such as:

- `LO + watch`
- `LO + mcq`
- `LO + cloze`
- `LO + dictation`

Candidate identity is deterministic:

```text
{learning_object_id}:{activity_type}:{variant_key}
```

The default variant key is currently `default`, leaving space for future variants.

## Responsibility Boundary

Candidate generation answers:

```text
Can this LearningObject conceptually produce this activity opportunity?
```

It does not answer:

- is this opportunity eligible for this learner?
- how relevant is it?
- how should it be ranked?
- how should candidates be sequenced?
- what prompt or expected answer should be generated?
- should a LearningSession or SessionActivity be persisted?

## ActivityEvidencePolicy Relationship

Round 5B reuses Round 4E `ActivityEvidencePolicy` for the existing activity taxonomy and evidence semantics.

The generator does not duplicate the activity enum or evidence rules. Each generated candidate carries the resolved policy for its activity type.

Important distinction:

```text
no_evidence policy != cannot generate learning opportunity
```

For example, `watch` and `notice` currently do not produce mastery evidence, but they can still be candidate opportunities.

## Structural Generation Rules

The v1 structural candidate registry supports:

- `watch`
- `notice`
- `mcq`
- `cloze`
- `dictation`

The generator uses `LearningObject.supported_activity_types` when provided. If no supported activity types are present, it falls back to the structural default order:

```text
watch, notice, mcq, cloze, dictation
```

Deferred activity types are omitted with explicit metadata reasons:

- `recall`
- `translation`
- `sentence_build`
- `speaking`
- `shadowing`
- `roleplay`
- `review`

These are deferred because the current LearningObject representation does not yet provide enough trusted structure for safe prompt/expected-answer generation.

## Determinism

Generation is deterministic:

- no LLM calls
- no random sampling
- no current time in candidate identity
- no ranking or sorting by learner state
- stable output order from trusted activity order

The same LearningObject, Concept, target language, and policy configuration produce the same candidate set.

## Trusted Inputs

The generator requires trusted server-side data:

- LearningObject
- Concept
- target language from PlannerContext / UserLanguagePreference
- ActivityEvidencePolicy

It rejects:

- missing LearningObject id
- empty evidence text
- unknown supported activity type
- LearningObject/Concept mismatch
- Concept language mismatch with trusted target language

## Security

Authenticated identity comes from `CurrentUser.id`.

Clients cannot provide:

- user_id
- concept_id override
- language ownership
- mastery
- skill state
- relevance
- difficulty
- learning value
- evidence policy
- expected answer
- assessment result
- priority score

The proof endpoint loads trusted LearningObject and Concept data before generation:

```text
GET /api/v1/v3/learner/me/planner/candidates/{learning_object_id}
```

## Persistence

Candidates are ephemeral domain objects in Round 5B.

There is no `planner_candidates` table and no candidate persistence. This avoids premature constraints such as `UNIQUE(learning_object_id)`, which would be wrong because one LearningObject can produce multiple activity opportunities.

## Future Responsibilities

5C Eligibility will decide whether generated candidates are compatible with a learner/session context.

5D Scoring will consume relevance and other trusted signals to score eligible candidates.

5E Diversity and Sequencing will order and balance selected candidates.

5F Session Assembly will create LearningSession and SessionActivity rows.

## Deferred Work

Round 5B does not implement:

- eligibility filtering
- relevance recalculation
- ranking
- scoring
- diversity
- sequencing
- session generation
- LearningSession persistence
- SessionActivity persistence
- exercise generation
- prompt generation
- expected answer generation
- LLM calls
- mastery updates
- skill updates
- attempts
- assessments
- FSRS
- review scheduling
- Neo4j
- mobile changes
- legacy migration
- database migrations

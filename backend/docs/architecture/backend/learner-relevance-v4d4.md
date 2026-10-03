# DeepLingo Backend Round 4D-4: Learner Relevance / Priority Scoring

## Purpose

Round 4D-4 adds a deterministic read-only scoring primitive:

```text
LearningObject
      +
ConceptMastery
      +
LearnerSkillState
      +
UserLanguagePreferences
      ↓
LearnerRelevanceScorer
      ↓
Eligibility
      +
Factor Breakdown
      +
Relevance Score
      +
Priority Score
      ↓
Future Adaptive Session Planner
```

4D-4 scores candidates. It does not select candidates. It does not create sessions.

## Domain Separation

`LearningObject.learning_value_score` is learner-independent educational value.

Learner relevance answers: how relevant is this object to this learner now?

Priority is kept separate as the score future planning code will read. In v1, `priority_score` mirrors `relevance_score` because session goals, time budgets, diversity, sequencing, and review needs belong to the future Adaptive Session Planner.

ConceptMastery and LearnerSkillState remain learner state. The scorer never mutates either.

## Eligibility

Eligibility is a hard boundary before scoring. The scorer uses the trusted Concept language attached to the LearningObject and the server-loaded `UserLanguagePreference`.

If the learner has no preference for the Concept language, the result is:

- `eligible = false`
- `relevance_score = 0`
- `priority_score = 0`
- an explicit eligibility reason

High learning value, weak mastery, or weak skills cannot rescue an ineligible language.

## Factors

The configured weights are:

- mastery_gap: `0.40`
- skill_gap: `0.25`
- learning_value: `0.20`
- difficulty_fit: `0.15`

All available factor values are normalized to `[0.0, 1.0]`. If a factor is unavailable, it is marked unavailable and receives `effective_weight = 0`. Effective weights are re-normalized across available factors so missing data is not silently treated as either weakness or penalty.

## Concept Mastery Gap

Observed mastery uses `ConceptMastery.overall`, `state`, `confidence`, and `sample_count`.

No mastery row, `UNKNOWN`, or zero samples means discovery relevance, currently `0.72`. This is intentionally not labeled poor performance.

For observed non-mastered concepts:

```text
mastery_gap = (1 - overall) * 0.90 + (1 - confidence) * 0.10
```

Confidence is an uncertainty adjustment only. It is not mastery and it is not correctness.

`MASTERED` concepts receive low relevance, currently `0.12`, but are not deleted from consideration.

## Skill Relevance

Target skills are inferred only from trusted server-side content:

- `LearningObject.supported_activity_types`
- fallback `Concept.type`

The client cannot provide skill, modality, or language. If no matching `LearnerSkillState` exists, `skill_gap` is unavailable. Missing skill state does not mean weak skill.

When relevant skill states exist:

```text
skill_gap = 1 - average(relevant_skill_scores)
```

## Learning Value

`learning_value` uses `LearningObject.learning_value_score` as content-level value. It is clamped to `[0.0, 1.0]` by the model/schema. Missing learning value is unavailable.

The scorer never re-runs enrichment and never changes `learning_value_score`.

## Difficulty Fit

`difficulty_fit` uses `LearningObject.difficulty_score` plus relevant skill scores. If either is missing, the factor is unavailable.

The v1 heuristic assumes a slight challenge is appropriate:

```text
ideal_difficulty = average(relevant_skill_scores) + 0.15
difficulty_fit = 1 - abs(difficulty_score - ideal_difficulty) / 0.60
```

Very easy or very difficult content receives a lower fit score. This is not a full adaptive difficulty model.

## Explanation

The explanation is deterministic. It names the priority band and the strongest weighted available factor. No LLM, embeddings, ranking model, or external API is used.

## Missing Data

Missing data is explicit:

- no ConceptMastery: discovery relevance
- no relevant LearnerSkillState: `skill_gap` unavailable
- no `difficulty_score`: `difficulty_fit` unavailable
- no `learning_value_score`: `learning_value` unavailable
- no matching language preference: ineligible

UNKNOWN is not WEAK. UNKNOWN means insufficient evidence, with discovery relevance for future exploration.

## Security Boundary

The proof endpoint uses `CurrentUser.id` only. It does not accept client-provided learner state, language, skill, mastery, difficulty, learning value, relevance, priority, or factor scores.

## Read-Only Invariant

Round 4D-4 does not write:

- LearningSession
- SessionActivity
- Attempt
- Assessment
- Evidence
- ConceptMastery
- LearnerSkillState
- ReviewState
- LearningObject
- UserLanguagePreference

The service loads trusted data and returns a structured score.

## Relationship To Prior Rounds

`MasteryUpdater` converts Evidence into ConceptMastery. 4D-4 reads ConceptMastery but never updates it.

`SkillAggregator` converts Evidence into LearnerSkillState. 4D-4 reads LearnerSkillState but never updates it.

## Deferred Work

Round 4D-4 does not implement:

- adaptive session planning
- candidate selection
- ranking or top-k queries
- activity generation
- exercise generation
- sequencing
- AI or LLM scoring
- speech AI
- FSRS or ReviewState
- scheduling
- gamification
- Neo4j
- mobile changes
- legacy migration
- database migrations, tables, columns, indexes, triggers, or RPCs

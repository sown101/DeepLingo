# DeepLingo Backend Round 5A: Adaptive Session Planner Domain Foundation

## Responsibility

Round 5A defines the Adaptive Session Planner domain contract:

```text
LearningObjects
  +
ConceptMastery
  +
LearnerSkillState
  +
LearnerRelevance
  +
UserLanguagePreferences
  +
ActivityEvidencePolicies
  +
learning goals / time budget
      ↓
Adaptive Session Planner
      ↓
LearningSession
      ↓
SessionActivities
```

This round defines the boundary only. It does not choose candidates, rank them, sequence them, or create sessions.

## Non-Responsibilities

Round 5A does not implement:

- candidate generation
- eligibility filtering
- candidate scoring
- diversity
- sequencing
- session generation
- activity generation
- exercise generation
- AI planning
- FSRS
- review scheduling
- attempts
- assessments
- mastery updates
- skill updates
- Neo4j
- mobile integration
- legacy routes
- database migrations

## Domain Models

`PlannerRequest` contains a planning goal and constraints. It forbids extra fields so clients cannot submit user identity, mastery, skill state, relevance, difficulty, learning value, evidence policy, or language ownership.

`PlanningGoal` currently supports:

- balanced
- listening
- vocabulary
- review
- discovery
- production

`PlannerConstraints` currently supports:

- target language
- time budget in seconds
- max activities
- session type

Constraints are a contract only in 5A. Enforcement belongs to later planner rounds.

`PlannerContext` represents trusted server-side information loaded for a future planner:

- authenticated user id
- target language preference
- learner skill states
- concept mastery list
- relevant learning objects
- learner relevance results
- activity evidence policies
- planner candidates

In 5A, candidate, mastery, learning-object, and relevance lists are empty because candidate generation and scoring are deferred.

`PlannerCandidate` represents a possible future learning opportunity without mutating learner state.

`PlannerDecision` represents future planner output. It is not an assessment.

## Input Boundary

Identity comes exclusively from `CurrentUser.id`.

The proof endpoint accepts only safe goal and constraint parameters. The server validates the target language against active languages and the current user's saved language preferences.

## Output Boundary

The context proof endpoint is:

```text
GET /api/v1/v3/learner/me/planner/context
```

It exposes planner context needed for architecture verification and does not expose secrets or credentials.

## Relationships

Round 4D-4 LearnerRelevance produces learner-specific relevance values. 5A models where those values will enter planner context, but does not recalculate or rank relevance.

Round 4E ActivityEvidencePolicy defines what evidence future activities can produce. 5A includes the policy registry in context so future planning can reason about available activity semantics.

`MasteryUpdater` remains the owner of ConceptMastery mutation. The planner service does not mutate mastery.

`SkillAggregator` remains the owner of LearnerSkillState mutation. The planner service does not mutate skill state.

## Future 5B-5G Work

Later rounds may add:

- trusted candidate collection
- language/content eligibility filtering
- relevance consumption
- constraint enforcement
- diversity and sequencing
- LearningSession creation
- SessionActivity creation
- review scheduling integration

Those are intentionally absent from 5A.

## Technical Debt

The current context endpoint exposes empty candidate/relevance/mastery collections until a future trusted candidate source exists.

There is no transaction boundary because 5A is read-only and creates no planner output rows.

Legacy public-schema migration remains outside this round.

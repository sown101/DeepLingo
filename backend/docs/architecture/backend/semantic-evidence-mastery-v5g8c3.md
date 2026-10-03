# Semantic Evidence To Mastery Hardening v5G-8C-3

Round 5G-8C-3 hardens and verifies the semantic assessment to learner-state path.

It does not add new semantic activity types, mastery dimensions, persistence models, FSRS, speech assessment, planner behavior, mobile behavior, Neo4j behavior, or legacy public-schema behavior.

## Complete Flow

The authoritative semantic flow remains:

`Attempt -> Assessment -> SemanticEvidencePolicy -> Evidence -> MasteryEvidenceService -> MasteryUpdater -> ConceptMastery`

Skill state flows through the existing path:

`Evidence -> EvidenceSkillMapper -> SkillAggregator -> LearnerSkillState`

There is no semantic-specific mastery updater, skill updater, evidence repository, or alternate learner-state mutation path.

## Activity Mapping

The current deterministic semantic evidence mapping is:

| Semantic Activity | Mastery Dimension |
| --- | --- |
| `RECALL` | `recall` |
| `TRANSLATION` | `comprehension` |
| `SENTENCE_BUILD` | `production` |

One semantic assessment can produce at most one evidence item.

Unsupported or unmapped semantic activities produce `NO_EVIDENCE` and do not mutate learner state.

## Score And Confidence

Semantic assessment score remains the learner performance estimate.

Semantic assessment confidence remains confidence in the assessment.

When evidence is accepted:

- `evidence.score == semantic_assessment.score`
- `evidence.confidence == semantic_assessment.confidence`

The system does not compute `score * confidence` and does not use confidence as learner performance.

The confidence threshold remains owned by `SemanticEvidencePolicy`.

## No-Evidence Behavior

No-evidence cases return no generic `Evidence` and therefore do not reach `MasteryUpdater` or `SkillAggregator`.

Covered no-evidence cases include:

- uncertain verdict
- confidence below threshold
- missing confidence
- malformed semantic assessment
- unsupported activity
- missing dimension mapping
- missing trusted concept
- missing trusted language
- invalid score
- invalid provenance

## Mastery Mutation Boundary

`MasteryUpdater` remains the only business-level `ConceptMastery` mutation path.

Round 5G-8C-3 also hardens `MasteryEvidenceService` by precomputing skill contributions before applying mastery. If trusted skill aggregation context is invalid, such as a missing concept language, the service fails before applying mastery. This prevents a partial learner-state update where mastery changes but skill aggregation cannot run.

Assessment persistence and learner-state persistence are still not atomic with the current Supabase/PostgREST repository flow.

## Skill Aggregation Boundary

Semantic evidence uses the existing `EvidenceSkillMapper` and `SkillAggregator`.

The current existing skill mappings are:

| Semantic Evidence | Existing Skill Contribution |
| --- | --- |
| `recall` from `RECALL` | `vocabulary`, or `grammar` for grammar concepts |
| `comprehension` from `TRANSLATION` | `reading` |
| `production` from `SENTENCE_BUILD` | `grammar` |

The skill taxonomy is unchanged.

## Duplicate Behavior

Sequential duplicate assessment reuse remains application-guarded:

1. First semantic assessment can create one assessment and one evidence item.
2. `MasteryEvidenceService` applies that evidence once.
3. A duplicate assessment call returns `reused`.
4. No second mastery update occurs.
5. No second skill aggregation occurs.

The existing database debt remains: `v3.assessments.attempt_id` has no unique constraint, so concurrent duplicate requests can still race.

## Deterministic Path Preservation

Deterministic activities remain separate:

| Activity | Path | Dimension |
| --- | --- | --- |
| `MCQ` | deterministic assessment | `recognition` |
| `CLOZE` | deterministic assessment | `recall` |
| `DICTATION` | deterministic assessment | `listening` |
| `WATCH` | no evidence | none |
| `NOTICE` | no evidence | none |

Deterministic activities do not route through `SemanticEvidencePolicy`.

## Persistence Limitation

No Evidence table is introduced in this round.

Semantic evidence remains represented as ephemeral domain `Evidence` and serialized in the existing assessment feedback payload when an assessment is created.

No database migration, RLS change, new index, new constraint, or Supabase function is added.

## Security

Clients cannot submit authoritative semantic evidence data.

The server derives activity type, concept, learning object, language, semantic score, semantic confidence, verdict, dimension, and provenance from the trusted server-side chain:

`CurrentUser.id -> Attempt -> SessionActivity -> LearningSession -> LearningObject -> Concept -> Assessment`

Evidence payloads do not include expected answers, reference answers, prompts, raw LLM diagnostics, model metadata, hidden answers, or validator internals.

## Technical Debt

- `TD-5G8C3-01`: assessment persistence and mastery/skill updates are not transactionally atomic.
- `TD-5G8C3-02`: concurrent duplicate assessments remain race-prone without a database uniqueness constraint or transactional RPC.
- `TD-5G8C3-03`: semantic confidence threshold and activity-dimension mappings need product calibration and curriculum review.
- `TD-5G8C3-04`: semantic evidence is not stored in a dedicated evidence table.

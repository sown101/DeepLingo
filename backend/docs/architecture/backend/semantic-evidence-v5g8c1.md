# Semantic Evidence Contract v5G-8C-1

Round 5G-8C-1 defines the internal contract for deciding whether a validated semantic assessment may become learner evidence.

It does not implement the final semantic evidence policy.

## Problem

Round 5G-8B can create source-grounded semantic assessments for text activities. Those assessments are interpretations of an attempt, but they are not automatically learner-state evidence.

The system needs a separate contract that can represent:

- usable semantic evidence
- explicit no-evidence outcomes
- mastery dimension candidates from the existing taxonomy
- score and confidence as separate values
- provenance back to the trusted assessment chain

## Boundary

The learner pipeline remains:

`Attempt -> Assessment -> Evidence -> Mastery`

Attempt is the immutable raw learner fact.

Assessment is the server-generated interpretation of that attempt.

Evidence is the policy-approved learning signal derived from assessment.

Mastery is the consequence of evidence and remains owned by the existing `MasteryUpdater`.

## Assessment Is Not Evidence

A semantic verdict such as `correct`, `partially_correct`, or `incorrect` does not by itself mean mastery should update.

An incorrect semantic assessment can still be valid evidence if the future policy accepts the assessment as trustworthy.

An uncertain semantic assessment can be a valid assessment record while producing `NO_EVIDENCE`.

## Contract

The contract lives in:

`app/domain/models/semantic_evidence.py`

It defines:

- `SemanticEvidenceStatus`: `accepted` or `no_evidence`
- `SemanticNoEvidenceReason`: machine-readable no-evidence reasons
- `SemanticEvidenceProvenance`: compact trace identifiers
- `SemanticEvidenceDecision`: frozen decision value object
- `accepted_semantic_evidence(...)`: helper for accepted evidence decisions
- `no_semantic_evidence(...)`: helper for explicit no-evidence decisions

Accepted decisions can be converted to the existing generic `Evidence` object. This avoids creating a competing mastery-evidence representation.

## Score vs Confidence

`score` means how well the learner response satisfied the task.

`confidence` means how trustworthy the assessment/evidence decision is.

They are separate bounded values. Confidence is not derived from score, and score is not reused as confidence.

## Verdict vs Evidence Status

The semantic assessment verdict comes from `SemanticAssessmentVerdict`.

The evidence decision status is separate:

- `accepted`: the semantic result may become generic `Evidence`
- `no_evidence`: the semantic result must not update learner state

The contract does not duplicate the semantic verdict enum.

## No Evidence

No-evidence is explicit and must include a machine-readable reason:

- `uncertain_assessment`
- `low_confidence`
- `unsupported_activity`
- `invalid_assessment`
- `insufficient_context`
- `policy_rejected`

No-evidence is never represented as score zero, confidence zero, a null dimension without reason, an empty object, or an exception.

## Provenance

`SemanticEvidenceProvenance` preserves identifiers needed to trace:

`Evidence -> Assessment -> Attempt -> SessionActivity -> LearningObject -> Concept`

It stores identifiers only, not full domain objects or hidden source content.

## Security Boundary

The contract is internal and must be built from trusted server-side objects.

It does not accept client authority over user identity, concept identity, language, activity type, score, confidence, mastery dimension, assessment verdict, or evidence status.

No expected answer, reference translation, hidden correct option, internal prompt, LLM diagnostics, or model metadata fields exist on the semantic evidence DTO.

## Persistence Boundary

5G-8C-1 adds no database migrations and no new tables.

The contract has no repository dependency and performs no database writes.

`v3.assessments` remains the assessment persistence boundary. Future accepted semantic evidence will flow into the existing generic `Evidence` object and then through existing mastery services.

## Relationship To 4E

Round 4E `ActivityEvidencePolicy` remains unchanged.

The deterministic 4E policy still authorizes evidence for `MCQ`, `CLOZE`, and `DICTATION`.

For `RECALL`, `TRANSLATION`, and `SENTENCE_BUILD`, the 4E registry reported `produces_evidence = false` at the time 5G-8C-1 was introduced. 5G-8C-1 did not alter that product policy.

## Deferred To 5G-8C-2

The next round can implement a deterministic semantic evidence policy that consumes:

`SemanticAssessment -> SemanticEvidenceDecision -> Evidence | NO_EVIDENCE`

Round 5G-8C-2 now owns the initial deterministic confidence threshold, activity-to-dimension mapping, and semantic evidence approval policy.

## Non-Goals

5G-8C-1 does not implement full semantic evidence policy, confidence thresholds, verdict-to-score transformation, activity-to-dimension mapping, semantic skill aggregation, mastery algorithm changes, FSRS, review scheduling, speaking, pronunciation, speech recognition, grammar correction, answer generation, LLM judge replacement, database migrations, mobile changes, Neo4j changes, legacy public-schema changes, planner changes, or generated activity changes.

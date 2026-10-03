# DeepLingo Backend Round 5G-10E-1: Review Context Resolution Foundation

Round 5G-10E-1 resolves trusted source context for an already selected adaptive review candidate.

Pipeline:

```text
SelectedReviewCandidate
-> ReviewContextResolver
-> ReviewContextResolutionResult
```

This round bridges review selection to future review activity generation. It does not generate, validate, persist, assess, or schedule review activity payloads.

5G-10E-1 resolves trusted context. It does not materialize review activities.

ReviewCandidate expresses a review decision; LearningObject provides source-grounded evidence.

## Responsibility

`ReviewContextResolver` receives authenticated `CurrentUser` identity and a `SelectedReviewCandidate`, then resolves a source-grounded `ReviewContext` from v3 canonical data:

- `Concept`
- `LearningObject`
- `TranscriptSegment`
- `VideoTranscript`
- optional `SegmentTranslation`
- optional `SegmentRomanization`

The protected proof endpoint resolves by path `concept_id` and `review_mode` only after asking the server-side review selection pipeline for the authenticated user's selected candidates.

## Non-Responsibilities

10E-1 does not:

- create `LearningSession`
- create `SessionActivity`
- generate activities
- call an LLM
- generate prompts, options, answers, examples, or audio
- create attempts or assessments
- update `ReviewState`
- create `ReviewEvent`
- update `ConceptMastery`
- update `LearnerSkillState`
- recalculate review candidate score
- recalculate learner relevance
- run FSRS
- persist resolved context
- modify mobile, Neo4j, or legacy public-schema architecture

## Domain Models

`ReviewContext` is a trusted read model for future generation. It is separate from both `LearningObject` and `SessionActivity`.

`ReviewContextResolutionResult` represents either:

- `resolved` with a `ReviewContext`; or
- `unavailable`, `invalid`, or `unsupported` with an explicit reason.

Unresolved results fail closed. They do not fabricate source text, translations, romanizations, learning object associations, audio URLs, or expected responses.

## Learning Object Resolution

A review candidate identifies a concept and review mode, not a learning object. 10E-1 therefore uses a deterministic source-context policy for choosing a learning object for that concept.

Eligible learning objects must:

- belong to the selected concept
- have a supported extraction status: `verified`, `candidate`, or `needs_review`
- include non-empty `evidence_text`
- include valid `start_ms` and `end_ms`
- link to a transcript segment and transcript whose video and language match the learning object and concept

The deterministic sort is:

```text
extraction_status rank
learning_value_score DESC
ai_confidence DESC
difficulty_score DESC
occurrence_index ASC
transcript_segment_id ASC
learning_object_id ASC
```

This is a stable source-context policy, not a personalized pedagogical scoring policy.

## Security

`CurrentUser.id` is authoritative. Clients cannot submit selected candidates, learning object IDs, transcript segment IDs, source text, translation, romanization, language, score, mastery, relevance, or skill state.

The context endpoint accepts only path identifiers for the candidate being inspected:

```text
GET /api/v1/v3/learner/me/review-candidates/{concept_id}/{review_mode}/context
```

Ownership is enforced by resolving selected candidates for the authenticated user and by rejecting a direct `SelectedReviewCandidate` whose candidate identity does not belong to `CurrentUser.id`.

## Review Mode Support

10E-1 can resolve text/source context for:

- `concept_to_meaning`
- `meaning_to_concept`
- `text_to_meaning`
- `production_prompt`

`audio_to_text` is explicitly unsupported in this round because the current schema does not expose a trusted audio asset reference for transcript segments. Other modes fail closed as unsupported.

## Audit Answers

The current schema is sufficient for a deterministic source-grounded context read model, using `LearningObject`, `TranscriptSegment`, and `VideoTranscript`.

The schema is not sufficient for a principled audio review context because no trusted segment-level audio URL or media asset reference is available.

The schema is not yet sufficient for an outcome-calibrated or personalized learning-object choice. The v1 policy uses available source-quality signals, not historical learner performance.

## Relationship To Prior Rounds

5G-10D remains the authority for selecting review candidates. 10E-1 consumes selected candidates and does not alter membership, rank, score, or selection reason.

5G-10C remains the scoring authority. 10E-1 does not duplicate mastery-gap, skill-gap, relevance, learning-value, difficulty-fit, or overdue calculations.

4D-4 remains the learner relevance authority. 10E-1 may read `LearningObject` fields created by earlier ingestion/enrichment, but it does not recalculate relevance.

5G-9A through 5G-9C remain the review-state and FSRS transition boundary. 10E-1 performs no scheduling mutation.

## Future Work

Future rounds may add:

- persisted review-session assembly
- review activity generation from resolved context
- trusted audio segment references
- review-mode-specific context policies
- explicit idempotency for review session materialization
- improved source selection using calibrated learner outcomes
- mobile review delivery

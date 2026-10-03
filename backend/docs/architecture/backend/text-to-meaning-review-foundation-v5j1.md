# 5J-1 Text-to-Meaning Review Foundation

## Decision

`text_to_meaning` means target-focused contextual translation. It asks whether the learner understands the selected Concept/sense in the selected LearningObject occurrence; it is not a general whole-sentence translation score.

Review materialization remains disabled until 5J-2. `ReviewMode.TEXT_TO_MEANING -> ActivityType.TRANSLATION` stays mapped, but `TRANSLATION` is deliberately absent from `EXECUTABLE_REVIEW_MAPPINGS`.

## Trusted authority and generation

The deterministic generation chain is:

```text
authenticated learner
-> LearningSession.learning_language
-> F2 UserLanguagePreference.support_language
-> SessionActivity Concept/LearningObject identity
-> LearningObject.evidence_text target span
-> TranscriptSegment source context
-> support-language-matched LearningObject enrichment
-> TRANSLATION payload
```

`LearningObject.evidence_text` is canonical because knowledge resolution stores the extracted candidate surface form there. It must be grounded in the selected `TranscriptSegment.text`. The full segment is learner-visible context; the evidence text is the highlighted target.

Generation uses no LLM. Missing support language, mismatched occurrence, or missing/mismatched contextual enrichment fails closed. A segment translation in the support language is optional rubric evidence and is never an exact-match answer.

## Payload separation

The persisted learner prompt contains instruction, source text, target text, response language, and source provenance. The hidden `expected_response_payload.semantic_target` is a versioned structured rubric containing the selected Concept, LearningObject, TranscriptSegment, target text, contextual meaning, and trusted languages.

The execution DTO exposes only:

```json
{
  "instruction": "Translate the highlighted expression as it is used here.",
  "source_text": "I kept putting it off.",
  "target_text": "putting it off",
  "response_language": "vi"
}
```

It never exposes the contextual meaning, reference translation, semantic target, expected-response payload, model instructions, or review identity. Generation, validation, and persistence proof endpoints continue to return metadata-only learner DTOs.

## Attempt and assessment

The learner submits exactly `{"text": "..."}`. `response_language`, semantic authority, Concept fields, scores, confidence, and review fields are rejected. Translation text is limited to 1,000 Unicode code points to bound assessment cost, latency, and prompt exposure.

The existing semantic assessor remains the only assessor. Its v2 prompt:

- treats learner text as delimited untrusted data;
- requires the server-owned support language;
- grades the selected Concept/sense in its occurrence;
- accepts meaning-preserving paraphrases;
- does not let unrelated minor grammar dominate;
- rejects plausible text expressing the wrong sense; and
- fails closed on malformed structured output or answer leakage.

The canonical persisted feedback key is `feedback["assessment"]`; ReviewUpdatePolicy consumes the same key. Confidence below `0.7` and `uncertain` produce no evidence and no downstream state update. High-confidence partial scores remain comprehension evidence, but the existing binary FSRS policy makes no review update for a score other than `0` or `1`.

Semantic provider calls retain bounded retry. An Attempt with no Assessment can be assessed again after provider failure. Once an Assessment exists, attempt-level uniqueness/reuse selects the authoritative row and the existing atomic application recovery owns downstream retry. Concurrent provider calls can still produce nondeterministic inference before that uniqueness boundary; 5J-1 does not add an inference cache.

## Future enabled chain

```text
ReviewState(text_to_meaning)
-> trusted F2 language profile
-> Concept-specific ReviewContext
-> deterministic target-focused TRANSLATION
-> learner text in support_language
-> semantic assessment
-> comprehension evidence
-> reading skill
-> binary/uncertain ReviewUpdatePolicy
-> existing atomic assessment application and FSRS adapter
```

There is no database migration, translation-specific table, new transaction path, mastery formula, or FSRS grade in 5J-1.

## Deferred to 5J-2

5J-2 may make the mapping executable after a focused production-readiness review. It must explicitly add `TEXT_TO_MEANING -> TRANSLATION` to review materialization and add the frontend renderer; neither is part of this foundation.

# Production Prompt Foundation — 5K-1

Status: foundation implemented; review enablement deferred.

> **PRODUCTION_PROMPT REVIEW ENABLEMENT DEFERRED TO 5K-2**

## Pedagogical claim

`SENTENCE_BUILD` measures whether the learner independently produces the selected Concept and sense in a sentence. It is not free writing, whole-sentence translation, copying, cloze reconstruction, or a general grammar examination. A positive result requires actual realization of the target Concept expression; a meaning-equivalent paraphrase that omits the Concept is not production evidence for that Concept.

## Language authority

The authenticated learner's F2 language profile is server authority:

- `learning_language` is the required response language.
- `support_language` supplies the localized meaning hint and may select deterministic instruction copy.
- The client cannot submit either language as authority.
- Missing profile data or a missing support-language contextual meaning fails generation closed.

For the current `en`/`vi` path the deterministic instruction is Vietnamese. English is the deterministic fallback instruction for support languages without localized application copy; the meaning hint remains required in the trusted support language.

## Canonical production target

`Concept.canonical_text` is the reusable learner-facing target expression. `LearningObject.evidence_text` is the occurrence-specific form used only for trusted grounding. The source transcript must contain that occurrence, but the learner sees the canonical expression rather than the original source sentence.

No LLM invents or normalizes the canonical form. If `Concept.canonical_text`, occurrence grounding, or the support-language contextual meaning is unavailable, generation fails closed.

## Copying policy

The complete `TranscriptSegment.text` is stored only in the hidden production rubric. It is absent from `SentenceBuildExecution`. Exact reproduction of the hidden source occurrence is explicitly not independent production and must not receive positive evidence. V1 does not add similarity or plagiarism infrastructure.

## Deterministic generation

Generation is deterministic and produces:

```text
instruction
target_expression
meaning_hint
response_language
```

The internal persisted activity additionally carries trusted source identity and a versioned `ProductionSemanticTarget`. Generation uses no LLM.

## Hidden production rubric

`production-semantic-target-v1` binds:

- Concept, LearningObject, and TranscriptSegment identities;
- Concept type and canonical target expression;
- occurrence-specific surface text and selected contextual meaning;
- learning and support languages;
- hidden source occurrence;
- independent-production and exact-copy policies.

The rubric is validated again at validation, persistence, execution-integrity, and semantic-assessment boundaries.

## Semantic assessment

The existing `SemanticAssessmentService`, provider adapter, canonical `LLMSemanticAssessment` schema, retry policy, leakage checks, and semantic evidence policy are reused. `semantic-assessment-v4-production` adds production-specific instructions:

- require actual target-Concept production in the intended sense;
- accept legitimate morphology, inflection, and separable syntax;
- reject missing-target paraphrases and wrong-sense use;
- require the trusted learning language;
- tolerate minor unrelated grammar defects;
- reject exact source copying as independent evidence;
- treat learner prompt injection as untrusted data.

Provider output remains judgment-only and cannot supply identity, language authority, mastery, skill, or review state.

## Evidence and skill mapping

The established mappings are preserved:

```text
SENTENCE_BUILD -> MasteryDimension.PRODUCTION
production evidence from SENTENCE_BUILD -> SkillType.GRAMMAR
```

No `writing` skill is introduced. This decision follows the existing `EvidenceSkillMapper` and prior semantic-mastery architecture.

## Confidence, partial, and review behavior

- Confidence below `0.7` produces no evidence.
- `uncertain` produces no evidence.
- High-confidence score `1` produces production evidence and is compatible with future GOOD.
- High-confidence score `0` produces production evidence and is compatible with future AGAIN.
- High-confidence partial scores produce production evidence but no FSRS transition because binary review calibration is intentionally absent.

`ReviewUpdatePolicy` already maps `SENTENCE_BUILD` to `production_prompt`, but this is dormant because production review planning and materialization remain disabled.

## Persistence and attempt contract

Generic validated activity persistence, Attempt, Assessment, Evidence, mastery/skill aggregation, and atomic AssessmentApplication are reused. No table or migration is introduced.

The learner submits exactly:

```json
{"text": "..."}
```

Text is non-empty and limited to 1000 Unicode code points. Client authority fields are rejected.

## Future review mapping

The intended mapping remains:

```text
ReviewMode.PRODUCTION_PROMPT -> ActivityType.SENTENCE_BUILD
```

In 5K-1:

- `REVIEW_ACTIVITY_MAPPING_POLICY[production_prompt].supported` remains `false`;
- `SUPPORTED_GENERATION_ACTIVITY_TYPES` in review planning excludes `SENTENCE_BUILD`;
- `EXECUTABLE_REVIEW_MAPPINGS` excludes `production_prompt`;
- no review session can emit `SENTENCE_BUILD`.

5K-2 must explicitly enable and runtime-test that path.

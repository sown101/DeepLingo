# DeepLingo Backend Round 4C-3: LearningObject Enrichment

## Purpose

Round 4C-3 enriches an existing source-grounded `LearningObject` into a richer global learning opportunity. It starts after candidate extraction and concept resolution are complete.

Example:

- Source: "I kept putting it off for weeks."
- Concept: "put something off"
- LearningObject evidence: "putting it off"
- Enrichment contextual meaning: "to delay doing something"

The Concept is canonical knowledge. The LearningObject is contextual evidence. Enrichment is the interpretation of that evidence in context.

## Input

The enrichment input is an existing `learning_object_id` plus an explicit `target_language_code`. The service loads the persisted LearningObject and its related v3 rows. Clients cannot submit arbitrary concept IDs, transcript IDs, explanations, scores, or trusted enrichment fields.

## Output

`LearningObjectEnrichmentResult` is the domain contract. It includes:

- application-owned identifiers
- source and target language
- contextual meaning
- explanation
- reused translation when present
- difficulty estimate
- learning-value estimate
- confidence
- provider, model, prompt version
- created/reused/updated status

Raw database rows are not exposed as the contract.

## Context Construction

The context window is bounded:

- current transcript segment
- one previous segment when available
- one next segment when available
- source evidence from the LearningObject
- canonical Concept text and type
- existing translation when available
- up to three linked DictionaryEntry references

The service does not load the full transcript.

## Translation Priority

The service checks `v3.segment_translations` for the explicit target language before AI enrichment. If a translation exists, it is reused and passed to the provider as trusted context. If no translation exists, this round does not generate one and does not pretend an AI translation is authoritative.

## Dictionary Reference Priority

Linked v3 DictionaryEntry rows are reference context only. AI explanations are never converted into DictionaryEntry rows, and enrichment never creates dictionary data.

## AI Boundary

The domain service depends on `LearningObjectEnrichmentProvider`, not directly on OpenAI, Gemini, Anthropic, or an HTTP client. The OpenAI-compatible implementation lives in `app/services/ai/learning_object_enrichment.py`.

The model never controls:

- learning_object_id
- concept_id
- transcript_segment_id
- video_id
- occurrence_index

## Structured Output

The provider must return structured JSON matching:

- `contextual_meaning`
- `explanation`
- `difficulty.framework`
- `difficulty.level`
- `difficulty.score`
- `difficulty.confidence`
- `learning_value.score`
- `learning_value.confidence`
- `learning_value.rationale`
- `confidence`

The prompt version is `learning_object_enrichment_v1`.

## Validation

Postprocessing validates:

- non-empty concise contextual meaning and explanation
- score and confidence ranges of `0..1`
- supported difficulty frameworks and levels
- source-language compatibility for the difficulty framework
- existing application/database identity

Malformed or invalid output fails closed before persistence.

## Difficulty

Difficulty is an estimate. Supported frameworks are language-aware:

- CEFR: en, fr, de, es, it, pt
- HSK: zh
- JLPT: ja
- TOPIK: ko

If the Concept already has `difficulty_level` or `difficulty_score`, that authoritative Concept data takes priority over the AI estimate. The existing schema has only `difficulty_score` as a top-level LearningObject field, so framework, level, confidence, and provenance are stored in `raw_ai_diagnostics.enrichment.difficulty`.

## Learning Value

Learning value is global usefulness of this LearningObject as a learning opportunity. It is normalized to `0..1` and is not mastery, review priority, or learner relevance. This round does not inspect `concept_mastery`, `learner_skill_states`, or `review_states`.

## Provenance

AI provenance is stored under `raw_ai_diagnostics.enrichment`:

- provider
- model
- prompt_version
- generated_at
- confidence
- difficulty provenance
- translation source
- dictionary entry IDs

The top-level `ai_confidence`, `difficulty_score`, and `learning_value_score` fields are also updated from validated enrichment values.

## Idempotency

Enrichment is represented on the existing LearningObject row, so there is no duplicate enrichment table to create. If `raw_ai_diagnostics.enrichment.target_language_code` matches the requested target language, the service reuses it by default and does not call the provider again.

## Re-Enrichment

`force=true` explicitly re-enriches and overwrites the same LearningObject enrichment metadata. The current schema cannot version multiple enrichment attempts, so silent overwrite is avoided and default behavior is reuse.

## Security

The proof endpoint is:

`POST /api/v1/v3/learning-objects/{learning_object_id}/enrich`

It requires a content-ingestion-authorized Supabase JWT and uses the server-side service-role client. The request body allows only `target_language_code` and `force`.

No bearer token, API key, service-role key, or raw credential is logged.

## Global Vs User-Specific Data

LearningObject enrichment is global content knowledge. It is not user-owned, learner-personalized, or mastery-aware. Learner-specific ranking belongs to Round 4D.

## Failure Behavior

The service fails closed for:

- missing LearningObject
- missing Concept
- missing TranscriptSegment
- missing VideoTranscript
- provider failures
- malformed provider output
- empty explanation
- invalid score or confidence
- unsupported difficulty framework
- difficulty framework incompatible with source language

Invalid enrichment is not persisted.

## Tests

`test/test_v3_learning_object_enrichment.py` covers:

- existing and missing LearningObject handling
- missing related rows
- translation reuse and no translation generation
- bounded prompt context
- dictionary reference context
- structured output validation
- difficulty framework, level, and language checks
- authoritative Concept difficulty priority
- all required concept types
- idempotent reuse
- explicit force re-enrichment
- provider failure fail-closed behavior
- endpoint authorization
- request-body injection rejection

## Limitations

- No migration was added, so contextual meaning and explanation live inside `raw_ai_diagnostics.enrichment`.
- The current schema cannot store multiple enrichment versions.
- AI translation generation is intentionally not implemented for this pathway.
- Enrichment updates are a single LearningObject row update after all validation; there is no multi-write transaction need in this round.

## Round 4D Boundary

Round 4D can introduce learner model, concept mastery, learner relevance, and learning value combined with learner need. This round stops at global enriched LearningObjects ready for learner-specific ranking.


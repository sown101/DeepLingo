# DeepLingo AI Candidate Extraction v4C-1

Round 4C-1 introduces a safe AI candidate extraction foundation. It produces in-memory, source-grounded candidate objects only. It does not create dictionary entries, concepts, learning objects, flashcards, learner state, or database rows.

## Existing AI Architecture

- `app/services/ai/grammar_analyzer.py` is the current core OpenAI-compatible Gemini analysis service.
- `GrammarAnalyzer` owns prompts, provider calls, JSON parsing, fallback behavior, translation, sentence analysis, batch analysis, grammar-error detection, and grammar-rule explanation.
- `GrammarAnalyzer` reads legacy `public.language_config` for romanization configuration.
- `app/services/ai/nlp/gemini_service.py` is another OpenAI-compatible wrapper for explain mode, word definitions, grammar rule explanation, and custom AI query.
- Existing AI prompts request vocabulary, grammar notes, difficulty, translations, sentence structure, and explanations.
- Existing AI code is coupled to legacy subtitle structures and sometimes feeds legacy `public.subtitles` mutation through services/workers.
- `app/features/subtitles/service.py` can update legacy `subtitles` with AI vocabulary and grammar notes.
- `app/workers/video_processor.py` has legacy AI translation and AI enrichment tasks that still read/write legacy content tables.

This round does not rewrite those legacy AI flows. It adds a narrow candidate extraction boundary for the v3 architecture.

## New Extraction Architecture

The new flow is:

`v3.transcript_segments -> V3CandidateExtractionService -> CandidateExtractionService -> LLMProvider -> Pydantic validation -> grounding -> normalization -> deduplication -> CandidateExtractionResult`

No persistence occurs after candidate validation.

## Candidate Definition

A candidate is an AI-suggested potentially learnable linguistic unit extracted from a transcript segment.

Example input:

`I kept putting it off for weeks.`

Example output:

- `surface_form`: `putting it off`
- `normalized_form`: `put something off`
- `candidate_type`: `PHRASAL_VERB`
- `confidence`: `0.91`
- `source_segment_id`: application-controlled v3 transcript segment id

This is still not a Concept. Concept resolution belongs to Round 4C-2.

## Candidate Types

The application enum is:

- `WORD`
- `PHRASE`
- `COLLOCATION`
- `PHRASAL_VERB`
- `IDIOM`
- `GRAMMAR_PATTERN`
- `OTHER`

Unknown model-produced candidate types are rejected by Pydantic validation.

## Domain Schema

`app/domain/models/extraction.py` defines:

- `Candidate`
- `CandidateType`
- `CandidateExtractionResult`
- `CandidateExtractionRequest`
- `LLMCandidate`
- `LLMCandidateResponse`

`LLMCandidate` intentionally has no trusted `source_segment_id`. The application attaches the canonical v3 segment id after validation.

## Provider Abstraction

`app/services/ai/providers.py` defines:

- `LLMProvider`
- `LLMProviderError`
- `OpenAICompatibleLLMProvider`

The provider owns model calls and credentials. The extraction service owns prompt construction, validation, normalization, deduplication, and failure semantics.

Configuration:

- `AI_EXTRACTION_MODEL`
- `AI_MODEL_NAME`
- `AI_BASE_URL`
- `GEMINI_API_KEY`
- `AI_EXTRACTION_MAX_CANDIDATES_PER_SEGMENT`
- `AI_EXTRACTION_MAX_RETRIES`

Keys remain server-side and are not serialized in extraction results.

## Prompt Design

`app/services/ai/prompts.py` defines prompt version:

`candidate_extraction_v1`

The prompt instructs the model to:

- extract useful language-learning candidates
- preserve source wording
- avoid trivial function words and meaningless fragments
- avoid invented examples
- avoid paraphrased evidence
- avoid dictionary definitions
- avoid concepts and learning objects
- avoid learner relevance, mastery, review, difficulty, and learning-value scoring
- return JSON only

It includes the required principle:

`The transcript is evidence. Extract from it; do not rewrite it.`

## Structured Output

The provider asks for JSON object output and validates with `LLMCandidateResponse`. If a provider does not support structured output strongly enough, malformed JSON or schema-invalid responses fail closed after bounded retries.

## Validation Rules

The application enforces:

- valid enum candidate type
- non-empty `surface_form`
- non-empty `normalized_form`
- `confidence` in `[0, 1]`
- candidate count not greater than `AI_EXTRACTION_MAX_CANDIDATES_PER_SEGMENT`
- `surface_form` grounded in the target source segment
- application-controlled `source_segment_id`

Malformed output cannot enter the domain candidate layer.

## Grounding Rules

Grounding uses deterministic Unicode, case, and whitespace normalization. `surface_form` must appear in the target segment under those safe mechanical normalization rules.

Neighboring context can be passed to the prompt, but candidates from neighboring context are rejected unless grounded in the target segment.

## Normalization Rules

The application only performs safe mechanical normalization:

- Unicode NFC normalization
- trim whitespace
- collapse repeated whitespace
- remove accidental surrounding quotes

The application does not lemmatize, paraphrase, or convert candidates into canonical concepts.

## Deduplication Rules

Within one extraction result, candidates are deduplicated by:

`normalized_form.casefold() + candidate_type`

Occurrences are not globally deduplicated across transcript segments. The same expression in two different segments remains two separate candidate occurrences.

## Retry Behavior

Retries are bounded by `AI_EXTRACTION_MAX_RETRIES`. Provider errors and malformed structured output may retry. Semantic validation failure fails closed rather than forcing acceptance.

## Failure Semantics

Extraction failure returns a typed `CandidateExtractionResult` with:

- empty `candidates`
- `errors`
- `failed_closed = true`

The source transcript text is preserved. No partial learning data is written.

## API Endpoint

An optional protected proof endpoint exists:

`POST /api/v1/v3/extraction/candidates`

It:

- requires Supabase JWT auth
- requires trusted content-ingestion/extraction authorization
- accepts a v3 `transcript_segment_id`
- loads canonical `v3.transcript_segments`
- loads transcript language from `v3.video_transcripts`
- returns validated in-memory candidates
- performs no persistence

## Security

- Provider credentials are not returned.
- Authorization headers and API keys are not logged.
- The new extraction code does not read legacy `public.subtitles`, `public.videos`, `public.language_config`, `public.vocabulary_master`, `public.saved_words`, or `public.flashcards`.
- Service-role access remains separated from user auth.
- No PostgreSQL writes occur in candidate extraction.

## Testing

`backend/test/test_v3_candidate_extraction.py` covers:

- valid structured candidate parsing
- invalid candidate type rejection
- empty surface/normalized forms
- confidence bounds
- source grounding pass/fail
- case and whitespace normalization
- deterministic deduplication
- preserving occurrences across different segments
- candidate count limit
- invalid JSON/provider failure
- timeout/rate-limit style provider failure
- retry success and retry exhaustion
- transcript text preservation
- application-controlled `source_segment_id`
- context cannot silently become source evidence
- v3 adapter read-only behavior
- API authentication and authorization
- no credential leakage in API response

No real Gemini/OpenAI credentials are required for tests.

## Not Implemented In This Round

- DictionaryEntry creation
- Concept creation
- Concept resolution
- LearningObject creation
- `concept_dictionary_links` writes
- learner relevance scoring
- learner mastery
- session planning
- exercises
- assessments
- FSRS
- flashcards
- gamification
- mobile changes
- Neo4j changes
- database migrations
- legacy public table changes
- transcript mutation

## Round 4C-2 Handoff

Round 4C-2 can consume `CandidateExtractionResult` and decide whether validated candidates become dictionary entries, concepts, and learning objects. That future round should own canonical concept normalization, deduplication across concepts, contextual occurrence handling, and persistence provenance.

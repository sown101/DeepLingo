# DeepLingo Backend Architecture - Round 5G-3

## Responsibility

Round 5G-3 adds LLM-backed activity generation for persisted planner activities that need authored exercise content:

- MCQ
- CLOZE

The pipeline remains:

```text
SessionActivity
-> trusted ActivityGenerationRequest
-> AIActivityGenerator
-> structured provider output
-> basic schema validation
-> GeneratedActivity
```

GeneratedActivity is returned as an in-memory/API result only. It is not persisted in this round.

## Non-Responsibilities

Round 5G-3 does not perform generated payload persistence, SessionActivity mutation, attempts, assessments, mastery updates, skill updates, FSRS/review state work, learner relevance recalculation, candidate scoring, planner changes, mobile work, Neo4j work, or legacy public-schema changes.

Round 5G-4 owns deeper activity validation such as semantic correctness, source alignment quality, distractor quality, and language consistency. Round 5G-5 owns generated payload persistence.

## Generator Boundary

The activity generation hierarchy is:

```text
ActivityGenerator
├── DeterministicActivityGenerator
├── AIActivityGenerator
└── CompositeActivityGenerator
```

WATCH, NOTICE, and DICTATION remain deterministic. DICTATION does not use the LLM. MCQ and CLOZE are routed to AIActivityGenerator by the composite generator in the protected learner API dependency.

Domain code depends on a minimal provider abstraction and never imports provider SDKs or provider-specific response objects.

## Provider Abstraction

The existing LLM provider boundary now accepts a requested Pydantic response model:

```text
generate_structured(prompt, response_model, system_prompt, temperature, max_tokens)
```

Provider-specific implementation remains under `app/services/ai`. API keys and model names come from configuration. Tests use mocked providers and do not call external APIs.

## Prompt Versioning

Prompt construction lives in `app/services/ai/prompts.py`:

- MCQ prompt version: `mcq-v1`
- CLOZE prompt version: `cloze-v1`

Prompts are composed from system instruction, activity-specific rules, and trusted context. Chain-of-thought is not requested, stored, or returned.

## MCQ Behavior

MCQ generation expects one structured output with:

- one question
- exactly four options
- one zero-based proposed `correct_option`
- concise explanation
- source span

5G-3 structurally validates the output only. The LLM may propose the correct option, but the application does not claim semantic correctness until future 5G-4 validation exists.

The generated expected-response payload is compatible with the existing MCQ evidence policy:

```json
{
  "correct_option": 0,
  "correct_option_text": "..."
}
```

## CLOZE Behavior

CLOZE generation expects:

- original source text
- cloze text containing a blank marker
- exact removed target span
- expected answer
- optional concise explanation
- source span

5G-3 performs only basic traceability checks: the original text must be traceable to trusted source text, the target span must be traceable to the original text, and the expected answer must match the target span after simple whitespace/case normalization.

The generated expected-response payload is compatible with the existing CLOZE evidence policy:

```json
{
  "answer": "...",
  "target_span": "..."
}
```

## Trust And Security

CurrentUser.id remains authoritative. Ownership is checked through:

```text
CurrentUser.id
-> LearningSession.user_id
-> SessionActivity.session_id
```

All source identifiers and source content are resolved server-side from SessionActivity, LearningObject, Concept, TranscriptSegment, Transcript, trusted translations, and trusted romanizations. The LLM never controls authoritative user, session activity, learning object, concept, transcript segment, language, score, mastery, relevance, timestamps, or evidence policy values.

Any conflicting identifiers returned by a provider are ignored because the structured activity output does not accept source IDs as authoritative fields.

## Provenance

GeneratedActivity provenance records:

- generation strategy
- generation version
- provider
- model
- prompt version
- source LearningObject
- source Concept
- source TranscriptSegment
- source video
- language
- evidence policy snapshot

This provenance is diagnostic. It is not persisted in 5G-3.

## Retry And Failure

AIActivityGenerator uses bounded retry, defaulting to two retries. It retries provider/schema/basic-generation failures only within that bound. Repeated failure returns a `generation_failed` result with concise diagnostics and no generated payload.

It does not fall back to another generator, deterministic hacks, or fabricated content.

## Persistence

Round 5G-3 performs no database writes and creates no migrations. GeneratedActivity remains separate from persisted SessionActivity.

## Future Work

5G-4 should add deeper validation of LLM output: semantic answer correctness, language consistency, distractor quality, source alignment, and policy-aware validation outcomes.

5G-5 should add generated payload persistence with explicit idempotency and transaction semantics if the schema supports them.

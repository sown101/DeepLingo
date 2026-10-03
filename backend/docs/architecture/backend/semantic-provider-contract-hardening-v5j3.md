# 5J-3 Semantic Provider Contract Hardening

> Historical test record. Its OpenCode runtime configuration is superseded by
> [the current provider policy](semantic-provider-environment-policy-v5l2.md);
> OpenCode is now a coding agent only, not a DeepLingo runtime provider.

## Status

The configured real provider now passes the canonical semantic assessment contract for controlled correct, incorrect, and prompt-injection TRANSLATION responses.

No database migration or learner-facing contract change was required.

## Root cause

DeepLingo uses the OpenAI Python SDK against Google's Gemini OpenAI-compatible endpoint. The previous adapter called `chat.completions.create` with:

```json
{"response_format":{"type":"json_object"}}
```

That requested syntactically valid JSON but did not transmit `LLMSemanticAssessment` as a JSON schema. The model was therefore guided only by prompt text. Live retries produced a mixture of schema parsing failures and a canonical result rejected by leakage validation after it repeated the hidden contextual meaning.

A sanitized diagnostic request confirmed that the response body was an unfenced JSON object with the five expected top-level fields when the provider happened to comply. This established that envelope parsing and Markdown fences were not the underlying issue; missing schema enforcement made compliance stochastic.

## Provider transport contract

The adapter now calls the OpenAI-compatible structured parse API:

```text
client.beta.chat.completions.parse
response_format = canonical Pydantic response model
```

For semantic assessment, the transmitted schema is `LLMSemanticAssessment`. This uses Gemini's documented OpenAI-compatible JSON-schema structured output rather than native Gemini SDK transport.

Provider output may contain only:

```text
verdict: correct | partially_correct | incorrect | uncertain
score: number in [0, 1]
confidence: number in [0, 1]
rationale: concise non-empty string
evidence_alignment: concise non-empty string
```

Pydantic remains configured with `extra="forbid"`; authority-like additions therefore fail at the provider boundary before semantic evidence evaluation.

## Prompt and leakage alignment

The prompt version is now `semantic-assessment-v3`. The v2 prompt prohibited verbatim reference-answer disclosure, but did not explicitly prohibit repeating the structured contextual meaning. The leakage validator did prohibit that repetition. V3 aligns both sides and the JSON-schema field descriptions require abstract rationale/alignment language without quoting learner or trusted task text.

Leakage validation remains enabled and unchanged in strictness. The live positive failure was a real disclosure of the hidden contextual meaning, not a false positive.

## Failure classification and retry behavior

Safe diagnostics classify failures as:

- provider configuration
- transport failure
- refusal
- empty structured response
- provider schema violation
- provider incompatibility
- semantic schema violation
- leakage violation
- other semantic validation failure

Logs include only category, provider/model identifiers, activity type, response-model name, and prompt version. They exclude prompts, responses, rubrics, credentials, JWTs, and learner text.

The OpenAI SDK has internal retries disabled for this adapter. `SemanticAssessmentService` remains the single bounded retry owner. Each request has a configurable timeout, defaulting to 30 seconds and validated to `0 < timeout <= 120`. Deterministic configuration or structured-output incompatibility fails after one attempt; malformed results and temporary transport errors retain bounded semantic-service retries.

Configuration contract:

```text
AI_PROVIDER=gemini
AI_PROVIDER_MODE=openai_compatible
AI_STRUCTURED_OUTPUT_MODE=json_schema
AI_PROVIDER_TIMEOUT_SECONDS=30
AI_PROVIDER_SESSION_ID=<optional stable opaque provider-client id>
AI_BASE_URL=<Gemini OpenAI-compatible base URL>
AI_API_KEY=<generic OpenAI-compatible provider secret, optional>
GEMINI_API_KEY=<configured secret>
AI_SEMANTIC_ASSESSMENT_MODEL=<optional semantic model override>
```

Provider selection remains transport configuration rather than a second
semantic subsystem. `AI_PROVIDER=gemini` preserves the legacy
`GEMINI_API_KEY` fallback. Other OpenAI-compatible providers use the generic
`AI_API_KEY`, `AI_BASE_URL`, and model settings. `AI_PROVIDER=opencode_go`
also supplies OpenCode Go's required stable-per-client `x-opencode-session`
header and a DeepLingo user agent; SDK retries remain disabled. The session
header uses `AI_PROVIDER_SESSION_ID` when configured, otherwise a process-stable
opaque UUID. It must never be derived from a learner, email, JWT, review
session, or Supabase identity.

Missing credentials remain compatible with network-free local unit tests. Constructing the real provider without complete runtime configuration fails closed with a categorized configuration error.

## Live validation

The opt-in test module `test_live_semantic_provider.py` is skipped during normal regression. Run it explicitly with:

```powershell
$env:RUN_LIVE_SEMANTIC_PROVIDER='1'
python -m pytest -q test/test_live_semantic_provider.py
```

The controlled fixture uses no production learner data and in-memory repositories. It verifies:

- correct Vietnamese meaning -> canonical result, persisted in-memory Assessment, accepted comprehension evidence
- wrong river-bank meaning -> canonical incorrect result and rejected-score evidence
- prompt injection -> canonical incorrect result without authority override

This reaches the complete `SemanticAssessmentService` boundary. It does not write Supabase learner state or exercise the assessment-application RPC.

## Remaining debt

Two concurrent semantic calls may still race before Assessment uniqueness chooses the authoritative result. This round does not add inference locking, caching, background work, or provider-response persistence.

# AI provider environment policy

## Status

DeepLingo fails configuration before application startup when a release
environment is paired with a development-only or incomplete runtime provider.
OpenCode is a coding agent only; it is not a DeepLingo runtime provider.
Semantic grading, grounding, leakage validation, and learner-facing responses
remain independent of provider selection.

`ENVIRONMENT` is the single authoritative environment setting. No parallel
`APP_ENV` setting is introduced.

## Environment matrix

| Environment | OpenRouter free model | Fake provider | Explicit funded production-eligible provider |
|---|---:|---:|---:|
| `test` | Optional | Allowed | Optional |
| `development` | Allowed | Forbidden | Allowed |
| `staging` | Forbidden | Forbidden | Required |
| `production` | Forbidden | Forbidden | Required |

The fake provider is test-only. An OpenRouter model with a `:free` suffix or
the `openrouter/free` router is intrinsically `development_only`, including
when configured as an extraction, activity-generation, or semantic override.
An operator cannot promote a free model to production eligibility by changing
the deployment-class setting. OpenRouter itself is not development-only: a
funded explicit model may be used in staging/production after separate live
qualification and explicit `production_eligible` configuration. This policy
does not select or certify a production model.

Gemini is not hard-coded as the production provider. `gemini` or `custom` may
be used in staging/production only when the deployment explicitly classifies
the configured provider as `production_eligible` and supplies the complete
transport contract.

## Development policy

Development may explicitly select an OpenRouter model:

```text
ENVIRONMENT=development
AI_PROVIDER=openrouter
AI_PROVIDER_MODE=openai_compatible
AI_STRUCTURED_OUTPUT_MODE=json_schema
AI_BASE_URL=https://openrouter.ai/api/v1
AI_API_KEY=<secret supplied outside source control>
AI_MODEL_NAME=<explicit model slug ending :free>
AI_PROVIDER_TIMEOUT_SECONDS=30
```

The free model's development-only status is intrinsic. `openrouter/free` may
be used for disposable exploration, but never as the model claimed to pass a
canonical DeepLingo live gate: qualification requires one attributable model
slug. The OpenRouter API key, official HTTPS base URL, and model must all be
explicitly configured. Do not commit `.env` or set provider keys in Flutter.
Free-tier quota, availability, latency, and model availability can change;
none is a production-capacity guarantee.

The development qualification for explicit
`nex-agi/nex-n2.5-mini:free`, including strict-schema, extraction,
enrichment, semantic, leakage, and real-broker gates, is recorded in
[OpenRouter development qualification](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/openrouter-development-qualification-v6a6.md).
That result does not certify a production provider.

## Test policy

Normal `pytest` remains network-independent. Tests inject fake implementations
through `LLMProvider`; `AI_PROVIDER=fake` is also accepted only when
`ENVIRONMENT=test`. No live provider credential is required for the normal
suite. Live provider tests remain opt-in.

## Staging and production policy

Staging and production use the same fail-closed provider eligibility policy.
Configuration construction requires:

- an explicitly supplied `AI_PROVIDER`;
- `AI_PROVIDER_DEPLOYMENT_CLASS=production_eligible`;
- a provider-appropriate API key;
- an explicitly supplied valid HTTP(S) `AI_BASE_URL`;
- an explicitly supplied semantic/model setting;
- `AI_PROVIDER_MODE=openai_compatible`;
- `AI_STRUCTURED_OUTPUT_MODE=json_schema`;
- `0 < AI_PROVIDER_TIMEOUT_SECONDS <= 120`.

For `gemini`, the generic `AI_API_KEY` or legacy `GEMINI_API_KEY` is accepted.
OpenRouter and other production-eligible providers require `AI_API_KEY`; an
unrelated Gemini secret cannot satisfy their configuration. A release
configuration also rejects any `:free` model override or `openrouter/free`.

### Vertex AI with Application Default Credentials (added 2026-10-04)

`AI_PROVIDER=vertex` serves organizations whose policy disallows API keys. It
authenticates only with Google Application Default Credentials (ADC); it
replaces the API-key and `AI_BASE_URL` requirements above with:

- a valid `VERTEX_PROJECT_ID` and `VERTEX_LOCATION` (`global` or a region);
- an empty `AI_API_KEY` and no `AI_BASE_URL`, because the backend derives the
  Vertex OpenAI-compatible endpoint from project and location;
- an explicitly supplied `AI_MODEL_NAME` in Vertex form, such as `google/<model>`.

The adapter loads ADC once per process, refreshes short-lived access tokens
before requests and adds the quota-project header for user credentials. Missing
or unrefreshable credentials fail closed as `provider_configuration` before a
request is sent; they are never learner evidence. Local development uses
`gcloud auth application-default login`; hosted deployment should attach a
service account rather than distribute a key file. Release environments still
require `AI_PROVIDER_DEPLOYMENT_CLASS=production_eligible`, and each Vertex
model still needs its own workload qualification. This configuration path is
unit-tested with injected credentials; it is not yet live-qualified.

Missing or invalid release configuration raises a safe Pydantic configuration
error while importing application settings. Errors name only the invalid field
or policy and never include keys, tokens, prompts, or learner data.

## Provider boundary

The architecture remains:

```text
Settings
  -> OpenAICompatibleLLMProvider (LLMProvider)
  -> SemanticAssessmentService
```

A second documented exception: the realtime voice companion ([ADR-022](adr/022-realtime-voice-companion.md)) uses
a learning-owned Gemini Live adapter on Vertex AI (bidirectional WebSocket, ADC only), off by default,
refused outside development and test, and limited to listed learners.

One documented exception to this single path: content transcription
([ADR-016](adr/016-gemini-youtube-transcription-source.md)) uses a content-owned
native Gemini adapter because the OpenAI-compatible endpoint cannot carry a YouTube
URL. It is configured only in backend settings (`CONTENT_TRANSCRIPT_SOURCE`,
`AI_TRANSCRIPTION_MODEL`), is refused in staging/production until qualified, and
produces content, never learner state. Both paths log billed token counts only
(`llm_usage`, `gemini_transcription_usage`, `gemini_language_detection_usage`).

Provider construction remains in backend dependency wiring. Activity and
domain services depend only on `LLMProvider`; no activity selects a provider,
model, key, or base URL. API request models expose no per-request provider
override.

There is no application-level automatic fallback. A Gemini quota/429,
OpenRouter failure, timeout, or schema failure remains a categorized provider
failure; it does not switch providers. The OpenAI-compatible adapter requests
strict Pydantic/JSON-Schema output and, for OpenRouter, requires routing only
to endpoints supporting the supplied parameters. [OpenRouter documents that
structured-output support is endpoint-specific](https://openrouter.ai/docs/guides/features/structured-outputs),
so metadata alone does not qualify a model. Local schema, grounding, and
leakage checks remain authoritative even after a structured response.

## Runtime transport identity

OpenCode-specific session headers and credential loading were removed. No
learner identity, JWT, attempt ID, Concept ID, or review/session authority is
sent in provider-routing headers. Optional OpenRouter attribution headers are
not configured. The provider still receives only the bounded prompts needed
for candidate extraction, enrichment, activity generation, or semantic
assessment; it never controls database, mastery, ReviewState, or FSRS authority.

## Production provider gate

This round does not select a production provider. A future provider is eligible
only after it demonstrates:

- permitted general application/production use;
- stable funded quota and operational capacity;
- strict JSON Schema structured output;
- bounded transport timeout;
- canonical `LLMSemanticAssessment` parsing with extra fields forbidden;
- leakage validation and prompt-injection resistance;
- positive and negative live semantic contract passes;
- prompt-injection live contract pass.

Before a production deployment, release validation must prove:

```text
ENVIRONMENT=production
+ explicit production-eligible provider configuration
+ positive live semantic contract PASS
+ negative live semantic contract PASS
+ prompt-injection contract PASS
```

Provider selection, billing/quota setup, and those production live gates are a
future release-readiness decision. OpenCode is unsupported as a runtime
`AI_PROVIDER` in every environment.

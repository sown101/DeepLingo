# OpenRouter development qualification — 2026-09-24

## Scope and decision

OpenCode is a coding agent, not an application runtime provider. DeepLingo
selects `AI_PROVIDER=openrouter` explicitly and reuses
`OpenAICompatibleLLMProvider` behind `LLMProvider`. No automatic provider
fallback, OpenRouter-specific provider subclass, provider authority over
learner state, optional identity headers, or semantic-schema relaxation was
introduced. `AI_API_KEY` stays in the ignored backend `.env` or a secret
injection mechanism. The official HTTPS base URL is
`https://openrouter.ai/api/v1`.

OpenRouter advertises an OpenAI-compatible API and structured-output support,
but structured-output support is endpoint-specific. The adapter sends the
existing strict Pydantic schema and `provider.require_parameters=true` to
avoid a route that ignores required parameters. Local Pydantic validation,
source grounding, semantic leakage validation, and authority boundaries remain
decisive; provider metadata alone did not qualify a model.

## Candidate results

| Explicit free model | Strict schema | Extraction | Enrichment | Semantic + leakage | Decision |
|---|---|---|---|---|---|
| `nex-agi/nex-n2.5-pro:free` | Timed out at 30 s | Not run | Not run | Not run | Not qualified |
| `nex-agi/nex-n2.5-mini:free` | Passed, ~3.6 s | Two bounded, exact-source, sense-bearing candidates, ~4.1 s | Meaning, explanation, difficulty, learning value passed, ~3.2 s | Six live cases and guarded DB-backed smoke passed | Development model selected |

The selected mini model's first isolated strict-schema request completed in
~1.8 s. The six existing live semantic cases passed in 17.4 s total:
TRANSLATION and SENTENCE_BUILD each had positive, negative, and
prompt-injection results accepted by the unchanged contract. The guarded
DB-backed semantic smoke also passed positive and negative assessment
application with leakage validation and cleanup. No `leakage_violation`
occurred. Partial/uncertain live cases were not part of the current safe
live-gate fixtures and were not claimed; their schema and service behavior
remain covered by deterministic tests. Malformed/schema-failing extraction
behavior is covered by deterministic provider and extraction tests, not by
asking a live model to deliberately violate its schema.

No 429 was observed during the selected model's gates or broker-backed smoke.
This is a bounded development observation, not a capacity guarantee. Free
quota, availability, routing, and latency can change; the mini model is not
production-eligible. The provider adapter uses a bounded timeout, disables
transport retries, and normalizes authorization/configuration, rate-limit,
transport/5xx, incompatible-response, and schema failures without returning
raw provider responses to learners.

## Real broker-backed preparation

An authorized development Redis endpoint passed PING. A separate Celery
worker and separate FastAPI process handled a fresh authenticated import of
`https://www.youtube.com/watch?v=arj7oStGLkU`. The worker received the V3
content and learning-preparation tasks. One original transcript with 158
segments was persisted. The development smoke capped preparation at six
segments to bound free-tier usage; the normal configured default remains
twenty. The learner API reached learning `ready` with ten usable, enriched,
natural LearningObjects and ten trusted occurrences. A natural Concept
interaction returned HTTP 200 with contextual meaning and exact source
context. A read-back of the natural object's persisted enrichment confirmed
nonempty contextual meaning and explanation; the Concept service maps both
from that enrichment. Duplicate delivery returned `not_claimed` and preserved the object
count. Disposable learner state was cleaned; shared public content remains.

## Policy and debt

Free model usage, including `:free` model overrides or `openrouter/free`, is
intrinsically development-only. Staging and production require an explicit
funded `production_eligible` configuration and separate live qualification;
no production provider was selected here. OpenCode values are unsupported as
runtime `AI_PROVIDER`. The DB-to-broker transactional gap, stranded
`processing` recovery, free-tier capacity, and preparation for additional
support languages remain deferred. This development gate establishes 6A-6
as fully proven with debt, not production readiness.

References: [OpenRouter quickstart](https://openrouter.ai/docs/quickstart),
[structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs),
[free-model limits](https://openrouter.ai/pricing).

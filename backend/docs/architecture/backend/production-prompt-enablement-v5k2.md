# Production Prompt / SENTENCE_BUILD Enablement (5K-2)

> Historical enablement record. OpenCode transport details below are no longer
> runtime configuration; see [the current provider policy](semantic-provider-environment-policy-v5l2.md).

## Supported review matrix

| Review mode | Executable activity |
| --- | --- |
| `concept_to_meaning` | `MCQ` |
| `meaning_to_concept` | `CLOZE` |
| `audio_to_text` | `DICTATION` |
| `text_to_meaning` | `TRANSLATION` |
| `production_prompt` | `SENTENCE_BUILD` |

`shadowing_prompt` remains unsupported. No fallback or downgrade is permitted.

## Vertical slice

The standard review mapper and materializer now admit
`production_prompt -> SENTENCE_BUILD`. Reservation identity and explicit review
provenance are unchanged: user, Concept, review mode, ReviewState, and source
ReviewState version remain server authority. Generation reuses the deterministic
5K-1 production target; no LLM is used to generate the learner prompt.

Materialization still fails closed unless the selected Concept, canonical target
expression, LearningObject, grounded transcript occurrence, contextual meaning,
learning language, and support language are trusted and internally consistent.

Learner execution exposes only:

```text
instruction
target_expression
meaning_hint
response_language
```

The original source occurrence, hidden semantic target, reference usage,
expected response, rubric, provider prompt, and assessment authority do not
cross the execution boundary.

## Flutter integration

Flutter V2 decodes valid production execution into `SentenceBuildActivity` and
routes it through the existing `ReviewBloc`, review route, and
`ReviewActivityShell`. Malformed payloads become `UnknownActivity`. The renderer
uses the existing design system, emphasizes the target expression, displays the
server-provided meaning hint and learning language, and accepts a multiline
response. Local checks are structural only; Flutter does not grade target use,
grammar, meaning, or correctness.

The attempt body remains:

```json
{"raw_response":{"text":"learner sentence"}}
```

## Evidence and scheduling

The existing semantic path produces `production` evidence. The current broad
skill contribution remains `grammar`; no writing skill is introduced. Accepted
binary correct/incorrect results update the explicit `production_prompt`
ReviewState as `GOOD`/`AGAIN` and append at most one ReviewEvent. A
high-confidence partial result may update mastery and grammar skill state but
does not transition FSRS. Uncertain or low-confidence results create no evidence
and mutate no mastery, skill, ReviewState, or ReviewEvent state.

The production rubric accepts legitimate inflection and separable syntax and
does not automatically reject an otherwise valid target production for an
unrelated minor grammar error. It rejects missing target production, a different
sense of the same surface expression, copied source occurrence, and prompt
injection attempts.

## Provider selection

Semantic assessment continues to depend only on `LLMProvider`. Provider choice,
base URL, API key, model, timeout, and OpenCode-specific transport headers remain
configuration/adapter concerns. `x-opencode-session` is an application/provider
transport identity: it is a configured opaque value or a process-stable UUID,
never a learner or review-session identifier.

OpenCode Go with `glm-5.3-flash` has passed development validation against the
strict canonical semantic contract. It is not the preferred long-term provider
for general learner-assessment traffic. Broad production rollout should use a
funded OpenCode Zen/API account or another supported production-grade API
provider without changing semantic domain logic.

## Rollout and database

There is no database migration. Once this backend mapping is deployed, existing
due `production_prompt` ReviewStates can emit `SENTENCE_BUILD`; deploy it in
coordination with a Flutter build containing `SentenceBuildActivity`. Older
clients safely decode the type as unsupported but cannot complete that review,
so safe fallback is not a rollout strategy.

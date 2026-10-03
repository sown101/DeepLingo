# 5J-2 Text-to-Meaning Review Enablement

## Status

`text_to_meaning` is production-executable as the first semantic review mode:

| Review mode | Activity |
| --- | --- |
| `concept_to_meaning` | `MCQ` |
| `meaning_to_concept` | `CLOZE` |
| `audio_to_text` | `DICTATION` |
| `text_to_meaning` | `TRANSLATION` |

`production_prompt` and `shadowing_prompt` remain unsupported. No fallback or activity downgrade is allowed.

## Trusted context and materialization

The mapper owns static support interpretation. `ReviewContext` resolution and the existing generation/validation/persistence pipeline remain authoritative for the selected Concept, LearningObject, transcript occurrence, exact target span, semantic target, learning language, and support language. Missing or inconsistent context fails closed. Translation remains deterministic; no generation-model call was added.

Materialization preserves the existing reservation identity:

```text
user_id + concept_id + review_mode + review_state_id + source_review_state_version
```

Review-origin activities persist explicit activity-level provenance (`review_origin`, `review_mode`, `review_state_id`, `source_review_state_version`, and `review_provenance_version`). Semantic rubric content is not part of opportunity identity.

## Learner contract

Execution exposes only `instruction`, `source_text`, `target_text`, and `response_language`. The Flutter V2 client decodes this into `TranslationActivity`, highlights the exact server-supplied target span, displays the response language, and submits only:

```json
{"raw_response":{"text":"learner response"}}
```

The shared `ReviewBloc` performs attempt creation, assessment, feedback, and next-activity navigation for mixed `MCQ` / `TRANSLATION` / `DICTATION` / `CLOZE` sessions. There is no translation-specific session or repository.

## Assessment and adaptive effects

Semantic assessment persists its evidence decision alongside the generic activity evidence policy, so review scheduling can distinguish accepted semantic evidence from confidence-gated no-evidence outcomes.

| Semantic result | Mastery / skill | FSRS |
| --- | --- | --- |
| accepted binary `1` | comprehension + reading | `GOOD` |
| accepted binary `0` | comprehension + reading | `AGAIN` |
| confidence below `0.7` | no mutation | `NO_UPDATE` |
| accepted non-binary score | partial comprehension + reading | no transition |

The learner-safe feedback contract adds `outcome: correct | incorrect | partial | uncertain`. An uncertain response is `unassessed` and omits `correct` and `score`; model confidence, rationale, rubric, reference translation, and provider details remain hidden.

Assessment retry continues to reuse the same Attempt. Atomic application and ReviewEvent uniqueness remain governed by the existing assessment-application transaction.

## Rollout and database

There is no database migration and no capability negotiation. Enabling the backend mapping can make existing due `text_to_meaning` ReviewStates selectable immediately, so backend rollout must be coordinated with a Flutter V2 build that supports `TRANSLATION`. Older clients will safely treat the activity as unknown, but that is a blocked learner experience rather than a rollout strategy.

## Verification scope

Regression coverage includes mapper support, fail-closed missing support language, deterministic materialization, explicit provenance, safe execution and attempt contracts, correct/incorrect/uncertain/partial atomic loops, exact ReviewState updates, ReviewEvent idempotency, materialized polysemy, prompt injection, answer leakage, and mixed backend/Flutter sessions.

Real semantic-provider and signed-in device smoke testing still requires deployed credentials and seeded learner content; deterministic provider fakes cover automated tests.

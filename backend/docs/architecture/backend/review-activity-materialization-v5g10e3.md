# Review Activity Materialization v5G-10E-3

Round 5G-10E-3 adds the bridge from a supported review activity plan to the existing executable activity pipeline.

```text
ReviewActivityPlan
-> ReviewActivityMaterializationService
-> LearningSession(type='review')
-> SessionActivity(status='planned')
-> ActivityGenerationService
-> ActivityValidationService
-> ActivityPersistenceService
-> ExecutionDeliveryService
```

The round does not introduce a separate review generator, validator, persistence table, attempt model, or assessment path.

## Executable Mappings

Only these review modes are materializable in v1:

- `concept_to_meaning -> mcq`
- `meaning_to_concept -> cloze`

Unsupported modes fail closed:

- `audio_to_text -> dictation`: missing trusted segment-level audio
- `text_to_meaning -> translation`: no supported generation capability
- `production_prompt -> sentence_build`: no supported generation capability
- `shadowing_prompt -> shadowing`: unsupported review mode

## Authority Boundary

`CurrentUser.id` is the only trusted user identity. The client may identify a route-level `concept_id` and `review_mode`; the server resolves candidate selection, review context, activity plan, language, `LearningObject`, `Concept`, activity type, generated payload, expected response, and execution DTO.

The materialization endpoint does not accept a client-built `ReviewActivityPlan`, candidate list, generated payload, expected answer, score, review rating, mastery, skill state, or FSRS state.

## SessionActivity Boundary

Review activities become real `SessionActivity` rows inside a server-created `LearningSession(type='review')`. This preserves the existing downstream path:

```text
SessionActivity
-> execute
-> Attempt
-> Assessment
-> Evidence
-> MasteryUpdater
-> SkillAggregator
-> ReviewScheduler
```

Materialization itself stops before learner performance. It creates no attempts, assessments, evidence, mastery updates, skill updates, review states, review events, or FSRS transitions.

## MCQ Grounding

`concept_to_meaning -> mcq` continues to use the existing activity generation and validation path. The selected `Concept`, `LearningObject`, transcript segment, context, and language are resolved server-side and preserved when creating the planned `SessionActivity`.

Known debt remains: MCQ generation does not yet load dictionary entries or explicit dictionary-sense links, so polysemous sense hardening is still future work.

## CLOZE Semantics

`meaning_to_concept -> cloze` is accepted as v1 contextual/source-grounded recall. The trusted source sentence is shown with one target span hidden; the learner reconstructs that target span; deterministic CLOZE assessment produces recall evidence. This is not pure open-ended semantic production.

## Failure And Atomicity

Current Supabase REST repository calls are not treated as an atomic multi-table transaction. The service creates the review session first, then the planned activity, then generation, validation, persistence, and execution. If a later step fails, it attempts compensating cleanup by deleting the review session for the authenticated user. The endpoint does not return a falsely active executable activity on failure.

Race-safe review materialization idempotency is not supported by the current schema. Existing activity persistence still preserves its single-activity behavior: identical materialized payloads can be reused, conflicting payloads fail.

## Technical Debt

- Polysemous MCQ dictionary-sense hardening.
- Atomic review session/activity/materialization transaction, likely via a v3 PostgreSQL RPC.
- Race-safe review materialization idempotency key.
- Trusted segment-level audio for dictation review.
- Translation, production, and shadowing review generation.

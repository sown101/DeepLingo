# DeepLingo Backend Architecture - Round 5G-6

## Execution Boundary

Round 5G-6 adds the read/delivery boundary between persisted activity payloads and clients.

```text
CurrentUser
-> LearningSession
-> SessionActivity
-> materialized payload
-> ExecutionDeliveryService
-> ActivityExecution
```

The separation remains:

```text
Generator != Validator != Persistence != Delivery
```

Delivery does not generate, validate, persist, assess, score, update mastery, update skills, schedule reviews, or call an LLM.

## Delivery Service

`ExecutionDeliveryService` loads trusted server context through the existing read path, checks ownership, verifies that the activity is materialized, checks persisted payload integrity, and returns a client-safe DTO.

It does not serialize `SessionActivity` directly.

## Ownership

`CurrentUser.id` is authoritative.

Ownership is resolved through:

```text
CurrentUser.id
-> LearningSession.user_id
-> SessionActivity.session_id
```

Client-supplied user, session, learning object, concept, language, or activity type fields are not trusted.

## Trusted Context

Relational fields remain authoritative:

- `SessionActivity.activity_type`
- `SessionActivity.learning_object_id`
- `SessionActivity.concept_id`
- `LearningSession.language_code`
- `LearningObject.transcript_segment_id`
- `TranscriptSegment.id`

JSONB payload metadata is checked against this trusted chain before delivery.

## Activity DTOs

5G-6 supports:

- `WatchExecution`
- `NoticeExecution`
- `DictationExecution`
- `MCQExecution`
- `ClozeExecution`

The response includes `activity_type` and a whitelisted `execution` payload. It does not include raw `prompt_payload` or `expected_response_payload`.

## Answer Secrecy

The delivery layer never exposes:

- `correct_option`
- `expected_answer`
- `expected_response`
- `target_span`
- validator diagnostics
- assessment metadata
- mastery or skill state
- raw AI diagnostics
- prompt versions
- model metadata
- internal provenance

MCQ returns only question and options. CLOZE returns only cloze text. DICTATION returns prompt/source timing/audio availability, not transcript answer text.

## JSONB Sanitization

Delivery uses whitelist construction per activity type. It does not remove sensitive keys from raw JSONB with blacklist mutation. This prevents future payload fields from accidentally becoming client-visible.

## Read-Only Guarantee

The delivery service, execution models, and execution route perform no writes.

Expected path:

```text
Router
-> ExecutionDeliveryService
-> read-only repository/context methods
-> v3.*
```

Generator, validator, and persistence stages are not invoked by the execution endpoint.

## Error Semantics

The service fails explicitly for:

- missing session activity
- wrong owner
- `activity_not_materialized`
- unsupported activity type
- malformed persisted payload
- inconsistent persisted activity type
- persisted source-chain mismatch
- persisted language mismatch

The API maps domain delivery errors to existing v3 learner `422` behavior.

## Lifecycle Semantics

5G-5 uses `activity_status = active` for materialized activities because the current enum has no explicit `materialized` or `executable` state.

5G-6 treats an activity as executable only when:

- `SessionActivity.status == "active"`
- `prompt_payload` is present

## Future Attempt Boundary

Round 5G-6 does not add attempt submission. Future Attempt/Assessment work should consume client responses and compare them against server-side expected responses that remain in persisted `SessionActivity.expected_response_payload`.

## Known Technical Debt

- `TD-5G6-01`: The schema has no explicit materialized/executable lifecycle state.
- `TD-5G6-02`: Future API versioning may be needed once mobile clients depend on execution DTOs.

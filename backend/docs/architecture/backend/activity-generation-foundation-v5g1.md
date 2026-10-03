# DeepLingo Backend Round 5G-1: Activity Generation Foundation

Round 5G-1 defines the activity generation contract. It does not generate real exercise content.

The pipeline boundary is:

```text
LearningSession
  -> SessionActivity
  -> ActivityGenerationRequest
  -> ActivityGenerator
  -> GeneratedActivity
```

## Responsibility

This round builds a trusted `ActivityGenerationRequest` for a persisted `SessionActivity`.

The server loads:

- owning `LearningSession`
- persisted `SessionActivity`
- grounded `LearningObject`
- grounded `Concept`
- transcript segment and transcript
- trusted translation and romanization data when available
- Round 4E `ActivityEvidencePolicy`
- activity generation capability

## Domain Models

`ActivityGenerationRequest` is the trusted input to future generators. It is derived server-side and carries user, activity, language, source grounding, capability, and evidence policy.

`GenerationContext` contains the trusted entities needed by future deterministic or AI generators.

`GeneratedActivity` is the future generated content contract. It can represent prompt payload, expected response payload, provenance, generation strategy, and version. In 5G-1 it is not produced.

`ActivityGenerationResult` currently returns the trusted request and capability data with `generated_activity = null`.

## Capability Registry

`ActivityCapabilityRegistry` resolves every known `ActivityType` into:

- `supported`
- `deferred`
- `unsupported`

Current 5G-1 statuses:

- `supported`: `watch`, `notice`
- `deferred`: `mcq`, `cloze`, `dictation`
- `unsupported`: all other current activity types

Supported means the source-grounded contract exists. It does not mean content is generated in this round.

## Evidence Policy Compatibility

The capability object includes the Round 4E `ActivityEvidencePolicy`.

Generation does not invent evidence semantics:

- `mcq` remains recognition through selected option.
- `cloze` remains recall through answer.
- `dictation` remains listening through text.
- `watch` and `notice` remain no-evidence activities.

## Security Boundary

`CurrentUser.id` is authoritative.

Ownership is verified by loading the `SessionActivity`, then checking its `LearningSession` belongs to the authenticated user.

The client cannot provide or override:

- user id
- session activity id outside the route path
- learning object id
- concept id
- source text
- expected answer
- language
- mastery
- score
- relevance

## Persistence Boundary

Round 5G-1 performs no database writes. It does not persist generated activity payloads or update `SessionActivity.prompt_payload` / `expected_response_payload`.

Future rounds may add persistence behind a dedicated repository boundary after generation semantics are defined.

## Generator Boundary

`ActivityGenerator.generate(...)` exists as an abstraction for future deterministic and AI generators. In 5G-1 it fails explicitly.

No LLM, prompt generation, expected-answer generation, attempts, assessments, mastery updates, skill updates, FSRS, ReviewState mutation, Neo4j, mobile, or legacy public-schema changes are included.

## Proof Endpoint

```text
GET /api/v1/v3/learner/me/session-activities/{session_activity_id}/generation
```

The endpoint returns only request/capability inspection data and does not generate or persist content.

## Technical Debt

Romanization lookup currently returns raw segment romanizations without joining the romanization system metadata.

Real MCQ, cloze, and dictation generation must be added in later 5G rounds with explicit prompt and expected-response contracts.

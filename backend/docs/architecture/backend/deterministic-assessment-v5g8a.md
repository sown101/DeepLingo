# Deterministic Assessment Foundation v5G-8A

Round 5G-8A converts an existing immutable Attempt into a deterministic Assessment when correctness can be established from trusted persisted data.

## Boundary

- Attempt: raw learner behavior captured by 5G-7.
- Assessment: server interpretation of an Attempt.
- Mastery: learner-state consequence of evidence.

5G-8A owns Assessment creation and reuse. It does not redesign the learner model, add a new mastery algorithm, call an LLM, perform semantic similarity, assess speaking or pronunciation, schedule FSRS, or accept client-supplied scores/evidence.

## Trusted Inputs

Assessment reconstructs the trusted chain:

`CurrentUser.id -> Attempt -> SessionActivity -> LearningSession -> LearningObject -> Concept -> TranscriptSegment`

`CurrentUser.id` is authoritative. The client cannot provide authoritative `user_id`, `activity_type`, language, concept, learning object, expected answer, correct option, score, correctness, evidence, mastery, or skill data.

## Endpoint

`POST /api/v1/v3/learner/me/attempts/{attempt_id}/assess`

This endpoint already existed from 4D-2. Round 5G-8A extends the implementation instead of creating a duplicate route.

Unknown or cross-user attempts use not-found semantics. The endpoint does not require a request body; query/body attempts to send scores, correctness, expected answers, or evidence are ignored because all context is loaded server-side.

## Deterministic Policies

The assessment service uses the Round 4E `ActivityEvidencePolicy` registry as the authority for whether an activity can produce evidence.

### MCQ

Inputs:

- trusted `SessionActivity.expected_response_payload.correct_option`
- immutable `Attempt.response_payload.selected_option`

Semantics:

- exact option comparison
- `1.0` for exact match
- `0.0` otherwise
- confidence `1.0`

### CLOZE

Inputs:

- trusted `SessionActivity.expected_response_payload.answer`
- immutable learner response text

Normalization:

- NFKC
- trim
- casefold
- whitespace collapse

Only exact normalized matches score `1.0`. No alternate answer inference or semantic similarity is performed.

### DICTATION

Inputs:

- trusted `SessionActivity.expected_response_payload.text`
- immutable learner response text

The same deterministic normalization policy is used. No speech recognition, pronunciation scoring, or semantic similarity is performed.

## No-Evidence Activities

WATCH and NOTICE follow their existing no-evidence policy and do not create an Assessment row.

Currently unsupported activity types such as SPEAKING, SHADOWING, ROLEPLAY, TRANSLATION, SENTENCE_BUILD, RECALL, and REVIEW do not receive fake deterministic scores.

## Persistence

Pure deterministic assessment write path:

`Attempt -> DeterministicAssessmentService -> AssessmentRepository.insert -> v3.assessments`

The service does not mutate Attempt, SessionActivity, LearningObject, Concept, ConceptMastery, LearnerSkillState, ReviewState, or FSRS state.

No migration is required. The existing `v3.assessments` schema stores deterministic scores and feedback metadata.

## Mastery Compatibility

The existing public assessment endpoint is still served by `MasteryEvidenceService` for 4D-2 compatibility. Its flow is now:

`MasteryEvidenceService -> DeterministicAssessmentService -> Assessment -> existing MasteryUpdater / SkillAggregator`

That compatibility layer remains the only business path that updates `ConceptMastery` and `LearnerSkillState`. Duplicate assessment reuse still prevents applying mastery a second time.

The standalone `DeterministicAssessmentService` does not update mastery or skill state.

## Duplicate Behavior

If an Assessment already exists for an Attempt, the deterministic service returns the existing Assessment and does not insert another row.

Known debt remains: `v3.assessments.attempt_id` has no unique constraint, so concurrent duplicate assessment requests may race. Round 5G-8A does not fake race-safety with timestamps or payload hashes.

## Answer Secrecy

Assessment responses must not expose:

- trusted expected answers
- correct option text
- raw materialized payloads
- `expected_response_payload`
- materialization provenance
- validator diagnostics
- prompt metadata
- model metadata
- raw AI diagnostics

Learner-facing feedback remains generic in this round.

## Security Guarantees

- JWT identity is authoritative.
- Assessment context is reconstructed server-side.
- Client scores, correctness, expected answers, evidence, mastery, and skill claims are ignored.
- No LLM or AI assessment is invoked.
- No legacy public-schema access is introduced.
- No mobile or Neo4j changes are included.

## Technical Debt

- `TD-5G8A-01`: concurrent duplicate assessment creation is not race-safe without a database unique constraint or transactional RPC.
- `TD-5G8A-02`: the existing public endpoint still combines assessment creation with mastery compatibility behavior; a future API split may expose pure assessment separately.
- `TD-5G8A-03`: learner-facing feedback is intentionally generic until an answer-reveal policy exists.

## Explicit Non-Goals

5G-8A does not implement LLM assessment, semantic similarity, speaking assessment, pronunciation assessment, FSRS, review scheduling, new mastery formulas, exercise generation, prompt generation, expected-answer generation, mobile integration, Neo4j integration, or legacy public-schema changes.

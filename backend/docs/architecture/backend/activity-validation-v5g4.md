# DeepLingo Backend Architecture - Round 5G-4

## Responsibility

Round 5G-4 introduces the validation gate between generated activity payloads and future generated-payload persistence.

```text
GeneratedActivity
-> StructuralValidation
-> SourceGroundingValidation
-> SemanticValidation
-> EvidencePolicyValidation
-> ValidatedActivity
```

The validator certifies or rejects generated content. It never repairs content.

## Non-Responsibilities

5G-4 does not generate activities, persist generated payloads, update SessionActivity, create attempts or assessments, update mastery, update skill state, schedule FSRS/review state, recalculate relevance, modify planner scoring, call Neo4j, modify mobile, or access legacy public-schema architecture.

5G-5 is the persistence boundary and may persist only validated payloads.

## Validation Contract

The validation result has:

- `status`: `valid` or `rejected`
- `checks`: stage statuses for structure, source grounding, semantic correctness, and evidence policy
- `reasons`: machine-readable rejection reasons
- `validated_activity`: present only when every stage passes

Validation stages are explicit and ordered. A failed earlier stage prevents later stages from running.

## Trusted Source Boundary

Validation uses the existing trusted generation request path:

```text
CurrentUser.id
-> SessionActivity
-> LearningSession.user_id
-> LearningObject
-> Concept
-> TranscriptSegment
```

It also consumes trusted transcript, translation, romanization, target language, LearningObject enrichment metadata when available, and the existing ActivityEvidencePolicy.

Generated source IDs, source text, expected answers, language, concept IDs, learning object IDs, and evidence dimensions are treated as proposals. The application owns authoritative identity and source references.

## Supported Activity Types

5G-4 validates:

- WATCH
- NOTICE
- DICTATION
- MCQ
- CLOZE

Other activity types remain unsupported for validation in this round.

## MCQ Validation

MCQ validation checks:

- non-empty question
- exactly four options
- unique, non-empty options
- valid zero-based `correct_option`
- concise explanation present
- source span and question grounded in trusted context
- clear language mismatch rejection for currently detectable mismatches
- proposed correct option supported by trusted semantic text when available
- malformed distractor rejection for obvious invalid options
- compatibility with recognition evidence policy

If trusted semantic evidence is insufficient, MCQ validation rejects instead of guessing.

## CLOZE Validation

CLOZE validation checks:

- original text, cloze text, target span, and expected answer are non-empty
- cloze text contains a blank marker
- original text matches the trusted transcript segment
- target span occurs exactly once in the trusted source
- cloze text is the deterministic one-span replacement of the trusted source
- expected answer matches the trusted target
- compatibility with recall evidence policy

Semantic paraphrases are rejected because the current contract requires deterministic traceability.

## Deterministic Activity Validation

WATCH validation confirms trusted source/timestamp references, transcript text, no expected response, and no evidence policy.

NOTICE validation confirms trusted source/evidence/context references, rejects synthetic explanations, and requires no expected response/no evidence.

DICTATION validation confirms trusted source/timestamp references and exact transcript text as the expected response, preserving listening evidence compatibility.

## Evidence Policy

5G-4 consumes the existing Round 4E ActivityEvidencePolicy and does not modify it.

Expected mappings remain:

- WATCH -> no evidence
- NOTICE -> no evidence
- DICTATION -> listening
- MCQ -> recognition
- CLOZE -> recall

Generated payloads cannot redefine evidence semantics.

## API

The protected endpoint is:

```text
POST /api/v1/v3/learner/me/session-activities/{session_activity_id}/validate
```

The request body contains a generated activity candidate. The path and JWT identity determine the trusted SessionActivity and user. Query/body attempts to override identity, source, language, concept, learning object, expected answer, or evidence policy are rejected or ignored according to the validation boundary.

## Persistence

No database writes or migrations are introduced in 5G-4. `ValidatedActivity` is returned only in memory/API response for future 5G-5 persistence.

## Known Limits

Language validation is intentionally conservative and only rejects clear mismatches that can be detected deterministically.

MCQ semantic validation only certifies answers when trusted context/enrichment provides enough lexical evidence. Stronger semantic alignment belongs in future validation work and must remain separate from generation and persistence.

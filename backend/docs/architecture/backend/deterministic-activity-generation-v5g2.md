# DeepLingo Backend Round 5G-2: Deterministic Activity Generation

Round 5G-2 adds the first real `ActivityGenerator` implementation using only trusted server-side source data.

The pipeline remains:

```text
SessionActivity
  -> ActivityGenerationRequest
  -> DeterministicActivityGenerator
  -> GeneratedActivity
```

Generated activities are ephemeral in this round. They are not persisted back to `SessionActivity`.

## Implemented Activity Types

`WATCH`

- Builds a source-grounded watch payload with learning-object id, transcript-segment id, video id, timestamps, and transcript text.
- Includes an explicit `audio.available = false` marker because the current backend domain has no trustworthy audio URL/source field.
- Does not create an expected response.
- Preserves Round 4E `WATCH -> no_evidence`.

`NOTICE`

- Builds a source-grounded notice payload from existing `LearningObject.evidence_text`, previous context, next context, and trusted concept text.
- Does not invent explanations, examples, options, or answers.
- Does not create an expected response.
- Preserves Round 4E `NOTICE -> no_evidence`.

`DICTATION`

- Builds a dictation payload from the authoritative transcript segment and timestamps.
- Sets expected response as the trusted transcript segment text:

```json
{
  "text": "...",
  "source": "trusted_transcript_segment",
  "transcript_segment_id": "..."
}
```

- Preserves Round 4E `DICTATION -> text -> listening`.

## Deferred Activity Types

`MCQ`, `CLOZE`, `RECALL`, `TRANSLATION`, `SENTENCE_BUILD`, `SPEAKING`, `SHADOWING`, `ROLEPLAY`, and `REVIEW` do not generate real payloads in 5G-2.

`MCQ` and `CLOZE` remain deferred because they require answer/option construction that is outside this round. Other activity types remain unsupported by the 5G generator contract for now.

## Failure Behavior

Generation fails closed when required trusted grounding is missing:

- missing `LearningObject`
- missing transcript segment
- empty transcript text
- missing dictation timestamps
- cross-user ownership mismatch
- session/concept language mismatch
- activity/concept/learning-object mismatch

There is no LLM fallback.

## Security Boundary

`CurrentUser.id` is authoritative. Ownership is verified through:

```text
CurrentUser.id -> LearningSession.user_id -> SessionActivity.session_id
```

The generator consumes only `ActivityGenerationRequest` built by the server. It does not trust client-provided user id, session activity id, learning object id, concept id, language, source text, expected response, timestamps, difficulty, mastery, score, or relevance.

## Persistence Boundary

No database writes occur in 5G-2:

- no generated payload persistence
- no session updates
- no activity updates
- no attempts
- no assessments
- no mastery updates
- no skill updates
- no ReviewState/FSRS

Generated payload persistence belongs to a later 5G round.

## API

Inspection endpoint from 5G-1 remains:

```text
GET /api/v1/v3/learner/me/session-activities/{session_activity_id}/generation
```

Generation endpoint:

```text
POST /api/v1/v3/learner/me/session-activities/{session_activity_id}/generate
```

The endpoint returns `ActivityGenerationResult` and does not persist the generated payload.

## Technical Debt

Audio source infrastructure is absent from the current trusted backend domain, so watch/dictation payloads explicitly report no audio reference.

MCQ and cloze require later deterministic/AI generation contracts for option and answer construction.

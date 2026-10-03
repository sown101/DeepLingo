# Audio-to-Text Review Enablement v5I-2

Round 5I-2 enables `audio_to_text -> DICTATION` inside the adaptive review loop without introducing a new media subsystem.

## Responsibility

The backend may now materialize an `audio_to_text` review opportunity as a DICTATION activity when the trusted review context resolves an available source-media audio window.

The authoritative chain is:

```text
ReviewState(audio_to_text)
-> ReviewCandidate
-> ReviewContext
-> AudioContext(source_media_window)
-> ReviewActivityPlan(DICTATION)
-> SessionActivity
-> deterministic DICTATION generation
-> validation
-> persistence
-> execution playback window
-> learner text attempt
-> deterministic listening assessment
-> listening evidence
-> ConceptMastery.listening
-> SkillType.LISTENING
-> ReviewUpdatePolicy(audio_to_text)
-> FSRSAdapter
-> apply_assessment_application
-> ReviewEvent
```

## Security Boundary

Learner-facing generation/proof routes return client-safe proof DTOs instead of raw internal generation, validation, or persistence domain objects.

They do not expose:

- trusted transcript text
- `expected_response_payload`
- generated expected answers
- raw generation request context
- internal transcript/video identifiers
- review state identity/version
- validation or model diagnostics

DICTATION execution exposes only the playback contract:

```json
{
  "kind": "source_media_window",
  "provider": "youtube",
  "external_video_id": "...",
  "start_ms": 1000,
  "end_ms": 3000,
  "watch_url": null
}
```

The expected transcript remains server-side and is used only for deterministic assessment.

## Mapping And Materialization

Supported review mappings are now:

| Review mode | Activity type |
| --- | --- |
| `concept_to_meaning` | `mcq` |
| `meaning_to_concept` | `cloze` |
| `audio_to_text` | `dictation` |

`ReviewContextResolver` owns audio availability. If trusted audio cannot be resolved, `audio_to_text` fails closed before materialization. The mapper does not duplicate provider/media policy.

Review materialization still uses the existing opportunity identity:

```text
user_id
+ concept_id
+ review_mode
+ review_state_id
+ source_review_state_version
```

Audio fields are not part of review scheduling identity.

## Assessment And Evidence

DICTATION assessment remains deterministic:

```text
trusted expected_response_payload.text
vs
learner response_payload.text
```

Normalization remains strict V1 behavior:

```text
NFKC + trim + casefold + whitespace collapse
```

Correct DICTATION produces `GOOD`; incorrect DICTATION produces `AGAIN`. Both outcomes produce listening evidence and update the explicit `audio_to_text` ReviewState through the hardened assessment application path.

## Missing Audio

If an `audio_to_text` candidate has no trusted playable audio during session start, it is omitted by the existing unsupported/unplannable candidate behavior. It is not downgraded to another review mode.

If audio becomes unavailable after reservation, lazy materialization fails closed using existing retryable materialization failure semantics.

## Rollout Boundary

Backend capability readiness is not the same as mobile playback readiness. Enabling this mapping can cause review sessions to emit DICTATION activities for eligible learners. Older clients that only understand MCQ/CLOZE may need coordinated rollout or deployment gating outside this round.

## Non-Goals

5I-2 does not implement AudioAsset, Supabase Storage, FFmpeg, audio extraction, signed URLs, TTS, ASR, pronunciation scoring, shadowing, speaking, semantic DICTATION assessment, review balancing, new FSRS behavior, mastery formula changes, client capability negotiation, mobile playback code, Redis, Celery media processing, Neo4j, or new migrations.

## Remaining Debt

- mobile playback implementation for source-media windows
- external provider reliability for deleted/private/region-restricted media
- exact source-window end precision in clients/providers
- strict punctuation/subtitle matching for DICTATION
- future AudioAsset/storage support
- queue preview may count candidates that later fail context/audio resolution

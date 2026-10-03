# DeepLingo Backend Round 5G-10E-2: Review Activity Mapping Foundation

Round 5G-10E-2 maps a selected review decision and trusted review context to an executable activity plan.

Pipeline:

```text
SelectedReviewCandidate
+ ReviewContext
-> ReviewActivityMapper
-> ReviewActivityPlan
```

5G-10E-2 maps a selected review decision to an activity plan. It does not generate or persist the activity.

An unsupported ReviewMode is not silently downgraded to another ActivityType.

## Responsibility

`ReviewActivityMapper` determines whether the current backend can represent a selected review candidate as a future executable activity. The mapper consumes the 5G-10E-1 `ReviewContextResolutionResult`; it does not choose another `LearningObject`, recalculate score, or regenerate context.

`ReviewActivityPlan` is an ephemeral read model. It records:

- `review_mode`
- selected `activity_type` when one is policy-defined
- trusted concept, learning object, and transcript segment references
- required context checks
- generation, assessment, evidence, and scheduling compatibility
- unsupported or unresolved reason when planning cannot proceed

## Domain Distinctions

`ReviewCandidate` means the system recommends reviewing concept X using review mode Y.

`ReviewContext` means trusted source-grounded context is available for that review decision.

`ReviewActivityPlan` means an executable activity representation is possible or explicitly unavailable.

`GeneratedActivity` means an actual generated activity payload.

`SessionActivity` means a persisted activity belonging to a `LearningSession`.

These concepts remain separate.

## Versioned Policy

Policy version: `review-activity-mapping-v1`.

The v1 policy is explicit and deterministic:

| ReviewMode | ActivityType | Status | Required Context | Generation | Assessment | Evidence | Review Scheduling |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `concept_to_meaning` | `mcq` | supported | concept, learning object, source text | supported AI generator | deterministic MCQ | recognition | compatible |
| `meaning_to_concept` | `cloze` | supported | concept, learning object, source text | supported AI generator | deterministic CLOZE | recall | compatible |
| `audio_to_text` | `dictation` | unsupported | concept, learning object, source text, audio | deterministic generator exists, but no trusted audio | deterministic dictation | listening | compatible after audio exists |
| `text_to_meaning` | `translation` | unsupported | concept, learning object, source text, meaning context | unsupported generation capability | semantic translation | semantic comprehension | compatible after generation/evidence policy alignment |
| `production_prompt` | `sentence_build` | unsupported | concept, learning object, source text, production context | unsupported generation capability | semantic sentence build | semantic production | compatible after generation/evidence policy alignment |
| `shadowing_prompt` | `shadowing` | unsupported | concept, learning object, source text, audio | unsupported | unsupported | unsupported | not compatible |

## Mapping Rationale

`concept_to_meaning -> mcq` is supported because MCQ is the current recognition activity, has a registered generation capability, has validation support, produces deterministic recognition evidence, and `ReviewUpdatePolicy` maps MCQ outcomes back to `concept_to_meaning`.

`meaning_to_concept -> cloze` is supported because CLOZE is the current recall-style deterministic evidence path, has a registered generation capability, has validation support, and `ReviewUpdatePolicy` maps CLOZE outcomes back to `meaning_to_concept`.

`audio_to_text -> dictation` is not executable in 10E-2 because dictation requires trusted audio. The current review context only has transcript text and timestamps, not a segment-level audio asset.

`text_to_meaning -> translation` is not executable because `TRANSLATION` has semantic assessment/evidence direction, but no current activity generation capability and no `ActivityEvidencePolicy` evidence path.

`production_prompt -> sentence_build` is not executable because `SENTENCE_BUILD` has semantic assessment/evidence direction, but no current activity generation capability and no `ActivityEvidencePolicy` evidence path.

`shadowing_prompt` remains unsupported because it has no current executable review policy.

## Context Validation

The mapper verifies:

- selected candidate ownership belongs to `CurrentUser.id`
- selected candidate concept matches `ReviewContext.concept_id`
- selected candidate review mode matches `ReviewContext.review_mode`
- context carries the resolved `LearningObject` and transcript segment references
- required context for the mapped activity is available

The mapper does not accept client-provided activity type, context, score, mastery, relevance, skill, expected response, source text, translation, language, or review rating.

## Fail-Closed Behavior

Unsupported or unresolved mappings return explicit `ReviewActivityPlan.status` and `ReviewActivityPlan.reason`.

The mapper does not:

- substitute another activity type
- substitute another learning object
- fabricate translation
- fabricate audio
- generate an answer
- call an LLM

## API

Protected proof endpoint:

```text
GET /api/v1/v3/learner/me/review-candidates/{concept_id}/{review_mode}/activity-plan
```

The endpoint reconstructs the trusted server path:

```text
review candidate selection
-> review context resolution
-> review activity mapping
```

The client supplies no authoritative activity plan fields.

## Non-Responsibilities

10E-2 does not:

- create `LearningSession`
- create `SessionActivity`
- generate activities
- call an LLM
- persist plans
- create attempts
- create assessments
- update `ConceptMastery`
- update `LearnerSkillState`
- update `ReviewState`
- create `ReviewEvent`
- run FSRS
- recalculate review scores
- recalculate learner relevance
- select learning objects
- modify mobile, Neo4j, or legacy flashcard architecture

## Future Boundary

Future rounds can consume supported `ReviewActivityPlan` values to materialize review activities or generate payloads. Unsupported rows in the matrix identify the smallest missing contracts: trusted audio for dictation, generation capability for translation and sentence build, and aligned evidence policies for semantic review activities.

# Adaptive Review Eligibility v5G-10B

Round 5G-10B adds deterministic eligibility evaluation for ephemeral ReviewCandidates.

Eligibility answers:

`Can this candidate validly participate in review selection?`

Eligibility does not answer:

`Should this candidate be selected?`

That later question belongs to scoring, priority, diversity, and selection rounds.

## Candidate vs Eligibility

The review pipeline remains:

`ReviewState -> ReviewCandidate -> Eligibility -> Scoring -> Selection`

`ReviewCandidate` says an existing ReviewState is available according to the 10A time/status contract.

`ReviewCandidateEligibility` says whether that opportunity is structurally and contextually usable. It is ephemeral and is not persisted.

## Eligibility Reasons

10B defines machine-readable reasons:

- `wrong_owner`
- `invalid_review_state`
- `missing_concept`
- `invalid_review_mode`
- `invalid_language`
- `missing_required_context`
- `unsupported_review_mode`
- `other_structural_reason`

Only structural/contextual checks are applied. Educational value is intentionally excluded.

## Ownership

Eligibility runs under `CurrentUser.id`.

The single-candidate endpoint reconstructs candidate identity server-side from:

`CurrentUser.id + concept_id + review_mode`

If no matching owned ReviewState exists, the API returns safe 404 semantics. It does not reveal whether another user's ReviewState exists.

## Language

Language is validated through:

`ReviewState -> Concept -> Concept.language_code`

Client-provided language is ignored. Missing or blank trusted concept language produces `invalid_language`.

## Review Modes

Supported 10B review modes are:

- `concept_to_meaning`
- `meaning_to_concept`
- `audio_to_text`
- `text_to_meaning`
- `production_prompt`

Malformed modes produce `invalid_review_mode`. Existing enum values without established review eligibility support, such as `shadowing_prompt`, produce `unsupported_review_mode`.

## NEW, DUE, OVERDUE

NEW, DUE, and OVERDUE candidates may all be eligible. 10B does not prioritize one over another.

A future ReviewState is not normally emitted by 10A. If evaluated directly, it is ineligible with `invalid_review_state`.

Malformed scheduling state, such as a NEW state with review reps, is ineligible. 10B does not repair ReviewState rows.

## Required Context

The required context in 10B is deliberately narrow:

- owned ReviewState
- persistent ReviewState id
- valid review mode
- valid ReviewState structure
- existing Concept
- trusted concept language

10B does not require ReviewEvent history. A NEW candidate can be eligible without any ReviewEvent.

10B does not require a LearningObject because choosing review content is a future responsibility. It also does not require audio assets for `audio_to_text` yet, because the current ReviewCandidate contract does not bind a candidate to a concrete media source.

## Excluded Boundaries

10B does not query or mutate:

- ConceptMastery
- LearnerSkillState
- LearnerRelevance
- LearningObject selection
- Activity generation
- LearningSession
- SessionActivity
- ReviewEvent
- FSRS transitions

It does not calculate mastery gaps, skill gaps, learning value, difficulty fit, priority, relevance, or ranking.

## API

Collection:

`GET /api/v1/v3/learner/me/review-candidates/eligibility`

Single candidate:

`GET /api/v1/v3/learner/me/review-candidates/{concept_id}/{review_mode}/eligibility`

The only collection query parameter is structural pagination limit. The API does not accept `user_id`, `language_code`, `mastery`, `score`, `priority`, `eligible`, or FSRS scheduling fields as authority.

## RLS And Service Role

RLS exists for `v3.review_states` and `v3.review_events`. Existing backend paths may use service-role Supabase clients, so RLS existence is not equivalent to request-scoped database authorization. Application-level `CurrentUser.id` ownership checks remain mandatory.

## No Migration

10B creates no table and no migration. Eligibility is computed dynamically from trusted v3 state.

## Future Work

Future rounds may add review scoring, priority, candidate selection, LearningObject/content selection, review activity generation, session assembly, and calibrated HARD/EASY review-grade semantics. Those future layers should consume eligibility results rather than expanding eligibility into ranking.

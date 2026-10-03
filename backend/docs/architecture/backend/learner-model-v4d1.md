# DeepLingo Backend Round 4D-1: Learner Model Foundation

## Purpose

The learner model answers:

- What does this user know?
- What skills does this user currently demonstrate?

It stays separate from global knowledge, review scheduling, session planning, exercise generation, and AI enrichment.

## Global Vs User-Specific Knowledge

Global:

- Concept
- DictionaryEntry
- LearningObject
- LearningObject enrichment

User-specific:

- Profile
- UserLanguagePreference
- LearnerSkillState
- ConceptMastery
- ReviewState

Example:

GLOBAL Concept: "put something off"

LEARNER A:

- recognition = 0.90
- comprehension = 0.85
- listening = 0.60
- recall = 0.45
- production = 0.20
- speaking = 0.10

LEARNER B:

- recognition = 0.40
- comprehension = 0.20
- listening = 0.15
- recall = 0.05
- production = 0.00
- speaking = 0.00

Same Concept. Different learner state. LearningObject enrichment remains global, not user-specific.

## User Identity

All authenticated learner endpoints derive identity from `CurrentUser.id`, which comes from the verified Supabase JWT. No endpoint accepts a trusted `user_id` path, query, or body field.

## Skill State

`v3.learner_skill_states` is keyed by `(user_id, language_code, skill)`.

Supported skills follow the existing enum:

- listening
- reading
- vocabulary
- grammar
- speaking
- pronunciation

Score is normalized `0..1` and represents estimated demonstrated ability. Confidence is also `0..1` but represents confidence in that estimate, not ability itself.

## Sample Count

`sample_count` represents meaningful evidence that contributed to the estimate. Round 4D-1 does not increment it for reads, page opens, videos watched, or API calls. Evidence semantics are deferred.

## Language Scope

Skill state is language-specific. English listening and Japanese listening are different rows and must not collapse into a global listening state.

## Profile

Profiles are minimal authenticated app profiles in `v3.profiles`. The learner boundary supports reading the current user's profile and conservative current-user initialization. It does not expose other users' profiles or social discovery.

## Language Preferences

Language settings live in `v3.user_language_preferences`, not `profiles`. Preference creation/update uses `CurrentUser.id`, validates that the language is active, and upserts by `(user_id, language_code)`.

## Concept Mastery Boundary

`v3.concept_mastery` belongs to the learner model, but Round 4D-1 is read-only. It exposes the current user's mastery for a Concept and returns explicit `absent` when no `(user_id, concept_id)` row exists.

Overall mastery updates are deferred to Round 4D-2.

## Mastery Vs Skill

ConceptMastery is about a specific Concept, such as "put something off". LearnerSkillState is a broader language skill estimate, such as English listening. They are related, but this round does not derive one from the other.

## Mastery Vs Review

ConceptMastery answers what the learner knows or can demonstrate. ReviewState answers when the learner should see something again. Round 4D-1 does not inspect, create, or modify review scheduling state.

## Missing-State Semantics

Absent state is explicit:

- missing skill rows are listed in `LearnerModelSnapshot.missing_skill_states`
- missing concept mastery returns `status = "absent"` and `mastery = null`

Absence is never treated as mastery or high-confidence weakness.

## Initialization

`POST /api/v1/v3/learner/me/initialize` can:

- create the current user's profile if missing
- create missing skill states for requested or preferred languages

Initial skill rows are conservative:

- score = 0
- confidence = 0
- sample_count = 0

Initialization is idempotent and does not overwrite existing states. It does not create mastery rows for Concepts.

## Authorization

Authorization exists at the API and service/repository boundary:

- API uses `require_authenticated_user`
- service methods accept `CurrentUser`
- repositories are called only with `CurrentUser.id`

The runtime uses the server-side Supabase client because the current client is not request-scoped with the user's bearer token. The application still enforces current-user ownership before every user-owned query.

## RLS

RLS was inspected and left unchanged. Existing policies isolate:

- profiles by `id = auth.uid()`
- user language preferences by `user_id = auth.uid()`
- learner skill states by `user_id = auth.uid()`
- concept mastery by `user_id = auth.uid()`
- review state by `user_id = auth.uid()`

No RLS changes were made.

## API

- `GET /api/v1/v3/learner/me`
- `GET /api/v1/v3/learner/me/profile`
- `GET /api/v1/v3/learner/me/preferences`
- `PUT /api/v1/v3/learner/me/preferences/{language_code}`
- `GET /api/v1/v3/learner/me/skills`
- `GET /api/v1/v3/learner/me/concepts/{concept_id}/mastery`
- `POST /api/v1/v3/learner/me/initialize`

No endpoint accepts trusted client-controlled `user_id`.

## Repository Boundaries

Added:

- `LearnerSkillStateRepository`
- `ConceptMasteryRepository`

Extended:

- `ProfileRepository`
- `UserLanguagePreferenceRepository`

No repository reads legacy public tables.

## Test Strategy

Tests cover:

- authentication failures
- user isolation
- client `user_id` ignored/rejected
- language-specific skill rows
- score/confidence/sample_count validation
- missing mastery as explicit absent state
- initialization conservatism and idempotency
- language preference validation
- GET requests with no learner-state side effects
- snapshot shape excluding Concepts and LearningObjects

## Deferred Work

Future pipeline:

`Attempt -> Assessment -> Evidence -> MasteryUpdater -> ConceptMastery -> SkillAggregator -> LearnerSkillState -> LearnerRelevance -> SessionPlanner`

Round 4D-1 implements only the learner model boundary. It does not implement mastery updates, skill aggregation, learner relevance, sessions, attempts, assessments, review scheduling, FSRS, AI, mobile, or Neo4j.


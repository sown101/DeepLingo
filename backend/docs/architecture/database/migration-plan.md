# DeepLingo v3 Migration Plan

## Round 3 Scope

Round 3 creates a versioned migration system and implements additive v3 schema files.
It does not remove, rename, or mutate legacy public tables.

## Migration Order

1. `001_extensions.sql`
2. `002_enums.sql`
3. `003_languages.sql`
4. `004_profiles.sql`
5. `005_user_language_preferences.sql`
6. `006_channels.sql`
7. `007_videos.sql`
8. `008_video_transcripts.sql`
9. `009_transcript_segments.sql`
10. `010_segment_translations.sql`
11. `011_romanization_systems.sql`
12. `012_segment_romanizations.sql`
13. `013_dictionary_entries.sql`
14. `014_concepts.sql`
15. `015_concept_dictionary_links.sql`
16. `016_learning_objects.sql`
17. `017_learner_skill_states.sql`
18. `018_concept_mastery.sql`
19. `019_learning_sessions.sql`
20. `020_session_activities.sql`
21. `021_attempts.sql`
22. `022_assessments.sql`
23. `023_review_states.sql`
24. `024_review_events.sql`
25. `025_saved_concepts.sql`
26. `026_word_groups.sql`
27. `027_word_group_items.sql`
28. `028_indexes.sql`
29. `029_rls.sql`
30. `030_seed_data.sql`

## Legacy Mapping

| Legacy object | v3 target | Action |
|---|---|---|
| `public.language_config` | `v3.languages`, `v3.romanization_systems` | refactor |
| `public.vocabulary_master` | `v3.dictionary_entries`, `v3.concepts`, `v3.concept_dictionary_links` | refactor |
| `public.user_vocabulary_progress` | `v3.concept_mastery`, `v3.review_states` | merge |
| `public.subtitles` | `v3.video_transcripts`, `v3.transcript_segments`, `v3.segment_translations`, `v3.segment_romanizations`, `v3.learning_objects` | rewrite |
| `public.learning_activities` | `v3.learning_sessions`, `v3.session_activities`, `v3.attempts`, future analytics events | rewrite |
| `public.user_library` | future user video library or activity evidence | refactor |
| `public.saved_words` | `v3.saved_concepts` | refactor |
| `public.word_group_members` | `v3.word_group_items` | refactor |
| `public.flashcards` | `v3.review_states` | merge |
| `public.flashcard_reviews` | `v3.review_events`, `v3.attempts` | merge |

## Rollback Strategy

The v3 schema is isolated.
If a rollback is required during this stage, the v3 schema can be removed only after explicit human approval.
No Round 3 migration drops legacy public tables.

## Apply Strategy

Preferred clean validation:

1. Apply migrations to a fresh Supabase branch or local Supabase database.
2. Run schema validation queries.
3. Run RLS behavior checks with anonymous and authenticated contexts.
4. Promote only after review.

If applying to the current project, the operation remains additive because the migrations create only `v3` objects and seed reference data.

## Round 4 Handoff

Round 4 should migrate backend access in this order:

1. FastAPI Supabase JWT authentication dependency.
2. v3 language and profile repositories.
3. transcript ingestion writes to v3 content tables.
4. concept and learning-object extraction services.
5. learner skill/mastery repositories.
6. session planner and session activity APIs.
7. attempt and assessment APIs.
8. FSRS review scheduler using `v3.review_states` and `v3.review_events`.
9. compatibility adapters for legacy mobile endpoints.

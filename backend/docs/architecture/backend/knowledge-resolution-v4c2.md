# DeepLingo Backend Round 4C-2: Knowledge Resolution

## Scope

Round 4C-2 turns validated extraction candidates into the persistent v3 knowledge model:

`TranscriptSegment -> CandidateExtractionService -> CandidateResolutionService -> DictionaryEntry? -> Concept -> LearningObject`

It does not update learner state, create sessions, create exercises, run FSRS, write Neo4j, migrate legacy data, modify transcripts, or add database migrations.

## Audit Findings

- `v3.dictionary_entries` is reference data keyed by `language_code`, `normalized_headword`, and `part_of_speech`.
- `v3.concepts` is canonical learning data keyed by `language_code`, `type`, and `normalized_text`.
- `v3.concept_dictionary_links` is many-to-many, with a primary key on `(concept_id, dictionary_entry_id)`.
- `v3.learning_objects` has `occurrence_index` and the required unique constraint on `(concept_id, transcript_segment_id, occurrence_index)`.
- Legacy dictionary code reads and writes `vocabulary_master` and can call external dictionary APIs. That path remains untouched and is not used by v3 resolution.
- Existing AI dictionary enrichment generates extra learner-facing data, so it is intentionally excluded from this round.
- Supabase Python upserts support `on_conflict` as a comma-separated unique constraint column string; the v3 repositories use that pattern.

## Definitions

- Candidate: an AI suggestion that a text span may be learnable. It remains an in-memory extraction artifact.
- DictionaryEntry: authoritative linguistic reference data. It is optional during resolution.
- Concept: canonical learnable knowledge unit, globally shared by language and concept type.
- LearningObject: a specific contextual occurrence of a Concept in a transcript segment.

## Canonicalization

Normalization is deterministic and deliberately mechanical:

- Unicode NFC normalization.
- Trim wrapping quotes and extra whitespace.
- Collapse internal whitespace.
- Casefold for languages where casing is appropriate: English, French, German, Spanish, Italian, Portuguese.
- No universal lemmatizer is applied.

This keeps "putting it off" as contextual evidence while mapping the candidate's normalized form, such as "put something off", to a canonical Concept.

## Resolution

`DictionaryEntryResolver` first checks for an existing v3 dictionary entry. It creates one only when a trusted `DictionaryProvider` returns a `DictionaryEntryDraft`. The default provider is `NoopDictionaryProvider`, so missing dictionary data does not create generated or hallucinated definitions.

`ConceptResolver` maps candidate types to v3 concept types and upserts by `(language_code, type, normalized_text)`.

`CandidateResolutionService` then links the Concept to a DictionaryEntry when one exists, and persists a LearningObject that preserves:

- `transcript_segment_id`
- `video_id`
- `occurrence_index`
- original `surface_form` as `evidence_text`
- segment timing
- previous and next context
- AI confidence and candidate diagnostics

## Occurrence Identity

LearningObject identity is `(concept_id, transcript_segment_id, occurrence_index)`. Candidates with the same concept in the same segment are sorted by evidence offsets and assigned stable one-based occurrence indexes. This allows multiple occurrences in one segment without collapsing them into a single row.

## Idempotency And Concurrency

The repositories use database-backed upserts with the existing unique constraints:

- Dictionary entries: `language_code,normalized_headword,part_of_speech`
- Concepts: `language_code,type,normalized_text`
- Concept dictionary links: `concept_id,dictionary_entry_id`
- Learning objects: `concept_id,transcript_segment_id,occurrence_index`

This makes repeated processing idempotent and lets Postgres handle duplicate races. Supabase REST calls are not wrapped in a multi-table transaction in this round because no existing RPC or transaction helper exists and the brief forbids schema changes. If strict all-or-nothing resolution is required later, add a v3 RPC in a migration.

## API

`POST /api/v1/v3/extraction/resolve`

The endpoint requires a content-ingestion-authorized Supabase JWT. Clients may supply only:

- `transcript_segment_id`
- optional `previous_context`
- optional `next_context`

Clients cannot supply `user_id`, `concept_id`, `dictionary_entry_id`, `learning_object_id`, or raw candidates. The endpoint extracts candidates server-side and resolves them through the service-role Supabase client.

## Security

Knowledge rows are global/reference data and are not user-owned. Writes go through the server-side service-role boundary after the API dependency authorizes the caller using trusted `app_metadata`. Public clients receive no service-role key and cannot arbitrarily create concepts or learning objects through this endpoint.

## Tests

`test/test_v3_knowledge_resolution.py` covers:

- dictionary reuse
- no hallucinated dictionary data
- grammar resolution without dictionary rows
- concept/dictionary linking
- one dictionary entry supporting multiple concepts
- concept creation and reuse
- same canonical form across different surface evidence
- language isolation
- concept type mapping and unsupported type failure
- deterministic normalization
- learning object creation/reuse
- multiple segments per concept
- multiple occurrences in one segment
- evidence/context preservation
- no orphan learning object creation
- repeated end-to-end resolution without duplicates
- endpoint authorization and strict request inputs

## Limitations

- Default dictionary creation is disabled until a trusted v3 dictionary provider is wired in.
- Resolution is idempotent through database constraints but not a single multi-table transaction.
- Evidence offsets are retained in diagnostics, but the current `learning_objects` table has no dedicated offset columns.

## Future Boundary

Round 4C-3 can safely build enrichment or downstream planning on top of this layer. It should not backfill learner mastery, sessions, activities, FSRS, or exercises unless that round explicitly owns those concerns.


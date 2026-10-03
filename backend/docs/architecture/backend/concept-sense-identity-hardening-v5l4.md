# 5L-4 — Concept Sense Identity Hardening

## Outcome

DeepLingo now models a `Concept` as one reusable semantic sense. Its persistence identity is:

```text
(language_code, type, normalized_text, sense_key)
```

The primary UUID remains stable and all occurrence and learner-state tables continue to reference it.

## Previous identity and defect

Migration `014_concepts.sql`, `ConceptRepository`, and `ConceptResolver` all treated
`(language_code, type, normalized_text)` as identity. The extraction service also deduplicated only by normalized
form and candidate type. Consequently, homonymous or polysemous forms such as financial `bank` and river-edge
`bank` could collide in memory, resolver lookup, and the database unique constraint/upsert target.

`DictionaryEntry`, `Concept`, and `LearningObject` remain distinct:

- a DictionaryEntry is a lexical reference and can support multiple Concepts through
  `concept_dictionary_links`;
- a Concept is one canonical semantic sense;
- a LearningObject is one occurrence in trusted content and retains its segment, video, offsets, and occurrence
  index.

## Sense-key authority and derivation

Candidate extraction emits a concise `sense_gloss` in the source/learning language and an exact `sense_evidence`
span from the target transcript. The gloss is semantic content, not an opaque ID. The server requires both, bounds
them to 500 characters, verifies that the evidence is in the authoritative segment and contains the candidate
surface form, and derives `sense_key` itself with these deterministic rules:

1. Unicode NFKC normalization;
2. trim surrounding whitespace and wrapping quotation marks;
3. Unicode case folding;
4. collapse internal whitespace;
5. preserve punctuation so meanings are not aggressively merged.

The extraction prompt receives the target segment plus adjacent trusted context and explicitly forbids unsupported
senses and invented identifiers. Learner answers, learner identity, support language, video, segment, and
LearningObject identity never participate in the key. Enrichment is downstream and cannot rewrite `sense_key`, so
changing support language or re-enriching an occurrence cannot churn Concept identity.

This is the smallest debuggable V1 design available without a canonical dictionary-sense registry. It deliberately
prefers a false split over a false merge: semantically equivalent glosses with materially different wording can
produce separate Concepts. Future dictionary integration may alias vetted canonical senses, but must not weaken the
four-column database identity or allow client-authored authority.

## Resolver and repository behavior

The extraction dedupe key and occurrence grouping include normalized sense. `ConceptResolver` normalizes the source
language form and sense independently, performs a four-field lookup, and uses the same fields for creation. The
repository's PostgREST conflict target is:

```text
language_code,type,normalized_text,sense_key
```

The unique database constraint is the final concurrent-resolution guard. A race may make both workers attempt an
upsert, but both resolve to the same persisted row. No distributed lock is needed.

Every LearningObject records the selected Concept UUID and diagnostic sense key. Multiple occurrences of the same
sense remain valid because occurrence uniqueness continues to be
`(concept_id, transcript_segment_id, occurrence_index)`.

## Migration and hosted-data analysis

Forward migration:

```text
supabase/migrations/20260924023458_v5l4_concept_sense_identity.sql
```

Before planning the backfill, the authorized hosted development project `sqlcckgdfxyrepqawahn` was inspected with a
service-role read. It reported:

- environment: `development`;
- Concepts: 0;
- LearningObjects: 0;
- old-identity collision groups: 0;
- Concepts with persisted enrichment meaning: 0;
- Concepts with multiple distinct contextual meanings: 0;
- detectable accidental merged Concept IDs: none.

Therefore no historical split or downstream learner-history rewrite is required in this environment.

For portability to another already-populated installation, the migration backfills missing keys as
`legacy:<existing-concept-uuid>`. This preserves every Concept UUID and intentionally neither claims semantic
equivalence nor silently merges rows. Metadata records the legacy provenance. A pre-constraint collision block
counts duplicate four-field groups and aborts rather than selecting a winner. The migration then removes the old
three-field constraint, makes `sense_key` required and bounded, and adds the new unique constraint. Its backing
unique index supports the resolver query; no redundant index is added. No foreign key, RLS policy, privilege, or
authenticated write path changes.

## Downstream isolation and semantic rubrics

ConceptMastery and ReviewState already use Concept UUID in their keys, so the distinct UUIDs now isolate mastery and
scheduling for different senses. ReviewCandidate identity also contains Concept UUID, allowing both senses to be
due independently while preserving the existing maximum-one-candidate-per-Concept rule.

MCQ and CLOZE generation prompts now receive the selected `sense_key`. TRANSLATION and SENTENCE_BUILD hidden targets
persist `concept_id`, `concept_sense_key`, and occurrence identity. Generation validation, persistence, execution,
and semantic assessment all reject a target whose sense does not match the trusted Concept. The key stays internal;
learner execution DTOs expose no new authority field.

## Regression and hosted smoke design

Automated coverage includes:

- same form and type with financial and river-edge glosses resolves to two Concept UUIDs;
- repeated and mechanically normalized same-sense resolution returns one Concept with multiple LearningObjects;
- repository lookup/upsert uses the complete identity;
- migration replacement, legacy preservation, collision abort, and absence of security broadening;
- ConceptMastery and ReviewCandidate isolation by sense-specific Concept UUID;
- existing MCQ/CLOZE, wrong-sense TRANSLATION, wrong-sense SENTENCE_BUILD, ReviewState, materialization, and
  semantic leakage regressions.

The guarded `scripts/smoke_semantic_review.py` now creates both `bank` senses with the same lexical identity, checks
same-sense upsert idempotency, links both Concepts to one DictionaryEntry, creates separate mastery and ReviewState
rows, materializes and assesses both senses, verifies wrong-sense rejection, and removes all fixtures in `finally`.
It refuses production and requires an exact project-ref guard plus explicit seeding authorization.

On 2026-09-24, management access allowed the prepared migration to be applied to the guarded development project
as hosted version `20260924023458`; its local filename now matches that history. The independent 6A-4 hosted
polysemy/occurrence persistence smoke passed and cleaned up. The existing full semantic-review smoke was also
attempted but failed because the configured real provider produced three `leakage_violation` assessments; cleanup
completed. Semantic end-to-end acceptance remains a provider-output gate, not a reason to weaken leakage checks.
Production was not changed.

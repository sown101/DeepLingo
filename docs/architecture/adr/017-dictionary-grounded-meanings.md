# ADR-017 — Dictionary-Grounded Meanings

## Status

ACCEPTED (principle), 2026-10-11, by the project owner, for English and Chinese in
parallel. See [product vision](../../product/PRODUCT_VISION.md).

Implementation status (2026-10-11), development project `sqlcckgdfxyrepqawahn` only:

- Decisions 1–2: CC-CEDICT and the English Wiktionary learner subset are loaded with
  stable `sense_id`s ([runbook](../../runbooks/dictionary-import.md)).
- Decision 3: resolution looks entries up from the database (normalized form, then
  surface form; inflection rows resolve to their lemma). Enrichment prompt
  `learning_object_enrichment_v2_dictionary_sense` offers up to 12 ranked senses; output
  requires a nullable `sense_id`, extra fields are forbidden and an unoffered ID fails closed.
- Decisions 4–5: no fitting sense withdraws the prepared meaning and records
  `dictionary_review`; a missing entry is stored as `meaning_provenance=ai_unverified`;
  a selected sense is stored as `translated_from_sense` with the dictionary sense.
- Coverage, exact headword match of the 133 non-grammar English Concepts already in the
  development database (2026-10-11): vocabulary 45/54 (83%), phrasal verbs 10/14 (71%),
  idioms 1/2, expressions 15/39 (38%), collocations 3/24 (13%); 74/133 overall. Most misses
  are filler or free combinations ("hi everyone", "6 minute english", "sad moment") that
  are not dictionary items, so they would become `ai_unverified`; value filtering (DEBT A20)
  and grounding collocations through their component words are separate work. No Chinese
  Concepts exist in the development database yet.
- Trial with prompt v2 (2026-10-11, `gemini-3.5-flash-lite`, first 20 segments):
  English video `0W6PymVdXVw` re-prepared on the development project: 23 items, 20
  `translated_from_sense`, 2 `ai_unverified` ("worksheet", "at the airport"), 1 excluded
  ("go to", no fitting sense); sense choices read as correct for their context. Chinese
  `9sIxHGv8Mwk` (10 segments, in memory only, because caption fetching is IP-blocked and
  Gemini transcription was then approved for English only; Chinese was accepted later the same day): 20 items, 9 from CC-CEDICT, 11
  unverified compounds not in the dictionary (练习题, 学外语). Enrichment input grew from
  about 480 to 720–850 tokens per item (about $0.003 more per video at list price).
- The Chinese trial found that every Chinese item had always failed enrichment because the
  model answered "HSK 5" or "3"; the v2 prompt now names the exact levels for the
  source language (validation unchanged).
- Not yet done: client display of provenance and
  attribution (decision 6), review tooling for recorded mismatches, traditional-to-simplified
  lookup, re-enrichment of items prepared under v1. Nothing is deployed to the VM.

## Context

`v3.dictionary_entries` and `v3.concept_dictionary_links` exist (migrations 013, 015)
and enrichment already passes linked definitions to the prompt as a
`dictionary_reference`, but the dictionary table is empty and resolution wires
`NoopDictionaryProvider`. Every learner-facing meaning is therefore written freely by
the LLM. Observed on development data: prepared items include show titles and filler
phrases, and meanings carry no source. Learners and the companion agent need meanings
that come from an authoritative reference, not model recall.

## Decision

1. **Dictionaries are the source of truth for word meaning.** Content loads open,
   commercially usable dictionaries into `v3.dictionary_entries`: CC-CEDICT for Chinese
   (file already in `backend/scripts/content/data/`) and Wiktionary extracts (kaikki.org)
   for English. Japanese (JMdict) and Korean (NIKL) follow after their licences are
   confirmed at source. Each entry records source, version/date, licence and attribution
   in `provider_metadata`.
2. **Senses have stable IDs.** The existing uniqueness `(language_code,
   normalized_headword, part_of_speech)` stays; senses and readings (for example
   CC-CEDICT pinyin readings of one headword) are elements of `definitions`, each with a
   deterministic `sense_id` derived from source, headword, reading and gloss.
3. **The LLM selects, it does not define.** A database-backed `DictionaryProvider`
   resolves candidates to entries and links them to the Concept. Enrichment offers the
   linked senses by `sense_id`; the structured output must name one offered `sense_id`
   or explicitly none, and may add only a short contextual note and the support-language
   rendering of the chosen sense. An unknown or unoffered `sense_id` is a schema
   violation. Extra fields stay forbidden; prompt version is bumped with contract tests.
4. **Coverage gaps are labelled, mismatches are excluded.** If the dictionary has the
   headword but no sense fits, the occurrence is not marked usable (likely a wrong
   extraction or an unrepresented sense) and is recorded for review. If the dictionary
   lacks the headword, the meaning may be shown as `ai_unverified` with that provenance;
   coverage is measured and reported.
5. **Vietnamese renderings are translations of the chosen sense**, stored with
   provenance `translated_from_sense` so they can be reviewed and corrected.
6. **Licences are honoured.** Dictionary-derived data is kept separable from proprietary
   content, attribution is shown in the clients, and share-alike obligations apply to
   adapted dictionary data that is distributed.

## Consequences

- Meanings become citable and auditable; the agent knowledge base inherits them.
- English Wiktionary is large; the import scope is limited to learner-relevant
  headwords (for example CEFR-J/NGSL words, their forms, phrasal verbs and idioms) to
  respect database size, with the scope recorded in metadata.
- English inflected forms need lemma resolution (Wiktionary `form_of` data) before
  lookup; Chinese needs simplified/traditional normalisation.
- More items may become non-usable at first where extraction was poor; this is
  intended and pairs with the separate candidate-value filtering task (debt A20).
- No schema migration is expected for the principle; any table or grant change goes
  through a forward-only migration.
- Not decided here: candidate value filtering, grammar-pattern extraction, usage cards,
  and Japanese/Korean sources.

See [domain model](../DOMAIN_MODEL.md#knowledge-is-not-one-object) and
[data authority](../DATA_AUTHORITY.md).

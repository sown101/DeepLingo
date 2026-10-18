# ADR-019 — Curriculum, Excerpt Index and Five-Minute Lessons

## Status

**Implementation deferred, 2026-10-19:** the owner set the M1 video loop as the current scope ([STATUS](../../product/STATUS.md)). This decision stays in force; no new curriculum work starts until it is taken up again.

ACCEPTED by the project owner, 2026-10-15. Implements phase P2 of the
[product vision](../../product/PRODUCT_VISION.md#9-lộ-trình) for English and Chinese,
starting at the first target level (CEFR A1 / HSK1, as decided for
[ADR-018](018-voice-companion-conversation.md)). Owner decisions of 2026-10-15:

- Chinese levels use the HSK 3.0 national standard GF 0025-2021 (decision 3);
- a unit without enough real excerpts stays closed rather than using generated text
  (decision 5);
- about 10 units per level;
- the video catalogue (decision 6) is chosen later; phase 1 does not depend on it.

Implementation status (2026-10-15): phase 1 has started.

- The curriculum file contract `deeplingo-curriculum-v1` (TOML) and its validator are done.
- The dry-run-first loader (`scripts/content/load_curriculum.py`) is done; it resolves every
  word to a dictionary sense.
- Migration `20261015090000_curriculum_adr019.sql` defines the tables and the atomic
  `v3.load_curriculum_level`. It was exercised inside a rolled-back transaction, then
  applied to the development project on 2026-10-15; the grants were checked.
- HSK 3.0 word levels: `scripts/content/import_word_levels.py` (from `ivankra/hsk30`
  at commit `4ff9e39`) matches on headword and reading, and wrote `provider_metadata.hsk`
  on 10,915 of 10,960 HSK words on the development project. The HSK1 gap is 车上, which
  is not in CC-CEDICT. Levels 7–9 are stored as HSK7.
- Grammar inventory readers are done:
  - GF 0025-2021: 48 HSK1 items.
  - CEFR-J Grammar Profile 20180315: only its own `CEFR-J Level` and `FREQ*DISP` columns
    are read. The Core Inventory, EGP and GSELO columns in the same file are ignored.
- Draft levels `content/curriculum/en/a1.toml` and `zh/hsk1.toml` are written. Each has
  10 units and 19 grammar points; English has 96 words and Chinese 94. Both pass the dry
  run against the development dictionary and their inventories; the only warning is
  "country", which is A2 in CEFR-J. They await the owner's review and are not loaded.
- Both levels are loaded on the development project (2026-10-15; owner approved the drafts
  as written): en/A1 has 10 units, 96 words and 19 grammar points; zh/HSK1 has 10 units,
  94 words and 19 grammar points.
- Grammar selection pass (`grammar_selection_v1`, owner-approved 2026-10-15). Vocabulary
  extraction is now `candidate_extraction_v7_vocabulary`, and any grammar it still returns
  is skipped. After it, each segment gets one narrow question: which catalogue grammar points
  does the TARGET segment use? The checks:
  - **Split sentences** (the owner's concern: subtitles can cut a sentence). There are two
    guards. First, the model reads PREVIOUS, TARGET and NEXT, rebuilds the sentence, and must
    mark a use `split` when the sentence or construction continues outside TARGET; split
    uses are skipped. Second, the server refuses a span that touches a segment edge that is
    not a sentence end (`. ! ? 。！？…`), whatever the model says.
  - **Grounding.** The surface and its evidence must be exact, unique spans of TARGET.
  - **Keys.** An unoffered key is rejected. Each grammar point is kept at most once per
    segment, at most 3 uses per segment. Failures fail closed.
  - **Forms.** Grammar points list closed-class `forms` (pronouns, 是, am/is/are …;
    migration `20261015120000_grammar_point_forms_adr019.sql`, exercised in a rolled-back transaction, then applied on the development project on 2026-10-15; both levels reloaded with forms: en 17/19 points, zh 19/19). A use must contain one of
    them, as a whole word in spaced languages, so a name is never taken for a pronoun. Open
    patterns such as the present simple have no forms.
  - **Identity.** A keyed grammar Concept is identified by its key (`grammar-key-v1`), so one
    grammar point is one Concept across videos.
- Trial of the pass (in memory, `gemini-3.5-flash-lite`, first 24 segments of an English
  and a Chinese video, forms from the repository files):
  - **Before the pass** (one combined prompt): 0–2 grammar uses per run.
  - **With the pass:** 30 Chinese uses, about 93% correct. The forms check removed 4 names
    taken for pronouns. The remaining errors are 是啊 taken as a 是 sentence and 那 meaning
    "then". 23 English uses, about 88% correct. The remaining errors are "Are you
    enjoying…" taken as a be question and "like milk" taken as like + -ing.
  - **Five deliberately split sentence pairs** (是……的 cut in two, "there is" at a cut, a
    question cut from its subject …): every one was marked split and skipped. Nothing was
    kept wrongly.
  - Confidence was 0.85–1.0 even on errors, so it is not used as a filter.
  - Cost is one extra short call per segment, about $0.005 per video.

## Context

Learning today starts only from a video the learner adds. Preparation turns that video into
LearningObjects (exact occurrences, [ADR-005](005-learning-object-occurrence-identity.md))
with dictionary-grounded meanings ([ADR-017](017-dictionary-grounded-meanings.md)), and
the planner builds a practice session from them. There is no order of what to learn, no way
to see the same word or pattern in several real videos, and nothing the companion can use
to plan what to teach next.

The product vision asks for a second content stream: a DeepLingo curriculum by level, where
each lesson of about five minutes has a short self-written explanation, a chain of real video
excerpts that contain the same item, and practice using the existing activity ladder.

Facts that shape the design (development project, 2026-10-14):

- the database is 375 of the 500 MB Free plan; `dictionary_entries` takes 290 MB, and
  all other content is under 3 MB (9 videos, 757 transcript segments, 259 Concepts, 115
  LearningObjects);
- `learning_sessions` already has `type` and `time_budget_seconds`; Concepts already
  have the `grammar` type; extraction already asks for grammar patterns, but only a few
  pass the value filter (debt A20);
- licences: CEFR-J Wordlist can be used commercially with attribution; English
  Vocabulary/Grammar Profile forbid commercial use; the Core Inventory needs permission;
  the HSK 3.0 standard (GF 0025-2021, Ministry of Education and State Language Commission
  of the PRC, in force since 2021-07-01) is public but states no licence; its official PDF is
  a scan, and community CSV extractions exist (for example `ivankra/hsk30`, whose author
  notes the data derives from a PRC government document and may be public domain). The
  later HSK examination syllabus differs from GF 0025-2021 in about 40% of shared words;
- copyright rules in the vision: teach the same points as any course, but never copy or
  closely paraphrase a commercial course's explanations, examples, exercises or unit order.

## Decision

1. **Content owns the curriculum as reference data.** The curriculum is global content,
   like dictionaries: language, level, an ordered list of units, and for each unit a topic,
   one or two can-do statements in Vietnamese and its target items. Target items are
   vocabulary (dictionary entry plus `sense_id`, ADR-017) and grammar points (decision 2).
   The curriculum is authored as versioned data files in the repository
   (`backend/content/curriculum/<language>/<level>.toml`, read with the standard library, no new dependency). The AI drafts the files and the
   owner reviews them in a pull request. A loader script writes them to tables with a
   forward-only migration. Nothing is edited in the dashboard.

2. **What grammar is taught comes from an inventory; how it is explained is DeepLingo's.**
   (Amended by the owner, 2026-10-15.)
   - **Chinese:** the grammar syllabus of HSK 3.0 GF 0025-2021 (item number and level).
   - **English:** the CEFR-J Grammar Profile, which can be used commercially at no charge
     with citation, under the same terms as the CEFR-J Wordlist.
   - **`deeplingo`:** marks a point no inventory lists. It is used only for a gap.

   Each grammar point records its inventory and item reference. The inventory's own
   descriptions are not imported. Each grammar point is a Concept of type `grammar` with a
   stable key (for example `en.be_present`, `zh.shi_de`), a short Vietnamese explanation
   and self-written examples (provenance `deeplingo_authored`). Explanations are never
   copied from a commercial course or the English Grammar Profile. Preparation stops letting the model name grammar freely. The extraction prompt is
   given the grammar catalogue for the video's language and selects a catalogue key or
   none, the same select-not-define rule as ADR-017 (new prompt version with contract
   tests).

3. **Levels come from usable lists only.**
   - **English:** vocabulary levels come from CEFR-J and Octanove, which are already used
     by the dictionary import, with attribution.
   - **Chinese:** vocabulary levels come from the HSK 3.0 national standard
     GF 0025-2021 (not the later examination syllabus). Only the word-to-level mapping
     (with pinyin, as an identity check) is imported, from a community text extraction
     checked against the official PDF; meanings still come from CC-CEDICT. Each row
     records the source and the licence status "public PRC government standard, licence
     not stated". The standard's descriptors and grammar syllabus text are not copied.
     Attribution "HSK 3.0 (GF 0025-2021), Ministry of Education of the PRC" is shown with
     the level. Legal advice is required before commercial launch.
   - **Grammar:** levels come from the inventory item (decision 2). The loader checks the
     item exists and warns when it is above the file's level.

4. **A deterministic excerpt index finds candidates, not meanings.** For each prepared
   transcript of a catalogue video (decision 6), a worker task matches the text against
   the curriculum's target items, without an LLM.
   - **English:** word tokens are reduced to lemmas through the dictionary's `form_of`
     rows. Contiguous multiword items, such as phrasal verbs and expressions, are matched
     on lemma sequences.
   - **Chinese:** text is segmented by longest match over CC-CEDICT headwords.
   - **Grammar:** points are not matched by rules. They come only from preparation's
     catalogue selection (decision 2).

   Each match stores the target item, video, segment and code-point span. Only curriculum
   targets are indexed, never every word, which keeps the index small (decision 9).

   A match is only a candidate because the index cannot tell senses apart. It becomes
   lesson material only after it is prepared as a LearningObject with an enrichment-chosen
   `sense_id` equal to the unit's target sense. A mismatch is excluded, as in ADR-017.

5. **A lesson pack is prepared ahead of time.** For each unit a worker prepares a lesson
   pack.
   - **Content:** the explanation, the target items, and up to five verified excerpts per
     target. Excerpts are 3–12 s, come from at least two videos where possible, and do not
     reuse the same segment.
   - **Who uses it:** packs are global and are shared by every learner.
   - **Readiness:** a unit is `ready` only when each target has at least two verified
     excerpts. Otherwise it is `insufficient_examples` and is not offered. This fails closed.
     In particular, the first version does not fill gaps with AI-written sentences or videos
     (see consequences).

6. **Lesson excerpts come only from a curated catalogue.** A video is used for other
   learners' lessons only when a trusted ingestor marks it `catalogue`. Such a video must
   be an embeddable YouTube video with a prepared transcript in a supported language.
   Videos that learners add stay private to their library as today. This prevents one
   learner's choice from appearing in another learner's lesson, and lets the owner check
   suitability. Playback stays the YouTube embed. DeepLingo does not copy or host video.

7. **A lesson is a learning session.** The learning module adds session type `lesson`,
   bound to one unit, with a five-minute time budget. The planner builds it from the
   unit's pack in this order:
   1. explanation;
   2. excerpt chain, played clip by clip;
   3. practice;
   4. an optional companion turn-based conversation on the unit topic.

   Practice uses the existing activities on the verified LearningObjects (cloze,
   dictation, `sentence_build`), so Attempts, Assessment, Evidence, mastery and FSRS follow
   the current path without change. Watching excerpts is exposure and never mastery.
   The companion gets a new entry point `lesson`, with the unit's targets as its items and
   the explanation as context. Its speech stays non-evidential (ADR-014).

8. **Unit progress is derived, not stored as new authority.** A unit is
   - *done* when a lesson session for it is completed;
   - *learned* when every target's ConceptMastery state is `mastered`, as the
     learner module already computes it.

   Both are read through existing learner and learning contracts. Neither adds a
   threshold, weight or score. "Next unit" is the first unit in order that is not done.
   Placement tests and skipping levels are out of scope.

9. **Storage has a hard budget.**
   - **Index:** at most one row per target item per segment. It is expected to be
     under 10 MB for 100 catalogue videos (about 85 segments each, a few target matches
     per segment), with a 30 MB cap measured before each batch.
   - **Curriculum and packs:** expected under 1 MB per level.
   - **Database ceiling:** if the database passes 450 MB, indexing stops and reports.
     The response then is to trim `dictionary_entries` or move to a paid plan, both owner
     decisions. `VACUUM FULL` is still not run on the Free plan.

10. **Knowledge base for the companion is structured lookup, not search.** Through ports
    in the learning module, the companion can read:
    - the unit's explanation;
    - target senses from the dictionary;
    - verified excerpts;
    - the learner's own items and memory (ADR-018).

    There is no vector store, no web search and no new runtime dependency. Answers that
    use these sources can cite them by their IDs.

11. **Phasing.** Each phase needs a qualification on the development project before it
    is enabled.
    - **Phase 1, curriculum:**
      - file format, loader, migration;
      - grammar catalogue and prompt;
      - an A1 English and an HSK1 Chinese level of about 10 units each, drafted by the AI
        and reviewed by the owner.
    - **Phase 2, index and packs:**
      - `catalogue` flag;
      - index task;
      - lesson pack preparation and readiness;
      - a first catalogue of 20–30 videos per language chosen by the owner (timing is
        the owner's; phase 2 waits for it).
    - **Phase 3, lessons:**
      - lesson session type and planner;
      - web and Flutter lesson screens with a unit list;
      - companion entry `lesson`.

## Consequences

- Learners get an ordered path from day one without choosing a video. The same item is
  met in several real contexts, which matches the spacing and varied-context principles
  in the vision.
- **Practice is on real occurrences only.** No new kind of activity or assessment is
  introduced. Cloze on new sentences (P1) becomes possible across the catalogue, because
  a target's other excerpts are new sentences to the learner.
- **The curriculum's quality depends on the owner.** Units do not ship without the
  owner's review, and an AI draft alone is never published.
- **Thin catalogues block units.** Some units, especially grammar and Chinese, may stay
  `insufficient_examples` until enough catalogue videos exist.
  Generating new dialogues or sentences to fill gaps is a separate decision. It needs its
  own provenance, a review rule and an answer to whether generated text can carry
  Evidence, so it is not part of this ADR.
- **New global content needs migrations:**
  - curriculum, units and targets;
  - grammar provenance on Concepts;
  - the excerpt index;
  - lesson packs;
  - the `catalogue` flag.

  Session type `lesson` and companion entry `lesson` extend existing enums, with client
  decoders updated together (debt A22).
- **Preparation cost:**
  - Indexing has no AI cost.
  - Each pack prepares only the new excerpts not yet prepared as LearningObjects. This
    costs about $0.0003 per item at the measured enrichment price, well under $0.10 per
    level.
- **Not decided here:**
  - learner-level placement;
  - levels beyond A1/HSK1;
  - Japanese and Korean;
  - legal confirmation of the HSK list for commercial use;
  - generated examples;
  - counting companion speech as Evidence, which is P4 and needs an ADR replacing
    ADR-014's non-evidential rule.

See [domain model](../DOMAIN_MODEL.md), [data authority](../DATA_AUTHORITY.md) and
[backend boundaries](../BACKEND_BOUNDARIES.md).

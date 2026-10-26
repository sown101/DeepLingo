# ADR-020 — Known Words, My Words and Example Sentences

## Status

ACCEPTED (2026-10-16, project owner). Phase 1 backend implemented. Migration
`20261016090000_known_words_adr020.sql` applied to development (`sqlcckgdfxyrepqawahn`)
on 2026-10-16. Phase 3 (dictionary and AI-written examples, section 4 sources 2 and 4)
implemented; migration `20261016130000_example_sentences_adr020.sql` applied to development
on 2026-10-16 and the live gate below passed there. Phase 2 (Tatoeba corpus examples) implemented; migration
`20261016180000_corpus_sentences_adr020.sql` applied to development on 2026-10-16.
Generated-example Evidence (section 4) was accepted as recommended.

## Context

Learners asked for three things while watching:

1. **"I know this."** Skip a word they already know, so practice stops offering it.
2. **"Add to my words."** Keep any word or phrase they look up, or type in, and practise
   it later. This is the base of a vocabulary notebook.
3. **Examples for words that don't come from a video.** A word typed in by hand has no
   trusted occurrence, so practice has no sentence to use.

Here is what exists today:

- Video practice is built by `VideoLearningSessionService`. It ranks the video's
  LearningObjects with the planner, using ConceptMastery and relevance. Nothing the
  learner says can exclude or prioritise a Concept.
- Word lookup (`POST /learner/me/library/videos/{id}/lookup`, prompt
  `word_lookup_sense_v1`) works like this:
  - it grounds any selection in a trusted transcript span;
  - the dictionary supplies the entry;
  - the LLM only picks the sense (ADR-017).
  - Nothing is persisted.
- English Wiktionary senses carry at most one example (CC BY-SA). CC-CEDICT has none.
- The root invariants still apply:
  - viewing alone cannot fabricate assessed mastery;
  - LearningObject is one exact trusted occurrence;
  - clients cannot assert learner state.

The owner made these choices on 2026-10-16:

- "I know this" uses a **quick check**, not a blind hide.
- Hand-added words get examples in this order:
  1. a dictionary example that fits the sense;
  2. otherwise a real sentence from the web;
  3. otherwise an AI sentence. It must sound like natural, everyday speech, not
     textbook prose.

## Decision

### 1. My words: saved and known

**Saved** reuses the existing `v3.saved_concepts`, the learner's own Concept save, which
DATA_AUTHORITY assigns to content (learner organization). A new nullable column,
`save_source` (`lookup`, `manual` or `occurrence`), records where the save came from.
A save is a learner request:
- it raises selection priority;
- it never changes ConceptMastery, LearnerSkillState or ReviewState.

**Known** is a new learner-owned table, `v3.learner_known_concepts`, with these columns:
- `user_id`
- `concept_id`
- `language_code`
- `known_check_session_id` (required)
- `assessment_id`
- timestamps

Only the `v3.mark_concept_known` RPC writes it (section 3). Learners can read their own
rows, but have no write grant.

The learner can remove a word. Removing it deletes the saved row and the known row, so
the word is offered in practice again. Attempts, Evidence, mastery and review history
are never deleted.

### 2. Saving a word

**From lookup.** The lookup span is already an exact trusted occurrence in a trusted
segment:
- saving it resolves the Concept through `ConceptResolver`, using the dictionary entry
  plus the chosen sense (`sense-key-v1`);
- it creates (or reuses) a LearningObject for that span through the content module's
  existing occurrence contract;
- so the saved word can be practised right away, on the existing activity pipeline.

The client sends only:
- the library item;
- the segment;
- the code-point span;
- the dictionary entry and sense the server returned for that lookup.

The server re-runs grounding and rechecks ownership. It rejects any entry or sense that
the dictionary didn't offer for that span.

**Manual add.** The learner types a word. The server searches the dictionary for the
learner's target language and returns entries and senses. The learner picks the sense they
mean, which is a request and not grading. The Concept is resolved the same way.

A manual word has no occurrence until section 4 supplies an example.

### 3. "I know this": quick check

1. The learner taps "I know this" on a word that has a prepared occurrence in an owned
   Library video. The request is `POST .../library/videos/{id}/known-checks` with
   `learning_object_id` and nothing else.
2. The server checks:
   - the library item belongs to the learner;
   - the occurrence is in that video;
   - the occurrence is prepared and executable.

   It then starts a known-check session, a practice session with origin `known_check` that
   reuses `learning_sessions` and `session_activities`. The session has:
   - a typed **cloze**, which is required;
   - a **dictation**, when the clip is playable.

   Both are existing deterministic types. A typed answer, unlike a recognition choice,
   is not guessable about one time in four.
3. The client runs the session through the existing `/video-learning-sessions/{id}/next`.
   Both items are normal Attempts. They go through the normal Assessment, Evidence and
   first-ReviewState path, with the existing policy weights (`apply_first_video_learning_assessment`
   now accepts this origin).
4. When every activity is complete, `next` calls `v3.mark_concept_known`. That RPC writes
   the known row only if every activity's latest applied Assessment has
   `overall_score = 1`, then completes the session. The response carries `known`.
5. One wrong answer leaves the word in practice, and that answer is ordinary negative
   Evidence. Provider failure or an uncertain judgement changes nothing (fail closed).

A known Concept:
- is excluded from new video practice;
- keeps its ReviewState from that Evidence, so FSRS spaces it out instead of dropping it.

A word saved without any prepared occurrence cannot be checked yet.

### 4. Example sentences for words without an occurrence

Add a content-module `ExampleSentence` with these fields:

- `concept_id`
- `text`
- target-form span
- `translation`
- `source_kind`:
  - `occurrence` (a real video segment);
  - `dictionary`;
  - `corpus`;
  - `generated`
- `source_ref`
- `license`
- `prompt_version` (generated sentences only)
- validation result

It is **not a LearningObject**. A LearningObject stays an exact video occurrence.

The server picks examples in this order:

1. **Real video occurrence.** An existing trusted LearningObject of the same Concept in
   content the learner may read.
2. **Dictionary example.** Use the dictionary's own example for that sense (Wiktionary
   today, English only), with attribution.
3. **Licensed real-sentence corpus.** Use **Tatoeba** (CC BY 2.0 FR). It has human-written
   everyday sentences for English and Chinese, often with translations. An LLM structured
   judgement must confirm that the sentence uses *this* sense; otherwise it is skipped.
   This replaces "from the web such as Cambridge": Cambridge Dictionary content is
   copyrighted and its terms forbid copying it, so DeepLingo will not scrape or store it.
4. **Generated sentence.** A versioned prompt asks for short, natural, spoken-register
   sentences at the learner's level (A1 / HSK1 vocabulary where possible): no textbook
   phrasing and no names of real people.
   - Validation fails closed:
     - the exact target form must be present;
     - a separate sense check must pass;
     - length bounds apply;
     - leakage and injection checks apply.
   - Generated sentences are labelled "example written by AI" in both clients.

**Evidence policy (needs owner confirmation).**
- Sources 1–3 are human-written trusted text. Activities on them count as Evidence, with
  the existing weights.
- Sources marked `generated` also count, but only for activities whose answer key comes
  from the dictionary sense and not from the generated sentence. `source_kind` is
  recorded in the Attempt context, so it can be audited and re-weighted later through
  a separate ADR.

### 5. Selection

Video practice:
1. excludes known Concepts. If every word is known, the response is
   `409 practice_all_known`;
2. plans saved Concepts in the video first;
3. fills the activity types that saved words did not use from the rest of the video
   (the session RPC allows one activity per type);
4. otherwise ranks as today.

ADR-019 lessons will apply the same rules when they are built.

Policy weights, thresholds and FSRS parameters do not change.

### 6. Clients

The lookup sheet (web and Flutter) gains two buttons: "Add to my words" and "I know
this".

A **My words** screen does these things:
- lists saved and known words, with a status and the next review date;
- lets the learner add a word by hand;
- lets the learner remove a word.

Clients only present the server's view and submit learner interaction.

## Phasing

1. **Phase 1.**
   - My words table and API;
   - saving from lookup, which creates the occurrence;
   - manual add with a sense pick;
   - quick check;
   - selection exclusion and priority;
   - lookup buttons and a minimal My words screen on web and Flutter.

   Examples come from sources 1–2 only. A manual word with neither stays saved, marked
   "waiting for an example".

   Implemented in phase 1:
   - `GET`, `POST` and `DELETE /learner/me/words`;
   - `GET /learner/me/dictionary/search`, which shares the lookup rate limit;
   - `POST .../known-checks`.

   Manual-search glosses are the dictionary's own language (English for both dictionaries).
   Closed 2026-10-16: the search also returns `meaning`, each offered sense rendered in the
   learner's support language by one structured call (`sense_translation_v1`, ADR-017: only
   offered `sense_id`s are accepted, extra or duplicate ones are dropped). On any failure
   the English gloss still shows alone; the clients show the translation first and the
   dictionary text beside it.
2. **Phase 2.** Import Tatoeba. This needs separate approval for the download and the
   attribution UI.
3. **Phase 3.** Generated examples (source 4), with prompt contract tests and live
   qualification on development.

   Implemented in phase 3:
   - `GET` and `POST /learner/me/words/{concept_id}/examples`. Only the owner of a saved
     word can read or request them (another learner and a missing word both get
     `404 word_not_found`); `POST` is rate limited and sends no content.
   - `v3.example_sentences` (service role only). A dictionary example is stored on first
     read with its licence. A generated sentence is stored only after deterministic checks
     (exact target form, script, length, no links or markup, no prompt leakage, no gloss
     copy) and a separate model sense check (`uses_sense`, `natural`, no real person,
     confidence at least 0.8). Prompts `example_sentence_v1` and `example_sense_check_v1`.
   - Provider failure, a failed check or a word without a dictionary meaning stores
     nothing and changes no learner state (`503 example_unavailable`,
     `422 no_dictionary_sense`).
   - Both clients show examples under each saved word, with the dictionary credit and
     licence, or "Example written by AI".

   Live gate (development, `gemini-3.5-flash-lite`, 2026-10-16): 3 of 4 saved-sense
   Concepts got two natural spoken-register sentences with Vietnamese translations; the
   fourth ("link") failed closed with nothing stored. Test rows were deleted afterwards.
   Qualification is for this model and task only (AI provider policy).

   Phase 2 (Tatoeba), implemented 2026-10-16 with the owner's approval of the download:
   - Source: `https://downloads.tatoeba.org/exports/per_language/` export of 2026-10-10:
     `eng_sentences_detailed.tsv.bz2` (34.9 MB), `cmn_sentences_detailed.tsv.bz2` (1.7 MB),
     `vie_sentences.tsv.bz2` (0.4 MB), `eng-vie_links.tsv.bz2` (0.14 MB),
     `cmn-vie_links.tsv.bz2` (4 KB). Text is CC BY 2.0 FR; the author is kept per sentence.
   - `backend/scripts/content/import_tatoeba.py` (dry run by default; `--apply` needs
     `--confirm-project`, refuses production) loads a bounded subset into
     `v3.corpus_sentences`: English 4-10 plain words, Chinese 5-24 Simplified characters, no
     digits or odd symbols; sentences with a Vietnamese translation first, then the shortest;
     45,000 English and 25,000 Chinese by default (70,000 rows, 23 MB with indexes on
     development, 14,618 with a Vietnamese translation). The export labels no script for
     Chinese, so Traditional text is only filtered by a list of common Traditional-only
     characters; some may remain.
   - `v3.find_corpus_sentences` narrows candidates (English whole-word or phrase match, Chinese
     substring). The service then checks the exact form and asks the structured sense check
     (confidence at least 0.8; the real-person flag is not applied to human-written text), and
     stores the accepted sentence as an `example_sentences` row of kind `corpus`.
   - Order of sources for "Find an example": dictionary, corpus, AI. Practice prefers the
     same order. Both clients show "Source: Tatoeba, CC BY 2.0 FR, sentence by <author>"
     with links to the sentence and the licence.
   - Live check on development: "airport" got two Tatoeba sentences with Vietnamese
     translations and authors; "quiz" and "link" found candidates that the sense check
     rejected (a different sense), and fell back to AI sentences. Chinese search was checked
     in SQL only (no Chinese dictionary-sense Concept exists on development to run it end
     to end).
   - Removal: `delete from v3.corpus_sentences` (stored `example_sentences` rows of kind
     `corpus` can be deleted by kind). The raw export files stay outside the repository.

   Not done: practice activities built on an ExampleSentence (the Evidence rule of
   section 4 has no consumer yet) and source 1 (real occurrence) in the examples view. These
   need their own scoped task; a LearningObject is still required for graded activities.

## Consequences

- Learners control what they study without asserting learner state. `known` is always
  backed by an authoritative Assessment.
- New tables `learner_concept_lists` and `example_sentences` require migrations, RLS and
  grants. Deleting learner test data removes list rows but never shared examples.
- Lookup gains a write path, so it needs its own rate limit and wrong-owner tests.
- Generated examples add LLM cost, and a quality risk that the validation gates bound.
- Cambridge and other proprietary dictionaries stay out. Only licensed or owned text is
  stored.

## 7. Practice from examples (ACCEPTED 2026-10-16; implemented on development)

Phase 3 stores and shows examples. A hand-added word still cannot be *practised* from them,
because the whole practice pipeline is keyed on a LearningObject (video, transcript segment,
code-point span, clip timing): `session_activities.learning_object_id`, the session RPCs,
`ActivityGenerationService`, the cloze capability and the first-assessment application all
read it. Section 4 says an ExampleSentence is not a LearningObject, so this is a new vertical
slice, not a reuse. The Evidence rule also limits what a *generated* sentence can back: only
an activity whose answer key is the dictionary sense, not the sentence. A cloze fails that
test, because its answer is the word taken from the sentence.

**Proposal.**

1. **Activity: "choose the meaning".** The example sentence is shown with the target form
   marked; the learner picks the dictionary sense from options. The answer key is the sense,
   so it is valid for every `source_kind`, generated included.
   - Options: the chosen sense plus other senses of the same entry and the glosses of other
     words in the learner's language, built deterministically on the server (no model
     grading and no model-written answer key).
   - Existing MCQ grading, Evidence weights, thresholds and FSRS parameters are unchanged.
2. **Session.** A new practice origin `example_practice` on `learning_sessions` and
   `session_activities`. `session_activities` gets a nullable `example_sentence_id`; a check
   requires exactly one of `learning_object_id` and `example_sentence_id` for this origin.
   A new RPC, `start_or_resume_example_practice_session`, mirrors the known-check RPC.
   `apply_first_video_learning_assessment` accepts the new origin (as it did for
   `known_check`).
3. **Audit.** The activity row carries `example_sentence_id`, and its stored payload
   records `example_source_kind` in the materialization provenance. Every Attempt reaches
   them through its activity, so the weight of generated examples can be re-examined later by
   a separate ADR.
4. **Selection.** Saved words with no occurrence in a prepared video are offered through
   this session. Known words are excluded as in section 5. This session never marks a word
   known: a choice among four is guessable, and "known" stays the typed known check on a
   video occurrence.
5. **Clients.** My words gets "Practise" for saved words that have an example. The runner is
   the existing practice runner; the client shows the server's feedback only.

**Alternative: no practice from examples.** Examples stay display-only, and a hand-added word
enters practice when it appears in one of the learner's prepared videos (the Concept already
matches). This costs nothing but leaves a hand-added word unpractised until then.

**Implemented.**
- Migration `20261016160000_example_practice_adr020.sql` (applied to development
  2026-10-16): `session_activities.example_sentence_id` (never together with a
  LearningObject), `start_or_resume_example_practice_session`, and
  `apply_first_video_learning_assessment` widened to the new origin.
- `POST /learner/me/words/{concept_id}/practice` returns the usual session start; the
  session then runs through `/video-learning-sessions/{id}/next` and the normal attempt and
  assessment routes. The payload is built and stored at start, so no model is called.
- Wrong answers: the options are the word's other dictionary senses first, then meanings of
  the learner's other saved words, then meanings of other words in the language. A word with
  fewer than three distinct wrong meanings is not offered (`practice_needs_more_words`).
- Failure codes: `word_not_found` (also for another learner's word), `word_known`,
  `example_unavailable`, `practice_needs_more_words`.
- Verified on development inside a rolled-back transaction: the RPC rejects an unsaved word
  and a wrong answer key, resumes the same session, and the activity identity is immutable.
  Not run: a full attempt and assessment application for a real learner account on
  development (no test account was created); that path is covered by unit tests with fakes.

**Risks.** New RPC and migration; a deterministic option builder that needs enough distractor
senses (few for rare words, in which case the word is not offered); recognition evidence is
weaker than typed answers, so mastery from this path grows slowly by design.

## Not decided here

- Karaoke word highlighting and the full easy→hard exercise ladder: separate tasks.
- Spaced review of `saved` words that have never been practised. They enter review only
  after Evidence, as today.

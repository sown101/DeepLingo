"""Practise a saved word from an example sentence (ADR-020 section 7).

One "choose the meaning" question: the example sentence is shown, the learner picks the
dictionary sense of the word. The server picks the example and the options and stores the
answer key. The session runs through the existing next/attempt/assessment pipeline, so scoring,
Evidence, mastery and review come from the normal assessment application. Nothing here marks a
word known or grades anything.
"""
from __future__ import annotations

import hashlib
import logging
from uuid import UUID

from app.modules.content.contracts import ExampleSentence, ExampleSourceKind
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.ports import (
    ConceptMarksReader,
    ConceptReader,
    DictionaryEntryReader,
    ExampleSentenceReader,
    LanguagePreferenceReader,
    SavedConceptLister,
    SenseGlossSource,
)
from app.modules.learning.application.video_learning_views import VideoLearningSessionStart
from app.modules.learning.domain.example_practice import (
    EXAMPLE_PRACTICE_POLICY_VERSION,
    ExamplePracticeUnavailable,
    build_meaning_choice,
)

logger = logging.getLogger(__name__)

MAX_GLOSS_CANDIDATES = 200
# Human-written text first (dictionary, then corpus), then AI-written sentences that passed the checks.
_SOURCE_ORDER = {ExampleSourceKind.DICTIONARY: 0, ExampleSourceKind.CORPUS: 1, ExampleSourceKind.GENERATED: 2}


class ExamplePracticeError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str):
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class ExamplePracticeService:
    def __init__(self, *, saved: SavedConceptLister, known: ConceptMarksReader | None, concepts: ConceptReader,
                 examples: ExampleSentenceReader, dictionary: DictionaryEntryReader,
                 glosses: SenseGlossSource, preferences: LanguagePreferenceReader, sessions, activities):
        self.saved = saved
        self.known = known
        self.concepts = concepts
        self.examples = examples
        self.dictionary = dictionary
        self.glosses = glosses
        self.preferences = preferences
        self.sessions = sessions
        self.activities = activities

    def start(self, user: CurrentUser, concept_id: UUID) -> VideoLearningSessionStart:
        concept = self.concepts.get_by_id(concept_id) if concept_id in self.saved.concept_ids_for(
            user.id, [concept_id]) else None
        if concept is None:
            # The same answer for another learner's word and for a missing one.
            raise ExamplePracticeError("Word not found.", status_code=404, code="word_not_found")
        if self.known is not None and concept_id in self.known.concept_ids_for(user.id, [concept_id]):
            raise ExamplePracticeError("You already know this word.", status_code=409, code="word_known")
        preference = self.preferences.get_by_language_for_user(user_id=user.id, language_code=concept.language_code)
        support = ((preference.support_language_code or "") if preference else "").strip().casefold()
        if not support:
            raise ExamplePracticeError("You are not learning this language.", status_code=422,
                                       code="language_not_learned")
        metadata = concept.metadata or {}
        gloss = metadata.get("sense_gloss")
        usable = sorted((item for item in self.examples.list_for_concept(concept_id)
                         if item.id is not None and item.source_kind in _SOURCE_ORDER),
                        key=lambda item: _SOURCE_ORDER[item.source_kind])
        if not isinstance(gloss, str) or not gloss.strip() or not usable:
            raise ExamplePracticeError("This word has no example to practise yet.", status_code=409,
                                       code="example_unavailable")
        example = usable[0]
        target = (example.text[example.start_codepoint:example.end_codepoint]
                  if example.start_codepoint is not None and example.end_codepoint is not None
                  else concept.canonical_text)
        try:
            choice = build_meaning_choice(
                example_sentence_id=example.id, concept_id=concept_id, language_code=concept.language_code,
                sentence=example.text, target_form=target, correct_meaning=gloss,
                distractors=self._distractors(user, concept, metadata),
                example_source_kind=example.source_kind.value, seed=(example.id.int ^ user.id.int) % (2 ** 32),
            )
        except ExamplePracticeUnavailable as exc:
            logger.info("example practice unavailable concept_id=%s reason=%s", concept_id, exc)
            raise ExamplePracticeError("Save a few more words to practise this one.", status_code=409,
                                       code="practice_needs_more_words") from exc
        try:
            session, created = self.sessions.start_or_resume_example_practice_session(
                user_id=user.id, concept_id=concept_id, example_sentence_id=example.id,
                language_code=concept.language_code, support_language_code=support,
                policy_version=EXAMPLE_PRACTICE_POLICY_VERSION,
                prompt_payload=choice.prompt_payload, expected_response_payload=choice.expected_response_payload,
            )
        except Exception as exc:
            raise ExamplePracticeError("Practice is temporarily unavailable.", status_code=503,
                                       code="practice_start_unavailable") from exc
        activities = self.activities.list_for_session(session.id)
        if not activities:
            raise ExamplePracticeError("Practice is temporarily unavailable.", status_code=503,
                                       code="practice_start_unavailable")
        return VideoLearningSessionStart(
            session_id=session.id, status=session.status, created=created, activity_count=len(activities),
            next_session_activity_id=activities[0].id,
        )

    def _distractors(self, user: CurrentUser, concept, metadata: dict) -> list[str]:
        """Real meanings of other words. Meanings of this word's own other senses come first."""
        candidates: list[str] = []
        entry_id = metadata.get("dictionary_entry_id")
        sense_id = metadata.get("dictionary_sense_id")
        if entry_id:
            try:
                entry = self.dictionary.get_by_id(UUID(str(entry_id)))
            except ValueError:
                entry = None
            for sense in (entry.definitions if entry else []):
                if (isinstance(sense, dict) and sense.get("text") and not sense.get("form_of")
                        and sense.get("sense_id") != sense_id):
                    candidates.append(str(sense["text"]))
        saved_ids = [UUID(str(row["concept_id"])) for row in self.saved.list_for_user(user.id)
                     if str(row["concept_id"]) != str(concept.id)]
        for other in (self.concepts.list_by_ids(saved_ids) if saved_ids else []):
            other_gloss = (other.metadata or {}).get("sense_gloss")
            if other.language_code == concept.language_code and isinstance(other_gloss, str):
                candidates.append(other_gloss)
        pool = [gloss for text, gloss in self.glosses.sample_sense_glosses(
            language_code=concept.language_code, limit=MAX_GLOSS_CANDIDATES) if text != concept.normalized_text]
        # A stable order per learner and word keeps a resumed session on the same options.
        pool.sort(key=lambda gloss: hashlib.sha256(f"{user.id}:{concept.id}:{gloss}".encode()).hexdigest())
        return [*candidates, *pool]

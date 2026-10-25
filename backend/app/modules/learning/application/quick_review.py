"""M1 S5 Quick review: a ready-made batch of meaning questions (policy quick_review_v1).

Due concept_to_meaning ReviewStates come first, then new words: the learner's active targets (L1a;
saved and looked-up words reach `active` through the daily gate, `activation`). Words the learner removed
with "Bỏ mục này" are left out. Every question is built
here, without a model, before the first one is shown:

- "choose the meaning in the sentence": an occurrence of the word in one of the learner's own Library
  videos (M1 S7b), else an ExampleSentence;
- "choose the meaning": the word alone, when it has no usable sentence (M1 S7d).

The answer is the word's dictionary sense in the learner's support language: the meaning prepared for
that occurrence from the dictionary sense, else the stored translation of the sense; wrong options
are other words' meanings in the same language. A word with no meaning in the support language is
left out rather than mixing languages. The preview counts only questions that can be built.

`next` serves the stored questions in order: one read (`v3.quick_review_next_snapshot`) returns the
learner's batch, its applied answers and the first open question with its trusted source rows; each
is checked as before, and nothing is generated and no model is called. Answers run through the normal attempt/assessment pipeline; the assessment
module applies them to ReviewState only. Nothing here reads ConceptMastery or LearnerSkillState.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.content.contracts import ExampleSourceKind, LibraryOccurrence
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.activity_context import GroundingChain
from app.modules.learning.application.execution import (
    ActivityClosedError,
    ActivityExecutionError,
    ExecutionDeliveryService,
)
from app.modules.learning.application.ports import (
    ConceptMarksReader,
    ConceptReader,
    ExampleSentenceReader,
    SavedConceptLister,
    SenseGlossSource,
)
from app.modules.learning.application.video_learning_views import VideoLearningSessionNext, VideoLearningSessionStart
from app.modules.learning.domain.quick_review import (
    DEFAULT_BATCH,
    MAX_BATCH,
    QUICK_REVIEW_POLICY_VERSION,
    VIDEO_OCCURRENCE_SOURCE,
    QuickReviewQuestionUnavailable,
    build_quick_review_question,
    pick_meaning_distractors,
)

logger = logging.getLogger(__name__)

MAX_DUE_CANDIDATES = 60
# New words are checked page by page (newest first) until the batch has enough questions that can
# actually be built, or the words run out. The batch size is the only limit on the result.
CANDIDATE_PAGE = 100
MAX_GLOSS_CANDIDATES = 200
# The dictionaries' own language: meanings in it need no translation.
DICTIONARY_LANGUAGE = "en"
# Human-written text first (dictionary, then corpus), then AI-written sentences that passed the checks.
_SOURCE_ORDER = {ExampleSourceKind.DICTIONARY: 0, ExampleSourceKind.CORPUS: 1, ExampleSourceKind.GENERATED: 2}


class QuickReviewError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str):
        self.status_code = status_code
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class DueReviewCard:
    review_state_id: UUID
    concept_id: UUID
    version: int


class RecognitionSchedule(Protocol):
    """Read-only concept_to_meaning ReviewStates of the learner (review module data)."""

    def due_cards(self, user_id: UUID, *, now: datetime, limit: int) -> list[DueReviewCard]: ...

    def scheduled_concept_ids(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]: ...


class OwnedOccurrenceReader(Protocol):
    """M1 S7b: one trusted occurrence per word in the learner's own Library videos (content module)."""

    def sentences_for(self, user_id: UUID, concept_ids: list[UUID], *,
                      support_language_code: str | None = None) -> dict[UUID, LibraryOccurrence]: ...


@dataclass(frozen=True)
class SupportMeaning:
    headword: str
    meaning: str
    part_of_speech: str | None = None


class SupportMeaningSource(Protocol):
    """M1 S7d: stored dictionary-sense translations (content data)."""

    def for_senses(self, senses: list[tuple[UUID, str]], *,
                   support_language_code: str) -> dict[tuple[UUID, str], SupportMeaning]: ...

    def sample(self, *, language_code: str, support_language_code: str, limit: int) -> list[SupportMeaning]: ...


class NewCardActivation(Protocol):
    """L1a: the daily gate. Runs before a batch is built so new words are limited to the learner's
    daily limit; a failure must never stop review of the cards that are already due."""

    def activate_for_today(self, user: CurrentUser, language_code: str): ...


class LookedUpWords(Protocol):
    """M1 S7d: Concepts the learner looked up (newest first, unexpired)."""

    def concept_ids_for_user(self, user_id: UUID) -> list[UUID]: ...


class QuickReviewSkips(Protocol):
    """M1 S7d: words the learner removed from Quick review."""

    def concept_ids(self, user_id: UUID) -> set[UUID]: ...

    def remove(self, user_id: UUID, concept_id: UUID) -> None: ...


@dataclass(frozen=True)
class QuickReviewSnapshot:
    """One consistent read of the learner's own batch for `next` (None session: not this learner's)."""

    session: object | None
    activities: list
    applied_activity_ids: set
    open_question: GroundingChain | None = None  # the first open question and its source rows


class LanguageProfileReader(Protocol):
    def get_profile_for_user(self, user_id: UUID): ...


class QuickReviewPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language_code: str
    due_count: int = Field(ge=0)
    new_count: int = Field(ge=0)


class QuickReviewSkipView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept_id: UUID
    question_closed: bool


class SkippedWordView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept_id: UUID
    text: str


class QuickReviewSkipsView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept_ids: list[UUID]
    # M1 S7d: the words themselves, so a looked-up (never saved) word can be brought back too.
    words: list[SkippedWordView] = Field(default_factory=list)


class QuickReviewService:
    def __init__(self, *, profiles: LanguageProfileReader, schedule: RecognitionSchedule, saved: SavedConceptLister,
                 known: ConceptMarksReader, concepts: ConceptReader, examples: ExampleSentenceReader,
                 glosses: SenseGlossSource, sessions, activities, clock=lambda: datetime.now(UTC),
                 occurrences: OwnedOccurrenceReader | None = None, meanings: SupportMeaningSource | None = None,
                 looked_up: LookedUpWords | None = None, skips: QuickReviewSkips | None = None,
                 execution: ExecutionDeliveryService | None = None, activation: NewCardActivation | None = None):
        self.profiles = profiles
        self.schedule = schedule
        self.saved = saved
        self.known = known
        self.concepts = concepts
        self.examples = examples
        self.glosses = glosses
        self.sessions = sessions
        self.activities = activities
        self.clock = clock
        self.occurrences = occurrences
        self.meanings = meanings
        self.looked_up = looked_up
        self.skips = skips
        self.execution = execution
        self.activation = activation

    def preview(self, user: CurrentUser) -> QuickReviewPreview:
        """What the next batch would hold: only questions that can be built (at most one batch)."""
        language, support = self._languages(user)
        items = self._build(user, language, support, MAX_BATCH)
        due = sum(1 for item in items if "review_state_id" in item)
        return QuickReviewPreview(language_code=language, due_count=due, new_count=len(items) - due)

    def start(self, user: CurrentUser, *, size: int = DEFAULT_BATCH) -> VideoLearningSessionStart:
        language, support = self._languages(user)
        # An open batch is resumed as it is (even when nothing new is due), without building a new one.
        session, created = self.sessions.open_quick_review_session(user_id=user.id, language_code=language), False
        if session is None:
            items = self._build(user, language, support, max(1, min(size, MAX_BATCH)))
            try:
                # The database checks and stores this batch, or resumes one opened since the read above.
                session, created = self.sessions.start_or_resume_quick_review_session(
                    user_id=user.id, language_code=language, support_language_code=support,
                    policy_version=QUICK_REVIEW_POLICY_VERSION, items=items,
                )
            except Exception as exc:
                if not items:
                    raise QuickReviewError("Nothing to review right now.", status_code=409,
                                           code="quick_review_empty") from exc
                raise QuickReviewError("Quick review is temporarily unavailable.", status_code=503,
                                       code="quick_review_unavailable") from exc
        activities = self.activities.list_for_session(session.id)
        if not activities:
            raise QuickReviewError("Quick review is temporarily unavailable.", status_code=503,
                                   code="quick_review_unavailable")
        return VideoLearningSessionStart(
            session_id=session.id, status=session.status, created=created, activity_count=len(activities),
            next_session_activity_id=activities[0].id,
        )

    def next(self, user: CurrentUser, session_id: UUID) -> VideoLearningSessionNext:
        """The first open question of the learner's own batch, or the finished batch."""
        snapshot = self.sessions.quick_review_next_snapshot(user_id=user.id, session_id=session_id)
        session = snapshot.session
        if not _is_quick_review_session(session):
            # The same answer for another learner's batch, a missing one and another kind of session.
            raise QuickReviewError("Quick review not found.", status_code=404, code="quick_review_not_found")
        activities = snapshot.activities
        if not activities or self.execution is None:
            raise QuickReviewError("Quick review is temporarily unavailable.", status_code=503,
                                   code="quick_review_unavailable")
        # M1 S7d: a question closed by "Bỏ mục này" is done without an answer.
        done = {item.id for item in activities if _status(item) == "skipped"} | set(snapshot.applied_activity_ids)
        chain = snapshot.open_question
        for activity in activities:
            if activity.id in done:
                continue
            own_chain = chain if chain is not None and chain.activity.id == activity.id else None
            try:
                execution = self.execution.get_listed_execution(user, activity, session, chain=own_chain)
            except ActivityClosedError:
                done.add(activity.id)  # skipped after the read above: move on to the next question
                continue
            except ActivityExecutionError as exc:
                # A stored question that no longer matches its source is not served; nothing is regenerated.
                logger.warning("quick_review_question_unavailable session_id=%s activity_id=%s reason=%s",
                               session.id, activity.id, exc)
                return VideoLearningSessionNext(session_id=session.id, status="materialization_failed",
                                                activity_count=len(activities), completed_count=len(done))
            return VideoLearningSessionNext(session_id=session.id, status="active", activity_count=len(activities),
                                            completed_count=len(done), current_activity=execution)
        if session.status != "completed":
            self.sessions.update_status_for_user(session_id=session.id, user_id=user.id, status="completed")
        return VideoLearningSessionNext(session_id=session.id, status="completed", activity_count=len(activities),
                                        completed_count=len(done))

    # --- "Bỏ mục này" ----------------------------------------------------------------------------

    def skip(self, user: CurrentUser, session_id: UUID, activity_id: UUID) -> QuickReviewSkipView:
        """The word leaves Quick review; the question closes if it was not answered. No FSRS change."""
        try:
            result = self.sessions.skip_quick_review_item(user_id=user.id, session_id=session_id,
                                                          activity_id=activity_id)
        except LookupError as exc:
            # The same answer for another learner's session and a missing one.
            raise QuickReviewError("Question not found.", status_code=404, code="quick_review_item_not_found") from exc
        return QuickReviewSkipView(concept_id=result["concept_id"], question_closed=bool(result["question_closed"]))

    def skipped(self, user: CurrentUser) -> QuickReviewSkipsView:
        ids = sorted(self.skips.concept_ids(user.id), key=str) if self.skips else []
        concepts = {concept.id: concept for concept in self.concepts.list_by_ids(ids)} if ids else {}
        return QuickReviewSkipsView(concept_ids=ids, words=[
            SkippedWordView(concept_id=concept_id, text=concepts[concept_id].canonical_text)
            for concept_id in ids if concept_id in concepts])

    def restore(self, user: CurrentUser, concept_id: UUID) -> None:
        """Back into Quick review (from My Words). Only this learner's own row is removed."""
        if self.skips is not None:
            self.skips.remove(user.id, concept_id)

    # --- Building ------------------------------------------------------------------------------

    def _build(self, user: CurrentUser, language: str, support: str, size: int) -> list[dict]:
        """Up to `size` questions that can be built: due cards first, then new words."""
        if self.activation is not None:
            try:
                self.activation.activate_for_today(user, language)
            except Exception:  # noqa: BLE001 - due cards must still be reviewable
                logger.warning("daily activation failed; building the batch without it", exc_info=True)
        items: list[dict] = []
        pool: list[tuple] | None = None
        skipped = self.skips.concept_ids(user.id) if self.skips is not None else set()

        def add(candidates: list) -> None:
            nonlocal pool
            candidates = [(concept, card) for concept, card in candidates if concept.id not in skipped]
            if not candidates or len(items) >= size:
                return
            if pool is None:
                pool = self._pool(language, support)
            occurrences = (self.occurrences.sentences_for(user.id, [concept.id for concept, _ in candidates],
                                                          support_language_code=support)
                           if self.occurrences is not None else {})
            translated = self._sense_meanings([concept for concept, _ in candidates], support)
            for concept, card in candidates:
                if len(items) >= size:
                    return
                item = self._item(user, concept, card, pool, support, occurrences.get(concept.id),
                                  translated.get(concept.id))
                if item is not None:
                    items.append(item)

        # Skipped words keep their FSRS card; read past them so they never take every due slot.
        cards = self.schedule.due_cards(user.id, now=self.clock(), limit=MAX_DUE_CANDIDATES + len(skipped))
        due_ids = list(dict.fromkeys(card.concept_id for card in cards))
        card_by_concept = {card.concept_id: card for card in reversed(cards)}  # earliest due wins
        add([(concept, card_by_concept[concept.id]) for concept in self._usable(due_ids, language, support)])
        # Saved words, then looked-up words, filtered and built page by page until the batch is full,
        # so a word without a usable question never hides an older word that has one.
        new_ids = [UUID(str(row["concept_id"])) for row in self.saved.list_for_user(user.id)]
        if self.looked_up is not None:
            new_ids.extend(self.looked_up.concept_ids_for_user(user.id))
        new_ids = list(dict.fromkeys(new_ids))
        for start in range(0, len(new_ids), CANDIDATE_PAGE):
            if len(items) >= size:
                break
            page = new_ids[start:start + CANDIDATE_PAGE]
            scheduled = self.schedule.scheduled_concept_ids(user.id, page)
            known = self.known.concept_ids_for(user.id, page)
            add([(concept, None) for concept in self._usable(
                [concept_id for concept_id in page if concept_id not in scheduled and concept_id not in known],
                language, support)])
        return items

    def _pool(self, language: str, support: str) -> list[tuple]:
        """Other words' meanings, in the same language as the answers."""
        if _is_dictionary_language(support):
            return [(text, gloss) for text, gloss in self.glosses.sample_sense_glosses(
                language_code=language, limit=MAX_GLOSS_CANDIDATES)]
        if self.meanings is None:
            return []
        return [(row.headword, row.meaning, row.part_of_speech) for row in self.meanings.sample(
            language_code=language, support_language_code=support, limit=MAX_GLOSS_CANDIDATES)]

    def _sense_meanings(self, concepts: list, support: str) -> dict[UUID, SupportMeaning]:
        """The stored support-language meaning of each word's own dictionary sense."""
        if _is_dictionary_language(support) or self.meanings is None:
            return {}
        senses = {concept.id: sense for concept in concepts if (sense := _dictionary_sense(concept)) is not None}
        if not senses:
            return {}
        found = self.meanings.for_senses(list(dict.fromkeys(senses.values())), support_language_code=support)
        return {concept_id: found[sense] for concept_id, sense in senses.items() if sense in found}

    def _usable(self, concept_ids: list[UUID], language: str, support: str) -> list:
        """Concepts in the learning language (with a dictionary gloss when meanings are in English)."""
        if not concept_ids:
            return []
        found = {concept.id: concept for concept in self.concepts.list_by_ids(concept_ids)
                 if concept.language_code == language
                 and (not _is_dictionary_language(support) or _gloss(concept))}
        return [found[concept_id] for concept_id in concept_ids if concept_id in found]

    def _item(self, user: CurrentUser, concept, card: DueReviewCard | None, pool, support: str,
              occurrence: LibraryOccurrence | None = None, translated: SupportMeaning | None = None) -> dict | None:
        english = _is_dictionary_language(support)
        sense_meaning = _gloss(concept) if english else (translated.meaning if translated else None)
        context: dict | None = None
        if occurrence is not None and (english or occurrence.meaning or sense_meaning):
            # The sentence the learner met the word in, from their own video.
            source = {"learning_object_id": occurrence.learning_object_id,
                      "transcript_segment_id": occurrence.transcript_segment_id}
            sentence, target, kind = occurrence.sentence, occurrence.target_form, VIDEO_OCCURRENCE_SOURCE
            source_id = occurrence.learning_object_id
            correct = sense_meaning if english else (occurrence.meaning or sense_meaning)
            pos = occurrence.part_of_speech or (translated.part_of_speech if translated else None)
            if occurrence.library_item_id is not None:
                context = {"kind": "video", "library_item_id": str(occurrence.library_item_id),
                           "start_ms": occurrence.start_ms or 0}
        else:
            if not sense_meaning:
                return None  # no meaning in the support language: left out, never mixed languages
            correct, pos = sense_meaning, translated.part_of_speech if translated else None
            examples = sorted((item for item in self.examples.list_for_concept(concept.id)
                               if item.id is not None and item.source_kind in _SOURCE_ORDER
                               and item.language_code == concept.language_code),
                              key=lambda item: _SOURCE_ORDER[item.source_kind])
            if examples:
                example = examples[0]
                source = {"example_sentence_id": example.id}
                sentence, target = example.text, example.target_form or concept.canonical_text
                kind, source_id = example.source_kind.value, example.id
                context = {"kind": "example", "source_kind": example.source_kind.value}
            else:
                # "Choose the meaning": the word alone, answered with its dictionary sense.
                source, sentence, target, kind, source_id = {}, None, concept.canonical_text, None, concept.id
        if not correct:
            return None
        try:
            distractors = pick_meaning_distractors(correct=correct, headword=concept.normalized_text, pool=pool,
                                                   order_seed=f"{user.id}:{concept.id}", part_of_speech=pos)
            question = build_quick_review_question(
                concept_id=concept.id, language_code=concept.language_code, sentence=sentence, target_form=target,
                correct_meaning=correct, distractors=distractors, example_source_kind=kind,
                seed=(source_id.int ^ user.id.int) % (2 ** 32), context=context, **source,
            )
        except QuickReviewQuestionUnavailable as exc:
            logger.info("quick review question skipped concept_id=%s reason=%s", concept.id, exc)
            return None
        item = {"concept_id": str(concept.id),
                **{key: str(value) for key, value in source.items() if key != "transcript_segment_id"},
                "prompt_payload": question.prompt_payload,
                "expected_response_payload": question.expected_response_payload}
        if card is not None:
            item.update({"review_state_id": str(card.review_state_id), "source_review_state_version": card.version})
        return item

    def _languages(self, user: CurrentUser) -> tuple[str, str]:
        profile = self.profiles.get_profile_for_user(user.id)
        language = (getattr(profile, "language_code", None) or "").strip()
        support = (getattr(profile, "support_language_code", None) or "").strip()
        if not language or not support:
            raise QuickReviewError("Choose your learning language first.", status_code=409,
                                   code="language_profile_required")
        return language, support


def _is_quick_review_session(session) -> bool:
    goal = session.goal if session is not None and isinstance(session.goal, dict) else {}
    return (session is not None and session.type == "practice" and goal.get("origin") == "quick_review"
            and goal.get("session_policy_version") == QUICK_REVIEW_POLICY_VERSION)


def _status(activity) -> str:
    return getattr(activity.status, "value", activity.status)


def _is_dictionary_language(support: str) -> bool:
    return support.strip().casefold().split("-")[0] == DICTIONARY_LANGUAGE


def _gloss(concept) -> str:
    gloss = (concept.metadata or {}).get("sense_gloss")
    return " ".join(gloss.split()) if isinstance(gloss, str) else ""


def _dictionary_sense(concept) -> tuple[UUID, str] | None:
    """The (entry, sense) a Concept was made from (ADR-017 sense identity), when it records one."""
    metadata = concept.metadata or {}
    entry, sense = metadata.get("dictionary_entry_id"), metadata.get("dictionary_sense_id")
    try:
        return (UUID(str(entry)), str(sense)) if entry and sense else None
    except ValueError:
        return None

"""Quick review: stored choice or cloze questions (policy quick_review_v1).

Due states in the selected question's review mode come first, then intentional saves, newest first.
Legacy backlog rows are eligible too; lookup-only, suspended and known words are excluded. Words the learner removed
with "Bỏ mục này" are left out. Every question is built
here, without a model, before the first one is shown:

- "choose the meaning in the sentence": an occurrence of the word in one of the learner's own Library
  videos (M1 S7b), else an ExampleSentence;
- "choose the meaning": the word alone, when it has no usable sentence (M1 S7d).
- cloze: one unambiguous written occurrence in a stored sentence, with a meaning cue.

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
from typing import Literal, Protocol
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
    build_quick_review_cloze,
    pick_meaning_distractors,
    plain_dictionary_example,
    usable_distractor_meaning,
)

logger = logging.getLogger(__name__)

MAX_DUE_CANDIDATES = 60
# New words are checked page by page (newest first) until the batch has enough questions that can
# actually be built, or the words run out. The batch size is the only limit on the result.
CANDIDATE_PAGE = 100
MAX_GLOSS_CANDIDATES = 200
# Each write is up to two AI calls while the learner waits, so one batch starts with only a few.
MAX_CLOZE_WRITES = 3
# The dictionaries' own language: meanings in it need no translation.
DICTIONARY_LANGUAGE = "en"
# Human-written text first (dictionary, then corpus), then AI-written sentences that passed the checks.
# Sentences written for or by ordinary speakers first; dictionary quotations are the last resort.
_SOURCE_ORDER = {ExampleSourceKind.CORPUS: 0, ExampleSourceKind.GENERATED: 1, ExampleSourceKind.DICTIONARY: 2}


def _best_examples(examples, language_code: str) -> list:
    usable = (item for item in examples
              if item.id is not None and item.source_kind in _SOURCE_ORDER and item.language_code == language_code
              and (item.source_kind != ExampleSourceKind.DICTIONARY or plain_dictionary_example(item.text)))
    return sorted(usable, key=lambda item: _SOURCE_ORDER[item.source_kind])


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


class ClozeExampleWriter(Protocol):
    """Adds a checked sentence holding a saved word's exact form; raises when none can be written."""

    def write(self, user: CurrentUser, concept_id: UUID) -> None: ...


class RecognitionSchedule(Protocol):
    """Read-only states in one configured review mode (choice or recall)."""

    def due_cards(self, user_id: UUID, *, now: datetime, limit: int,
                  concept_ids: list[UUID] | None = None) -> list[DueReviewCard]: ...

    def scheduled_concept_ids(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]: ...


class ReviewNotebooks(Protocol):
    """None for a missing, foreign or other-language notebook; a set for an owned notebook."""

    def concept_ids_for(self, user_id: UUID, group_id: UUID, *, language_code: str) -> set[UUID] | None: ...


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
                 skips: QuickReviewSkips | None = None, execution: ExecutionDeliveryService | None = None,
                 notebooks: ReviewNotebooks | None = None, recall_schedule: RecognitionSchedule | None = None,
                 cloze_examples: ClozeExampleWriter | None = None):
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
        self.skips = skips
        self.execution = execution
        self.notebooks = notebooks
        self.recall_schedule = recall_schedule
        self.cloze_examples = cloze_examples

    def preview(self, user: CurrentUser, *, group_id: UUID | None = None,
                question_type: Literal["mcq", "cloze"] = "mcq") -> QuickReviewPreview:
        """What the next batch would hold: only questions that can be built (at most one batch)."""
        language, support = self._languages(user)
        members = self._notebook_members(user, language, group_id)
        items = self._build(user, language, support, MAX_BATCH, members=members, question_type=question_type)
        due = sum(1 for item in items if "review_state_id" in item)
        return QuickReviewPreview(language_code=language, due_count=due, new_count=len(items) - due)

    def start(self, user: CurrentUser, *, size: int = DEFAULT_BATCH,
              group_id: UUID | None = None,
              question_type: Literal["mcq", "cloze"] = "mcq",
              concept_ids: set[UUID] | None = None) -> VideoLearningSessionStart:
        language, support = self._languages(user)
        members = self._notebook_members(user, language, group_id)
        if concept_ids:
            members = concept_ids if members is None else members & concept_ids
        # One open batch per learner/language is enforced by the existing RPC. A changed scope
        # abandons that batch, keeping applied answers and FSRS intact; the same scope resumes.
        session, created = self.sessions.open_quick_review_session(user_id=user.id, language_code=language), False
        activities = self.activities.list_for_session(session.id) if session is not None else []
        if session is not None and not _matches_notebook(activities, group_id, members, question_type):
            self.sessions.abandon_quick_review_session(session_id=session.id, user_id=user.id)
            session = None
        if session is None:
            items = self._build(user, language, support, max(1, min(size, MAX_BATCH)),
                                members=members, question_type=question_type, write_missing=True)
            if group_id is not None:
                # Stored atomically with the questions by the existing RPC, never a client payload.
                for item in items:
                    item["prompt_payload"]["_quick_review_group_id"] = str(group_id)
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
            # Another tab can win the RPC's unique-open-session race. Never deliver its scope.
            if not _matches_notebook(activities, group_id, members, question_type):
                raise QuickReviewError("The review selection changed in another tab. Please retry.",
                                       status_code=409, code="quick_review_scope_changed")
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
        if session.status == "abandoned":
            raise QuickReviewError("The review selection changed. Please restart.",
                                   status_code=409, code="quick_review_scope_changed")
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

    def _notebook_members(self, user: CurrentUser, language: str, group_id: UUID | None) -> set[UUID] | None:
        if group_id is None:
            return None
        members = (self.notebooks.concept_ids_for(user.id, group_id, language_code=language)
                   if self.notebooks is not None else None)
        if members is None:
            raise QuickReviewError("Notebook not found.", status_code=404, code="quick_review_notebook_not_found")
        return members

    def _build(self, user: CurrentUser, language: str, support: str, size: int,
               *, members: set[UUID] | None = None, question_type: str = "mcq",
               write_missing: bool = False) -> list[dict]:
        """Up to `size` questions that can be built: due cards first, then new words.

        With `write_missing` (starting a batch, never a preview) a word with no sentence to fill in
        gets one written, for at most MAX_CLOZE_WRITES words."""
        items: list[dict] = []
        writes = 0
        schedule = self.recall_schedule if question_type == "cloze" else self.schedule
        if schedule is None:
            raise QuickReviewError("Quick review is temporarily unavailable.", status_code=503,
                                   code="quick_review_unavailable")
        pool: list[tuple] | None = None
        skipped = self.skips.concept_ids(user.id) if self.skips is not None else set()
        saved_ids = list(dict.fromkeys(UUID(str(row["concept_id"])) for row in self.saved.list_for_user(user.id)))
        if members is not None:
            saved_ids = [concept_id for concept_id in saved_ids if concept_id in members]
        known = set()
        for start in range(0, len(saved_ids), CANDIDATE_PAGE):
            known.update(self.known.concept_ids_for(user.id, saved_ids[start:start + CANDIDATE_PAGE]))
        eligible = set(saved_ids) - known

        def add(candidates: list) -> None:
            nonlocal pool, writes
            candidates = [(concept, card) for concept, card in candidates if concept.id not in skipped]
            if not candidates or len(items) >= size:
                return
            if pool is None:
                pool = [] if question_type == "cloze" else self._pool(language, support)
            occurrences = (self.occurrences.sentences_for(user.id, [concept.id for concept, _ in candidates],
                                                          support_language_code=support)
                           if self.occurrences is not None else {})
            translated = self._sense_meanings([concept for concept, _ in candidates], support)
            for concept, card in candidates:
                if len(items) >= size:
                    return
                meaning = translated.get(concept.id)
                item = self._item(user, concept, card, pool, support, occurrences.get(concept.id),
                                  meaning, question_type=question_type)
                if item is None and question_type == "cloze":
                    # The video sentence may not hold the exact form; a stored example may.
                    item = self._item(user, concept, card, pool, support, None, meaning, question_type=question_type)
                    if (item is None and write_missing and writes < MAX_CLOZE_WRITES and self.cloze_examples is not None
                            and (meaning is not None or _is_dictionary_language(support))):
                        writes += 1
                        try:
                            self.cloze_examples.write(user, concept.id)
                        except Exception as exc:  # the word is left out; the batch goes on
                            logger.warning("cloze sentence unavailable concept_id=%s error=%s",
                                           concept.id, type(exc).__name__)
                        else:
                            item = self._item(user, concept, card, pool, support, None, meaning,
                                              question_type=question_type)
                if item is not None:
                    items.append(item)

        # Skipped words keep their FSRS card; read past them so they never take every due slot.
        cards = schedule.due_cards(user.id, now=self.clock(), limit=MAX_DUE_CANDIDATES + len(skipped),
                                        **({"concept_ids": [value for value in saved_ids if value in eligible]}
                                           if members is not None else {}))
        due_ids = list(dict.fromkeys(card.concept_id for card in cards if card.concept_id in eligible))
        card_by_concept = {card.concept_id: card for card in reversed(cards)}  # earliest due wins
        add([(concept, card_by_concept[concept.id]) for concept in self._usable(due_ids, language, support)])
        # Intentional saves, filtered and built page by page until the batch is full,
        # so a word without a usable question never hides an older word that has one.
        new_ids = [concept_id for concept_id in saved_ids if concept_id in eligible and concept_id not in card_by_concept]
        for start in range(0, len(new_ids), CANDIDATE_PAGE):
            if len(items) >= size:
                break
            page = new_ids[start:start + CANDIDATE_PAGE]
            scheduled = schedule.scheduled_concept_ids(user.id, page)
            add([(concept, None) for concept in self._usable(
                [concept_id for concept_id in page if concept_id not in scheduled],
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
            language_code=language, support_language_code=support, limit=MAX_GLOSS_CANDIDATES)
            if usable_distractor_meaning(row.meaning, support)]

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
              occurrence: LibraryOccurrence | None = None, translated: SupportMeaning | None = None,
              *, question_type: str = "mcq") -> dict | None:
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
            examples = _best_examples(self.examples.list_for_concept(concept.id), concept.language_code)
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
            if question_type == "cloze":
                question = build_quick_review_cloze(
                    concept_id=concept.id, language_code=concept.language_code, sentence=sentence, target_form=target,
                    correct_meaning=correct, example_source_kind=kind, **source,
                )
            else:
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


def _matches_notebook(activities, group_id: UUID | None, members: set[UUID] | None,
                      question_type: str = "mcq") -> bool:
    expected = str(group_id) if group_id is not None else None
    return all((getattr(item, "prompt_payload", {}) or {}).get("_quick_review_group_id") == expected
               and (getattr(item, "prompt_payload", {}) or {}).get("activity_kind", "mcq") == question_type
               and (members is None or item.concept_id in members) for item in activities)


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
    """The (entry, sense) a Concept was made from (sense identity), when it records one."""
    metadata = concept.metadata or {}
    entry, sense = metadata.get("dictionary_entry_id"), metadata.get("dictionary_sense_id")
    try:
        return (UUID(str(entry)), str(sense)) if entry and sense else None
    except ValueError:
        return None

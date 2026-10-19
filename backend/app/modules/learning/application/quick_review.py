"""M1 S5 Quick review: a ready-made batch of "choose the meaning" questions (policy quick_review_v1).

Due concept_to_meaning ReviewStates come first, then saved words that have no such state yet. Every
question is built here from dictionary data and one real sentence, without a model: an occurrence of the
word in one of the learner's own Library videos, else an ExampleSentence (M1 S7b). The preview counts
only questions that can actually be built. The whole
batch is stored in one transaction before the first question is shown. Answers then run through the
normal next/attempt/assessment pipeline; the assessment module applies them to ReviewState only.
Nothing here reads ConceptMastery or LearnerSkillState.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.content.contracts import ExampleSourceKind
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.ports import (
    ConceptMarksReader,
    ConceptReader,
    ExampleSentenceReader,
    SavedConceptLister,
    SenseGlossSource,
)
from app.modules.learning.application.video_learning_views import VideoLearningSessionStart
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
# Saved words are checked page by page (newest first) until the batch has enough questions that can
# actually be built, or the saved words run out. The batch size is the only limit on the result.
CANDIDATE_PAGE = 100
MAX_GLOSS_CANDIDATES = 200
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


@dataclass(frozen=True)
class OccurrenceSentence:
    learning_object_id: UUID
    transcript_segment_id: UUID  # the execution path rechecks the full source chain
    sentence: str
    target_form: str


class OwnedOccurrenceReader(Protocol):
    """M1 S7b: one trusted occurrence per word in the learner's own Library videos (content data)."""

    def sentences_for(self, user_id: UUID, concept_ids: list[UUID]) -> dict[UUID, OccurrenceSentence]: ...


class LanguageProfileReader(Protocol):
    def get_profile_for_user(self, user_id: UUID): ...


class QuickReviewPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language_code: str
    due_count: int = Field(ge=0)
    new_count: int = Field(ge=0)


class QuickReviewService:
    def __init__(self, *, profiles: LanguageProfileReader, schedule: RecognitionSchedule, saved: SavedConceptLister,
                 known: ConceptMarksReader, concepts: ConceptReader, examples: ExampleSentenceReader,
                 glosses: SenseGlossSource, sessions, activities, clock=lambda: datetime.now(UTC),
                 occurrences: OwnedOccurrenceReader | None = None):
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

    def preview(self, user: CurrentUser) -> QuickReviewPreview:
        """What the next batch would hold: only questions that can be built (at most one batch)."""
        language, _ = self._languages(user)
        items = self._build(user, language, MAX_BATCH)
        due = sum(1 for item in items if "review_state_id" in item)
        return QuickReviewPreview(language_code=language, due_count=due, new_count=len(items) - due)

    def start(self, user: CurrentUser, *, size: int = DEFAULT_BATCH) -> VideoLearningSessionStart:
        language, support = self._languages(user)
        items = self._build(user, language, max(1, min(size, MAX_BATCH)))
        try:
            # An open batch is resumed as it is (even when nothing new is due); otherwise the
            # database checks and stores this one.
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

    def _build(self, user: CurrentUser, language: str, size: int) -> list[dict]:
        """Up to `size` questions that can be built: due cards first, then new saved words."""
        items: list[dict] = []
        pool: list[tuple[str, str]] | None = None

        def add(candidates: list) -> None:
            nonlocal pool
            if not candidates or len(items) >= size:
                return
            if pool is None:
                pool = [(text, gloss) for text, gloss in self.glosses.sample_sense_glosses(
                    language_code=language, limit=MAX_GLOSS_CANDIDATES)]
            occurrences = (self.occurrences.sentences_for(user.id, [concept.id for concept, _ in candidates])
                           if self.occurrences is not None else {})
            for concept, card in candidates:
                if len(items) >= size:
                    return
                item = self._item(user, concept, card, pool, occurrences.get(concept.id))
                if item is not None:
                    items.append(item)

        cards = self.schedule.due_cards(user.id, now=self.clock(), limit=MAX_DUE_CANDIDATES)
        due_ids = list(dict.fromkeys(card.concept_id for card in cards))
        card_by_concept = {card.concept_id: card for card in reversed(cards)}  # earliest due wins
        add([(concept, card_by_concept[concept.id]) for concept in self._usable(due_ids, language)])
        # M1 S7b: saved words are filtered and built page by page until the batch is full, so a word
        # without a sentence never hides an older word that has one.
        saved_ids = list(dict.fromkeys(UUID(str(row["concept_id"])) for row in self.saved.list_for_user(user.id)))
        for start in range(0, len(saved_ids), CANDIDATE_PAGE):
            if len(items) >= size:
                break
            page = saved_ids[start:start + CANDIDATE_PAGE]
            scheduled = self.schedule.scheduled_concept_ids(user.id, page)
            known = self.known.concept_ids_for(user.id, page)
            add([(concept, None) for concept in self._usable(
                [concept_id for concept_id in page if concept_id not in scheduled and concept_id not in known],
                language)])
        return items

    def _usable(self, concept_ids: list[UUID], language: str) -> list:
        """Concepts in the learning language with a dictionary meaning, in the given order."""
        if not concept_ids:
            return []
        found = {concept.id: concept for concept in self.concepts.list_by_ids(concept_ids)
                 if concept.language_code == language and _gloss(concept)}
        return [found[concept_id] for concept_id in concept_ids if concept_id in found]

    def _item(self, user: CurrentUser, concept, card: DueReviewCard | None, pool,
              occurrence: OccurrenceSentence | None = None) -> dict | None:
        if occurrence is not None:
            # The sentence the learner met the word in, from their own video.
            source = {"learning_object_id": occurrence.learning_object_id,
                      "transcript_segment_id": occurrence.transcript_segment_id}
            sentence, target, kind = occurrence.sentence, occurrence.target_form, VIDEO_OCCURRENCE_SOURCE
            source_id = occurrence.learning_object_id
        else:
            examples = sorted((item for item in self.examples.list_for_concept(concept.id)
                               if item.id is not None and item.source_kind in _SOURCE_ORDER
                               and item.language_code == concept.language_code),
                              key=lambda item: _SOURCE_ORDER[item.source_kind])
            if not examples:
                return None  # every question needs a real sentence; without one the word waits
            example = examples[0]
            source = {"example_sentence_id": example.id}
            sentence, target = example.text, example.target_form or concept.canonical_text
            kind, source_id = example.source_kind.value, example.id
        try:
            distractors = pick_meaning_distractors(correct=_gloss(concept), headword=concept.normalized_text,
                                                   pool=pool, order_seed=f"{user.id}:{concept.id}")
            question = build_quick_review_question(
                concept_id=concept.id, language_code=concept.language_code, sentence=sentence, target_form=target,
                correct_meaning=_gloss(concept), distractors=distractors, example_source_kind=kind,
                seed=(source_id.int ^ user.id.int) % (2 ** 32), **source,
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


def _gloss(concept) -> str:
    gloss = (concept.metadata or {}).get("sense_gloss")
    return " ".join(gloss.split()) if isinstance(gloss, str) else ""

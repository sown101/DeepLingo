"""M1 S5 Quick review: a ready-made batch of "choose the meaning" questions (policy quick_review_v1).

Due concept_to_meaning ReviewStates come first, then saved words that have no such state yet. Every
question is built here from dictionary data and one ExampleSentence, without a model, and the whole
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
    QuickReviewQuestionUnavailable,
    build_quick_review_question,
    pick_meaning_distractors,
)

logger = logging.getLogger(__name__)

MAX_DUE_CANDIDATES = 60
MAX_NEW_CANDIDATES = 40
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
                 glosses: SenseGlossSource, sessions, activities, clock=lambda: datetime.now(UTC)):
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

    def preview(self, user: CurrentUser) -> QuickReviewPreview:
        language, _ = self._languages(user)
        due, new = self._candidates(user, language)
        return QuickReviewPreview(language_code=language, due_count=len(due), new_count=len(new))

    def start(self, user: CurrentUser, *, size: int = DEFAULT_BATCH) -> VideoLearningSessionStart:
        language, support = self._languages(user)
        size = max(1, min(size, MAX_BATCH))
        due, new = self._candidates(user, language)
        pool = [(text, gloss) for text, gloss in self.glosses.sample_sense_glosses(
            language_code=language, limit=MAX_GLOSS_CANDIDATES)]
        items: list[dict] = []
        for concept, card in [*due, *((concept, None) for concept in new)]:
            if len(items) >= size:
                break
            item = self._item(user, concept, card, pool)
            if item is not None:
                items.append(item)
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

    def _candidates(self, user: CurrentUser, language: str):
        """(due concepts with their card, new concepts), both in the learning language."""
        cards = self.schedule.due_cards(user.id, now=self.clock(), limit=MAX_DUE_CANDIDATES)
        saved_ids = [UUID(str(row["concept_id"])) for row in self.saved.list_for_user(user.id)][:MAX_NEW_CANDIDATES]
        scheduled = self.schedule.scheduled_concept_ids(user.id, saved_ids) if saved_ids else set()
        known = self.known.concept_ids_for(user.id, saved_ids) if saved_ids else set()
        new_ids = [concept_id for concept_id in saved_ids if concept_id not in scheduled and concept_id not in known]
        due_ids = list(dict.fromkeys(card.concept_id for card in cards))
        concepts = {concept.id: concept for concept in self.concepts.list_by_ids([*due_ids, *new_ids])
                    if concept.language_code == language and _gloss(concept)}
        card_by_concept = {card.concept_id: card for card in reversed(cards)}  # earliest due wins
        due = [(concepts[concept_id], card_by_concept[concept_id]) for concept_id in due_ids if concept_id in concepts]
        new = [concepts[concept_id] for concept_id in new_ids if concept_id in concepts]
        return due, new

    def _item(self, user: CurrentUser, concept, card: DueReviewCard | None, pool) -> dict | None:
        examples = sorted((item for item in self.examples.list_for_concept(concept.id)
                           if item.id is not None and item.source_kind in _SOURCE_ORDER
                           and item.language_code == concept.language_code),
                          key=lambda item: _SOURCE_ORDER[item.source_kind])
        if not examples:
            return None  # every question needs a real sentence; without one the word waits
        example = examples[0]
        target = example.target_form or concept.canonical_text
        try:
            distractors = pick_meaning_distractors(correct=_gloss(concept), headword=concept.normalized_text,
                                                   pool=pool, order_seed=f"{user.id}:{concept.id}")
            question = build_quick_review_question(
                concept_id=concept.id, example_sentence_id=example.id, language_code=concept.language_code,
                sentence=example.text, target_form=target, correct_meaning=_gloss(concept), distractors=distractors,
                example_source_kind=example.source_kind.value, seed=(example.id.int ^ user.id.int) % (2 ** 32),
            )
        except QuickReviewQuestionUnavailable as exc:
            logger.info("quick review question skipped concept_id=%s reason=%s", concept.id, exc)
            return None
        item = {"concept_id": str(concept.id), "example_sentence_id": str(example.id),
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

"""Flashcards' memory rating: the learner's own "not yet / unsure / remembered" moves the FSRS schedule.

It says nothing about whether the learner can use the word: the usage ladder only changes on evidence.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.modules.activity.contracts import log_activity
from app.modules.review.application.ports import SchedulingAlgorithm
from app.modules.review.domain.models import (
    ReviewEvent,
    ReviewGrade,
    ReviewState,
    initial_review_state,
    scheduling_snapshot,
    serialize_review_event_for_insert,
)

MEMORY_GRADES = {"not_yet": ReviewGrade.AGAIN, "unsure": ReviewGrade.HARD, "remembered": ReviewGrade.GOOD}


class FlashcardRatingError(Exception):
    def __init__(self, message: str, *, status_code: int, code: str):
        super().__init__(message)
        self.status_code, self.code = status_code, code


class FlashcardRatingStore(Protocol):
    def context(self, user_id: UUID, concept_id: UUID) -> dict | None: ...

    def commit(self, user_id: UUID, concept_id: UUID, transition: dict) -> str: ...


class FlashcardRatingService:
    def __init__(self, *, store: FlashcardRatingStore, adapter: SchedulingAlgorithm, learning_log=None,
                 concept_language=None):
        self.store, self.adapter = store, adapter
        # The learning log (activity module) and the language of a word: both None = not recording.
        self.learning_log, self.concept_language = learning_log, concept_language

    def rate(self, user_id: UUID, concept_id: UUID, rating: str, client_event_id: UUID | None = None) -> datetime:
        """Returns the next review time. `client_event_id` makes a retried request log once."""
        grade = MEMORY_GRADES[rating]
        for _ in range(3):
            context = self.store.context(user_id, concept_id)
            if not context or not context.get("eligible"):
                raise FlashcardRatingError("This word is not being reviewed.", status_code=409, code="word_not_in_review")
            now = datetime.now(UTC)
            state = ReviewState(**context["review_state"]) if context.get("review_state") else None
            previous = state or initial_review_state(user_id=user_id, concept_id=concept_id, due_at=now)
            if previous.id is None:
                previous = previous.model_copy(update={"id": uuid4()})
            result = self.adapter.apply(review_state=previous, grade=grade, reviewed_at=now)
            event = ReviewEvent(
                review_state_id=previous.id, review_mode=previous.review_mode, rating=grade,
                previous_scheduling_state=scheduling_snapshot(previous),
                resulting_scheduling_state=scheduling_snapshot(result.review_state),
                reviewed_at=now, provenance="flashcard_memory")
            status = self.store.commit(user_id, concept_id, {
                "previous": scheduling_snapshot(previous), "next": scheduling_snapshot(result.review_state),
                "event": serialize_review_event_for_insert(event), "create": state is None,
            })
            if status == "applied":
                self._log(user_id, concept_id, rating, client_event_id)
                return result.review_state.due_at
            if status == "skipped":
                raise FlashcardRatingError("This word is not being reviewed.", status_code=409, code="word_not_in_review")
            if status != "conflict":
                raise RuntimeError("Unconfirmed flashcard review commit")
        raise FlashcardRatingError("Please try again.", status_code=409, code="review_changed")

    def _log(self, user_id: UUID, concept_id: UUID, rating: str, client_event_id: UUID | None) -> None:
        if self.learning_log is None or self.concept_language is None:
            return
        try:
            language = self.concept_language(concept_id)
        except Exception:
            return
        if language is None:
            return
        log_activity(self.learning_log, user_id=user_id, language_code=language,
                     client_event_id=f"flashcard:{client_event_id or uuid4()}", kind="flashcard",
                     outcome={"remembered": "correct", "unsure": "partial"}.get(rating, "incorrect"),
                     item_type="concept", item_id=str(concept_id), source_type="review_deck",
                     detail={"rating": rating})

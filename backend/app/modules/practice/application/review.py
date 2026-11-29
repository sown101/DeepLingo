"""The one review engine for words: a deck per language, any exercise type, one answer path (TARGET_DESIGN 5).

`due` builds the exercises of a review pass on the server; the client runs the pass and sends each answer to
`answer`, which grades it, moves the FSRS schedule and writes one learning-log row in one database transaction
(`v3.submit_review_answer`). A card's schedule changes at most once per pass: a second answer to the same card in
the same pass is graded and logged but leaves the schedule alone. A retried answer (same client_event_id) is
stored once and returns the stored result. Pronunciation and writing are practice only (owner decision 2026-11-14):
they are graded and logged but never move the schedule.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from app.modules.practice.domain.exercises import (
    EXERCISE_TYPES,
    FALLBACK,
    MIXED_ORDER,
    UNSCHEDULED_TYPES,
    ExerciseUnavailable,
    Graded,
    WordCard,
    generate_with_fallback,
    grade,
    grade_pronunciation,
)
from app.modules.review.contracts import (
    SELF_RATINGS,
    ReviewEvent,
    ReviewState,
    grade_for_result,
    grade_for_self_rating,
    initial_review_state,
    is_fast,
    scheduling_snapshot,
    serialize_review_event_for_insert,
)

if TYPE_CHECKING:  # concrete classes, wired in bootstrap
    from app.modules.practice.infrastructure.repositories import ReviewDeckRepository
    from app.modules.practice.infrastructure.word_cards import WordCards

logger = logging.getLogger(__name__)

MAX_CARDS = 50
MAX_COMMIT_TRIES = 3
PROVENANCE = "review_answer"


class PracticeError(Exception):
    def __init__(self, message: str, *, status_code: int, code: str):
        super().__init__(message)
        self.status_code, self.code = status_code, code


@dataclass(frozen=True)
class ReviewAnswer:
    """One answer as the client sends it: selectors and the learner's own input, never a result."""
    user_id: UUID
    concept_id: UUID
    language_code: str
    exercise_type: str
    client_event_id: str
    pass_id: str | None = None
    answer: dict[str, Any] = field(default_factory=dict)
    hint_used: bool = False
    response_ms: int | None = None
    revision: str | None = None


class ReviewService:
    def __init__(self, *, store: "ReviewDeckRepository", cards: "WordCards", adapter,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC), revision_secret: str = "",
                 read_receipt: Callable[[UUID, str], dict | None] | None = None):
        if read_receipt is not None and not revision_secret:
            raise ValueError("A signing key is required for review receipts")
        self.store, self.cards, self.adapter, self.clock = store, cards, adapter, clock
        self.read_receipt = read_receipt
        self.revision_key = hmac.digest(revision_secret.encode(), b"review-question-v1", "sha256") if revision_secret else None

    def _revision(self, user_id: UUID, card: WordCard, exercise_type: str) -> str | None:
        if self.revision_key is None:
            return None
        fields = ["concept_id", "language_code", "text", "reading"]
        if exercise_type in {"flashcard", "choice", "match", "writing", "cloze", "pronunciation"}:
            fields.append("meaning")
        if exercise_type in {"listening", "writing", "cloze"}:
            fields.append("other_forms")
        if exercise_type in {"cloze", "order"}:
            fields.append("sentence")
        data = asdict(card)
        signed = json.dumps([str(user_id), exercise_type, {field: data[field] for field in fields}], sort_keys=True,
                            separators=(",", ":"), ensure_ascii=False, default=str)
        return hmac.new(self.revision_key, signed.encode(), hashlib.sha256).hexdigest()

    # --- Reading ------------------------------------------------------------------------------------------------

    def decks(self, user_id: UUID) -> list[dict[str, Any]]:
        """Due and new cards of every language the learner has saved words in; a deck never mixes languages."""
        return sorted(self.store.deck_counts(user_id), key=lambda deck: deck["language_code"])

    def due(self, user_id: UUID, language_code: str, *, mode: str = "mixed", limit: int = 20,
            concept_ids: list[UUID] | None = None, types: list[str] | None = None) -> dict[str, Any]:
        """Due cards first, then new cards (newest save first); with `concept_ids`, exactly those saved words.

        With `types` (the notebook's review settings) the cards take those types in turn; a card that cannot make
        its type tries the other chosen types and is left out when none fits.
        """
        if mode != "mixed" and mode not in EXERCISE_TYPES:
            raise PracticeError("Unknown exercise type.", status_code=422, code="exercise_type_invalid")
        chosen = tuple(dict.fromkeys(types or ()))
        if any(kind not in EXERCISE_TYPES for kind in chosen):
            raise PracticeError("Unknown exercise type.", status_code=422, code="exercise_type_invalid")
        limit = max(1, min(limit, MAX_CARDS))
        rows = self.store.deck_cards(user_id, language_code, limit=limit, concept_ids=concept_ids)
        counts = next((deck for deck in self.store.deck_counts(user_id) if deck["language_code"] == language_code),
                      {"due_count": 0, "new_count": 0})
        candidates = chosen or (MIXED_ORDER if mode == "mixed" else (mode, *FALLBACK))
        # Flashcards always generate, so their fallback never needs the pools.
        if not chosen and mode == "flashcard":
            candidates = ("flashcard",)
        cards = self.cards.cards(user_id, language_code, [row["concept_id"] for row in rows],
                                 include_examples=any(kind in {"order", "cloze"} for kind in candidates))
        meaning_needed = "choice" in candidates
        listening_needed = "listening" in candidates
        pools = {
            "meaning_pool": self.cards.meaning_pool(user_id, language_code) if cards and meaning_needed else [],
            "word_pool": ([card.text for card in cards.values()] + self.cards.word_pool(language_code)
                          if cards and listening_needed else []),
        }
        views = []
        for row in rows:
            card = cards.get(row["concept_id"])
            if card is None or card.language_code != language_code:
                continue
            seed = f"{user_id}:{card.concept_id}"
            try:
                if chosen:
                    wanted = chosen[len(views) % len(chosen)]
                    exercise = generate_with_fallback(wanted, card, fallback=chosen, seed=seed, **pools)
                else:
                    wanted = mode if mode != "mixed" else MIXED_ORDER[len(views) % len(MIXED_ORDER)]
                    exercise = generate_with_fallback(wanted, card, seed=seed, **pools)
            except ExerciseUnavailable:
                continue
            listening = exercise.type == "listening"
            views.append({"concept_id": card.concept_id, "text": "…" if listening else card.text,
                          "reading": None if listening else card.reading,
                          "revision": self._revision(user_id, card, exercise.type),
                          "is_new": bool(row["is_new"]), "due_at": row.get("due_at"),
                          "exercise": {"type": exercise.type, "prompt": exercise.prompt}})
        return {"language_code": language_code, "due_count": int(counts["due_count"]),
                "new_count": int(counts["new_count"]), "cards": views}

    def card(self, user_id: UUID, concept_id: UUID) -> WordCard:
        """A saved word of the learner in any language (for its audio); 404 when it is not theirs."""
        context = self.store.answer_context(user_id, concept_id, None) or {}
        language = context.get("language_code")
        found = self.cards.cards(user_id, language, [concept_id], include_examples=False).get(concept_id) if (
            context.get("eligible") and language) else None
        if found is None:
            raise PracticeError("This word is not being reviewed.", status_code=404, code="word_not_in_review")
        return found

    # --- Answering ----------------------------------------------------------------------------------------------

    def answer(self, request: ReviewAnswer) -> dict[str, Any]:
        if request.exercise_type not in EXERCISE_TYPES or request.exercise_type == "pronunciation":
            raise PracticeError("Unknown exercise type.", status_code=422, code="exercise_type_invalid")
        if request.exercise_type == "flashcard" and request.answer.get("rating") not in SELF_RATINGS:
            raise PracticeError("Choose how well you remembered the word.", status_code=422,
                                code="flashcard_rating_required")
        previous = self.replay(request)
        if previous is not None:
            return previous
        card = self._card(request)
        self._require_revision(request, card)
        try:
            graded = grade(request.exercise_type, card, request.answer)
        except ExerciseUnavailable as exc:
            raise PracticeError("This exercise is not available for this word.", status_code=409,
                                code="exercise_unavailable") from exc
        return self._commit(request, card, graded)

    def rate_memory(self, user_id: UUID, concept_id: UUID, rating: str, client_event_id: str):
        """The notebook flashcard ("not yet / unsure / remembered") as a flashcard answer outside any pass;
        returns the next review time."""
        context = self.store.answer_context(user_id, concept_id, None) or {}
        if not context.get("eligible") or not context.get("language_code"):
            raise PracticeError("This word is not being reviewed.", status_code=409, code="word_not_in_review")
        if rating not in SELF_RATINGS:
            raise PracticeError("Choose how well you remembered the word.", status_code=422,
                                code="flashcard_rating_required")
        request = ReviewAnswer(user_id=user_id, concept_id=concept_id, language_code=context["language_code"],
                               exercise_type="flashcard", client_event_id=client_event_id, answer={"rating": rating})
        previous = self.replay(request)
        if previous is not None:
            return previous["next_review_at"]
        card = self._card(request)
        result = self._commit(request, card, grade("flashcard", card, request.answer), initial_context=context)
        return result["next_review_at"]

    def answer_pronunciation(self, request: ReviewAnswer, *, band: str, score: float,
                             assessment: dict[str, Any] | None = None, card: WordCard | None = None) -> dict[str, Any]:
        """Store scores and feedback linked to the same card used as the reference."""
        card = card or self.pronunciation_card(request)
        return self._commit(request, card, grade_pronunciation(card, band=band, score=score, assessment=assessment))

    def latest_pronunciation(self, user_id: UUID, concept_id: UUID) -> dict[str, Any] | None:
        """The learner's most recent pronunciation result for a word, from the learning log."""
        return self.store.latest_pronunciation(user_id, concept_id)

    def pronunciation_card(self, request: ReviewAnswer) -> WordCard:
        card = self._card(request)
        if request.pass_id is not None or request.revision is not None:
            self._require_revision(request, card)
        return card

    def _require_revision(self, request: ReviewAnswer, card: WordCard) -> None:
        if self.revision_key is None and request.revision is None:
            return
        expected = self._revision(request.user_id, card, request.exercise_type)
        if not expected or not request.revision or not hmac.compare_digest(expected, request.revision):
            raise PracticeError("This exercise changed. Reload the review.", status_code=409,
                                code="review_exercise_changed")

    def replay(self, request: ReviewAnswer) -> dict[str, Any] | None:
        if self.read_receipt is None:
            return None
        row = self.read_receipt(request.user_id, f"review:{request.client_event_id}")
        return self._receipt_view(request, row) if row is not None else None

    def _receipt_key(self, request: ReviewAnswer) -> str:
        data = json.dumps(asdict(request), sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
        return hmac.digest(self.revision_key, b"review-receipt-v1:" + data.encode(), "sha256").hex()

    def _receipt_view(self, request: ReviewAnswer, row: dict) -> dict[str, Any]:
        receipt = row.get("review_receipt")
        key = receipt.get("fingerprint") if isinstance(receipt, dict) else None
        if not isinstance(key, str) or not hmac.compare_digest(key, self._receipt_key(request)):
            # A receipt predating this migration cannot prove which answer was graded.
            raise PracticeError("This answer ID was already used.", status_code=409, code="review_event_conflict")
        detail = row["detail"]
        return self._view(request, outcome=row["outcome"], correct=detail["correct"],
                          grade=detail["grade"], scheduled=detail["scheduled"], next_review_at=detail["next_review_at"],
                          expected=receipt["expected"], assessment=detail.get("assessment"), duplicate=True)

    def _card(self, request: ReviewAnswer) -> WordCard:
        cards = self.cards.cards(request.user_id, request.language_code, [request.concept_id],
                                 include_examples=request.exercise_type in {"cloze", "order"})
        card = cards.get(request.concept_id)
        if card is None or card.language_code != request.language_code:
            raise PracticeError("This word is not being reviewed.", status_code=409, code="word_not_in_review")
        return card

    def _grade(self, request: ReviewAnswer, graded: Graded, context: dict[str, Any]):
        if request.exercise_type == "flashcard":
            return grade_for_self_rating(str(request.answer.get("rating")))
        last = context.get("last_result") or {}
        return grade_for_result(correct=graded.correct, hint_used=request.hint_used or graded.outcome == "partial",
                                fast=is_fast(request.response_ms),
                                previous_fast_correct=last.get("outcome") == "correct" and last.get("fast") is True)

    def _commit(self, request: ReviewAnswer, card: WordCard, graded: Graded, *,
                initial_context: dict[str, Any] | None = None) -> dict[str, Any]:
        event_id = f"review:{request.client_event_id}"
        review_detail = dict(graded.detail)
        if self.read_receipt is None and len(graded.expected.encode("utf-8")) <= 300:
            review_detail["expected"] = graded.expected
        if request.revision is not None:
            review_detail["revision"] = request.revision
        context = initial_context
        for _ in range(MAX_COMMIT_TRIES):
            if context is None:
                context = self.store.answer_context(request.user_id, card.concept_id, request.pass_id) or {}
            review_grade = self._grade(request, graded, context)
            transition, now = None, self.clock()
            if (context.get("eligible") and not context.get("scheduled_in_pass")
                    and request.exercise_type not in UNSCHEDULED_TYPES):
                transition = self._transition(request.user_id, card.concept_id, context, review_grade, now)
            fast = graded.correct and is_fast(request.response_ms)
            log = {"client_event_id": event_id, "language_code": card.language_code, "kind": request.exercise_type,
                   "outcome": graded.outcome, "score": graded.score, "source_id": request.pass_id,
                   "detail": {**review_detail, "grade": review_grade.value, "correct": graded.correct,
                              "hint": request.hint_used, "fast": fast}}
            if self.read_receipt is not None:
                log["receipt"] = {"fingerprint": self._receipt_key(request), "expected": graded.expected}
            stored = self.store.submit_answer(request.user_id, card.concept_id, transition, log)
            status = stored.get("status")
            if status == "conflict":
                context = None
                continue
            if status == "event_conflict":
                raise PracticeError("This answer ID was already used.", status_code=409, code="review_event_conflict")
            if status == "voice_consent_required":
                raise PracticeError("Voice processing requires your consent.", status_code=409,
                                    code="voice_consent_required")
            if status == "skipped":
                raise PracticeError("This word is not being reviewed.", status_code=409, code="word_not_in_review")
            if status == "duplicate":
                if self.read_receipt is not None:
                    return self._receipt_view(request, stored)
                detail = stored.get("detail") or {}
                return self._view(request, outcome=stored.get("outcome"), correct=bool(detail.get("correct")),
                                  grade=detail.get("grade"), scheduled=bool(detail.get("scheduled")),
                                  next_review_at=detail.get("next_review_at"), expected=detail.get("expected", graded.expected),
                                  assessment=detail.get("assessment"), duplicate=True)
            if status not in {"applied", "graded"}:
                raise RuntimeError("Unconfirmed review answer commit")
            return self._view(request, outcome=graded.outcome, correct=graded.correct, grade=review_grade.value,
                              scheduled=status == "applied", next_review_at=stored.get("next_review_at"),
                              expected=graded.expected, assessment=review_detail.get("assessment"), duplicate=False)
        raise PracticeError("Please try again.", status_code=409, code="review_changed")

    def _transition(self, user_id: UUID, concept_id: UUID, context: dict[str, Any], review_grade,
                    now: datetime) -> dict[str, Any]:
        state = ReviewState(**context["review_state"]) if context.get("review_state") else None
        previous = state or initial_review_state(user_id=user_id, concept_id=concept_id, due_at=now)
        if previous.id is None:
            previous = previous.model_copy(update={"id": uuid4()})
        result = self.adapter.apply(review_state=previous, grade=review_grade, reviewed_at=now)
        event = ReviewEvent(review_state_id=previous.id, review_mode=previous.review_mode, rating=review_grade,
                            previous_scheduling_state=scheduling_snapshot(previous),
                            resulting_scheduling_state=scheduling_snapshot(result.review_state),
                            reviewed_at=now, provenance=PROVENANCE)
        return {"previous": scheduling_snapshot(previous), "next": scheduling_snapshot(result.review_state),
                "event": serialize_review_event_for_insert(event), "create": state is None}

    @staticmethod
    def _view(request: ReviewAnswer, **fields) -> dict[str, Any]:
        return {"client_event_id": request.client_event_id, "concept_id": request.concept_id,
                "exercise_type": request.exercise_type, **fields}

# app/features/vocabulary/service.py
from typing import Optional
from app.features.vocabulary.repository import (
    WordGroupRepository, SavedWordRepository,
    FlashcardRepository, VocabularyMasterRepository,
)
from app.features.vocabulary.schemas import (
    SaveWordRequest, SaveWordResponse,
    WordGroupCreate, WordGroupUpdate, WordGroupResponse,
    FSRSRatingRequest, FSRSRatingResponse, DueCardsResponse,
)
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)


class VocabularyService:

    def __init__(self):
        self.groups  = WordGroupRepository()
        self.words   = SavedWordRepository()
        self.cards   = FlashcardRepository()
        self.vocab   = VocabularyMasterRepository()

    # ── WORD GROUPS ───────────────────────────────────────────────────────

    async def get_groups(self, user_id: str) -> list[WordGroupResponse]:
        rows = self.groups.get_all(user_id)
        return [WordGroupResponse(**r) for r in rows]

    async def create_group(
        self, user_id: str, data: WordGroupCreate
    ) -> WordGroupResponse:
        row = self.groups.create(user_id, {
            "name": data.name, "emoji": data.emoji,
            "color": data.color, "description": data.description,
            "language": data.language,
        })
        return WordGroupResponse(**row)

    async def update_group(
        self, group_id: str, user_id: str, data: WordGroupUpdate
    ) -> WordGroupResponse:
        payload = {k: v for k, v in data.model_dump().items() if v is not None}
        row = self.groups.update(group_id, user_id, payload)
        return WordGroupResponse(**row)

    async def delete_group(self, group_id: str, user_id: str):
        self.groups.delete(group_id, user_id)

    # ── SAVED WORDS ───────────────────────────────────────────────────────

    async def save_word(
        self, user_id: str, req: SaveWordRequest
    ) -> SaveWordResponse:
        # 1. Tìm vocab_id nếu có trong vocabulary_master
        vocab_id = None
        vm = self.vocab.find(req.word, req.language)
        if vm:
            vocab_id = vm["id"]

        # 2. Tìm hoặc tạo saved_word
        already_existed = False
        existing = self.words.find(user_id, req.word, req.language)
        if existing:
            already_existed = True
            saved_word_id = existing["id"]
        else:
            row = self.words.create({
                "user_id": user_id, "word": req.word,
                "language": req.language, "vocab_id": vocab_id,
                "video_id": req.video_id, "subtitle_id": req.subtitle_id,
                "clip_start": req.clip_start, "clip_end": req.clip_end,
                "sentence_context": req.sentence_context,
                "definition_snapshot": req.definition_snapshot or {},
                "pinyin_snapshot": req.pinyin_snapshot, "note": req.note,
            })
            saved_word_id = row["id"]

        # 3. Lấy flashcard id (trigger auto-create)
        fc = self.cards.get_by_saved_word(saved_word_id)
        flashcard_id = fc["id"] if fc else ""

        # 4. Thêm vào nhóm nếu có
        added_to_groups = []
        for gid in req.group_ids:
            self.words.add_to_group(saved_word_id, gid)
            added_to_groups.append(gid)

        return SaveWordResponse(
            saved_word_id=saved_word_id,
            flashcard_id=flashcard_id,
            added_to_groups=added_to_groups,
            already_existed=already_existed,
        )

    async def get_saved_words(
        self,
        user_id: str,
        language: Optional[str] = None,
        group_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        return self.words.list(user_id, language, group_id, limit, offset)

    async def delete_saved_word(self, saved_word_id: str, user_id: str):
        self.words.delete(saved_word_id, user_id)

    async def add_to_group(self, saved_word_id: str, group_id: str):
        self.words.add_to_group(saved_word_id, group_id)

    async def remove_from_group(self, saved_word_id: str, group_id: str):
        self.words.remove_from_group(saved_word_id, group_id)

    # ── FSRS ─────────────────────────────────────────────────────────────

    async def get_due_cards(
        self,
        user_id: str,
        group_id: Optional[str] = None,
        limit: int = 20,
    ) -> DueCardsResponse:
        cards = self.cards.get_due(user_id, group_id, limit)
        new_count = sum(1 for c in cards if int(c.get("fsrs_reps") or 0) == 0)
        return DueCardsResponse(cards=cards, total_due=len(cards), new_cards=new_count)

    async def get_smart_groups(self, user_id: str) -> list[dict]:
        return self.groups.get_smart(user_id)

    async def rate_card(
        self, user_id: str, req: FSRSRatingRequest
    ) -> FSRSRatingResponse:
        from fsrs import Scheduler, Card, Rating, State
        from datetime import timezone

        fc = self.cards.get_by_id(req.flashcard_id)
        if not fc:
            raise ValueError(f"Flashcard {req.flashcard_id} not found")

        fsrs = Scheduler()
        card = Card()
        card.stability      = max(0.1, float(fc.get("fsrs_stability") or 1.0))
        card.difficulty     = max(0.1, float(fc.get("fsrs_difficulty") or 5.0))
        card.elapsed_days   = int(fc.get("fsrs_elapsed_days")   or 0)
        card.scheduled_days = int(fc.get("fsrs_scheduled_days") or 0)
        card.reps           = int(fc.get("fsrs_reps")   or 0)
        card.lapses         = int(fc.get("fsrs_lapses") or 0)
        card.state          = _state_from_str(fc.get("fsrs_state", "new"))

        due_str = fc.get("fsrs_due")
        if due_str:
            try:
                card.due = datetime.fromisoformat(due_str.replace("Z", "+00:00"))
            except Exception:
                card.due = datetime.now(timezone.utc)
        else:
            card.due = datetime.now(timezone.utc)

        rating_map = {1: Rating.Again, 2: Rating.Hard, 3: Rating.Good, 4: Rating.Easy}
        rating = rating_map.get(req.rating, Rating.Good)

        scheduled_card, review_log = fsrs.review_card(card, rating)
        now = datetime.now(timezone.utc)

        # interval_days: scheduled_days nếu >= 1, ngược lại tính từ due - now
        interval_days = scheduled_card.scheduled_days
        if interval_days == 0:
            diff_min = int((scheduled_card.due - now).total_seconds() / 60)
            interval_days = 0  # intraday, dùng label riêng

        # Human-readable label: "10p" / "4h" / "3 ngày"
        diff = scheduled_card.due - now
        total_min = max(0, int(diff.total_seconds() / 60))
        if total_min < 60:
            next_label = f"{total_min}p" if total_min > 0 else "< 1p"
        elif total_min < 1440:
            next_label = f"{total_min // 60}h"
        else:
            next_label = f"{total_min // 1440} ngày"

        self.cards.update_fsrs(req.flashcard_id, {
            "fsrs_stability":      round(scheduled_card.stability, 4),
            "fsrs_difficulty":     round(scheduled_card.difficulty, 4),
            "fsrs_elapsed_days":   scheduled_card.elapsed_days,
            "fsrs_scheduled_days": scheduled_card.scheduled_days,
            "fsrs_reps":           scheduled_card.reps,
            "fsrs_lapses":         scheduled_card.lapses,
            "fsrs_state":          scheduled_card.state.name.lower(),
            "fsrs_due":            scheduled_card.due.isoformat(),
            "last_reviewed_at":    now.isoformat(),
        })
        self.cards.save_review({
            "flashcard_id":    req.flashcard_id,
            "user_id":         user_id,
            "rating":          req.rating,
            "review_mode":     req.review_mode,
            "user_input":      req.user_input,
            "is_correct":      req.is_correct,
            "stability_after":  round(scheduled_card.stability, 4),
            "difficulty_after": round(scheduled_card.difficulty, 4),
            "due_after":        scheduled_card.due.isoformat(),
        })

        return FSRSRatingResponse(
            flashcard_id=req.flashcard_id,
            next_due=scheduled_card.due,
            new_state=scheduled_card.state.name.lower(),
            stability=round(scheduled_card.stability, 4),
            difficulty=round(scheduled_card.difficulty, 4),
            interval_days=interval_days,
            next_review_label=next_label,
        )


def _state_from_str(s: str):
    from fsrs import State
    return {
        "new":        State.Learning,
        "learning":   State.Learning,
        "review":     State.Review,
        "relearning": State.Relearning,
    }.get((s or "new").lower(), State.Learning)
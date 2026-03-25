# app/features/vocabulary/repository.py
from app.db.supabase import supabase as sb
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class WordGroupRepository:

    def get_all(self, user_id: str) -> list[dict]:
        res = sb.table("word_groups") \
            .select("*") \
            .eq("user_id", user_id) \
            .order("created_at") \
            .execute()
        return res.data or []

    def create(self, user_id: str, data: dict) -> dict:
        res = sb.table("word_groups") \
            .insert({"user_id": user_id, **data}) \
            .execute()
        return res.data[0]

    def update(self, group_id: str, user_id: str, data: dict) -> dict:
        res = sb.table("word_groups") \
            .update(data) \
            .eq("id", group_id) \
            .eq("user_id", user_id) \
            .execute()
        return res.data[0]

    def delete(self, group_id: str, user_id: str):
        sb.table("word_groups") \
            .delete() \
            .eq("id", group_id) \
            .eq("user_id", user_id) \
            .execute()

    def get_smart(self, user_id: str) -> list[dict]:
        res = sb.table("v_smart_groups") \
            .select("*") \
            .eq("user_id", user_id) \
            .execute()
        return res.data or []


class SavedWordRepository:

    def find(self, user_id: str, word: str, language: str) -> Optional[dict]:
        try:
            res = sb.table("saved_words") \
                .select("id") \
                .eq("user_id", user_id) \
                .eq("word", word) \
                .eq("language", language) \
                .single() \
                .execute()
            return res.data
        except Exception:
            return None

    def create(self, data: dict) -> dict:
        res = sb.table("saved_words").insert(data).execute()
        return res.data[0]

    def list(
        self,
        user_id: str,
        language: Optional[str] = None,
        group_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        if group_id:
            res = sb.table("word_group_members") \
                .select("saved_words(*, flashcards(id, fsrs_state, fsrs_due))") \
                .eq("group_id", group_id) \
                .range(offset, offset + limit - 1) \
                .execute()
            return [r["saved_words"] for r in (res.data or [])]

        q = sb.table("saved_words") \
            .select("*, flashcards(id, fsrs_state, fsrs_due)") \
            .eq("user_id", user_id) \
            .order("created_at", desc=True) \
            .range(offset, offset + limit - 1)
        if language:
            q = q.eq("language", language)
        return q.execute().data or []

    def delete(self, saved_word_id: str, user_id: str):
        sb.table("saved_words") \
            .delete() \
            .eq("id", saved_word_id) \
            .eq("user_id", user_id) \
            .execute()

    def add_to_group(self, saved_word_id: str, group_id: str):
        try:
            sb.table("word_group_members").insert({
                "group_id": group_id,
                "saved_word_id": saved_word_id,
            }).execute()
        except Exception:
            pass  # đã có → bỏ qua

    def remove_from_group(self, saved_word_id: str, group_id: str):
        sb.table("word_group_members") \
            .delete() \
            .eq("group_id", group_id) \
            .eq("saved_word_id", saved_word_id) \
            .execute()


class FlashcardRepository:

    def get_by_saved_word(
        self, saved_word_id: str, direction: str = "word_to_meaning"
    ) -> Optional[dict]:
        try:
            res = sb.table("flashcards") \
                .select("*") \
                .eq("saved_word_id", saved_word_id) \
                .eq("card_direction", direction) \
                .single() \
                .execute()
            return res.data
        except Exception:
            return None

    def get_by_id(self, flashcard_id: str) -> Optional[dict]:
        try:
            res = sb.table("flashcards") \
                .select("*") \
                .eq("id", flashcard_id) \
                .single() \
                .execute()
            return res.data
        except Exception:
            return None

    def get_due(
        self,
        user_id: str,
        group_id: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict]:
        res = sb.rpc("get_due_flashcards", {
            "p_user_id": user_id,
            "p_group_id": group_id,
            "p_limit": limit,
        }).execute()
        return res.data or []

    def update_fsrs(self, flashcard_id: str, data: dict):
        sb.table("flashcards") \
            .update(data) \
            .eq("id", flashcard_id) \
            .execute()

    def save_review(self, data: dict):
        sb.table("flashcard_reviews").insert(data).execute()


class VocabularyMasterRepository:
    """Tra từ trong vocabulary_master (CC-CEDICT, JMdict, ...)"""

    def find(self, word: str, language: str) -> Optional[dict]:
        try:
            res = sb.table("vocabulary_master") \
                .select("*") \
                .eq("word", word) \
                .eq("language", language) \
                .single() \
                .execute()
            return res.data
        except Exception:
            return None

    def upsert(self, data: dict) -> dict:
        res = sb.table("vocabulary_master") \
            .upsert(data, on_conflict="word,language") \
            .execute()
        return res.data[0]

    def search(self, query: str, language: str, limit: int = 10) -> list[dict]:
        res = sb.table("vocabulary_master") \
            .select("word, pronunciation, definitions, hsk_level, jlpt_level") \
            .eq("language", language) \
            .ilike("word", f"{query}%") \
            .limit(limit) \
            .execute()
        return res.data or []
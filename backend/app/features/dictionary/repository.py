# app/features/dictionary/repository.py
from app.db.supabase import supabase as sb
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class DictionaryRepository:
    """
    Read/write vocabulary_master — dùng làm cache cho API calls ngoài.
    Dictionary không có bảng riêng, dùng chung vocabulary_master.
    """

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

    def save_cache(self, data: dict):
        """Cache kết quả từ API ngoài vào vocabulary_master."""
        try:
            sb.table("vocabulary_master") \
                .upsert(data, on_conflict="word,language") \
                .execute()
        except Exception as e:
            logger.warning(f"Cache save failed: {e}")

    def search_autocomplete(
        self, query: str, language: str, limit: int = 8
    ) -> list[dict]:
        """Gợi ý từ khi user đang gõ search."""
        res = sb.table("vocabulary_master") \
            .select("word, pronunciation, definitions") \
            .eq("language", language) \
            .ilike("word", f"{query}%") \
            .limit(limit) \
            .execute()
        return res.data or []

    def find_in_videos(
        self, word: str, language: str, limit: int = 5
    ) -> list[dict]:
        """Tìm các video có chứa từ này trong subtitle."""
        try:
            res = sb.rpc("find_word_in_videos", {
                "p_word": word,
                "p_language": language,
                "p_limit": limit,
            }).execute()
            return res.data or []
        except Exception as e:
            logger.error(f"find_word_in_videos error: {e}")
            return []
"""
subtitle_service.py  –  SubtitleService

Cache logic (không có cột ai_analyzed trong DB):
  - Câu đã analyzed = vocabulary->'words' có phần tử.
  - explain_segment(): check cache → nếu có vocab rồi thì dùng luôn,
    không gọi AI. Nếu chưa → gọi AI → lưu DB.
  - DB trigger trg_subtitle_ai_update tự set ai_ready sau khi UPDATE vocab.
"""

from app.features.subtitles.repository import SubtitleRepository
from app.features.subtitles.schemas import (
    SubtitleSegment,
    SubtitlesResponse,
    VocabularyWrapper,
    GrammarNotesWrapper,
)
from app.services.ai.nlp.gemini_service import GeminiService
from app.workers.video_processor import analyze_subtitle_ondemand
from typing import List, Optional, Dict
import logging

logger = logging.getLogger(__name__)


class SubtitleService:

    def __init__(self):
        self.repo = SubtitleRepository()
        self.ai = GeminiService()

    # ──────────────────────────────────────────────────────────────────────────
    # JSONB normalization
    # ──────────────────────────────────────────────────────────────────────────

    def _normalize(self, sub: dict) -> dict:
        """Normalize subtitle row từ DB sang Pydantic-compatible format."""

        # vocabulary
        vocab = sub.get("vocabulary")
        if isinstance(vocab, dict) and "words" in vocab:
            sub["vocabulary"] = vocab
        elif isinstance(vocab, list):
            sub["vocabulary"] = {"words": vocab}
        else:
            sub["vocabulary"] = {"words": []}

        # grammar_notes
        grammar = sub.get("grammar_notes")
        if isinstance(grammar, dict) and "notes" in grammar:
            sub["grammar_notes"] = grammar
        elif isinstance(grammar, list):
            sub["grammar_notes"] = {"notes": grammar}
        else:
            sub["grammar_notes"] = {"notes": []}

        # translations / romanizations
        if not isinstance(sub.get("translations"), dict):
            sub["translations"] = {}
        if not isinstance(sub.get("romanizations"), dict):
            sub["romanizations"] = {}

        # sentence_structure
        ss = sub.get("sentence_structure")
        if not isinstance(ss, dict) or not ss:
            sub["sentence_structure"] = None
        else:
            ss.setdefault("pattern", None)
            sub["sentence_structure"] = ss

        sub.setdefault("has_slang", False)
        sub.setdefault("has_idiom", False)
        sub.setdefault("has_grammar_error", False)
        sub.setdefault("difficulty_level", None)
        sub.setdefault("word_count", None)
        sub.setdefault("speaking_rate", None)

        return sub

    def _is_analyzed(self, sub: dict) -> bool:
        """
        Kiểm tra câu đã được AI phân tích chưa.
        Thay thế cho cột ai_analyzed (không tồn tại trong DB).
        """
        vocab = sub.get("vocabulary") or {}
        words = vocab.get("words", []) if isinstance(vocab, dict) else []
        return len(words) > 0

    # ──────────────────────────────────────────────────────────────────────────
    # Get subtitles (cho video player)
    # ──────────────────────────────────────────────────────────────────────────

    async def get_subtitles(
        self,
        video_id: str,
        start_time: float = None,
        end_time: float = None,
        language: str = None,
    ) -> SubtitlesResponse:
        """
        Lấy toàn bộ subtitles của video từ DB.
        Trả về ngay, không gọi AI.
        """
        subtitles_data = await self.repo.get_by_video(video_id, start_time, end_time)

        segments: List[SubtitleSegment] = []
        available_langs: set = set()
        has_any_romanization = False

        for sub in subtitles_data:
            try:
                sub = self._normalize(sub)
                if sub.get("translations"):
                    available_langs.update(sub["translations"].keys())
                if sub.get("romanizations"):
                    has_any_romanization = True
                segments.append(SubtitleSegment(**sub))
            except Exception as e:
                logger.error(f"Subtitle parse error: {e} | id={sub.get('id')}")

        duration = max((s.end_time for s in segments), default=0.0)

        return SubtitlesResponse(
            video_id=video_id,
            total_segments=len(segments),
            duration=duration,
            segments=segments,
            available_translations=sorted(available_langs),
            has_romanization=has_any_romanization,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # On-demand: Giải thích 1 câu khi user bấm
    # ──────────────────────────────────────────────────────────────────────────

    async def explain_segment(
        self,
        subtitle_id: str,
        user_question: Optional[str] = None,
        user_language: str = "vi",
        source_language: str = "en",
        force_refresh: bool = False,
    ) -> dict:
        """
        Giải thích chi tiết 1 câu subtitle.

        Cache: nếu vocabulary->'words' đã có dữ liệu và không force_refresh
               → trả về data đã cache, không gọi AI.
        Nếu chưa → gọi AI → lưu kết quả vào DB (cache vĩnh viễn).

        Args:
            subtitle_id:    ID của subtitle
            user_question:  Câu hỏi cụ thể của user (optional)
            user_language:  Ngôn ngữ giải thích
            source_language: Ngôn ngữ gốc của câu
            force_refresh:  Bỏ qua cache, gọi AI lại
        """
        subtitle = await self.repo.get_by_id(subtitle_id)
        if not subtitle:
            raise ValueError("Subtitle not found")

        subtitle = self._normalize(subtitle)

        # ── Cache hit ─────────────────────────────────────────────────────
        if self._is_analyzed(subtitle) and not force_refresh:
            logger.info(f"[subtitle:{subtitle_id}] ✅ Cache hit")
            return self._build_response_from_cache(subtitle)

        # ── Cache miss → gọi AI ───────────────────────────────────────────
        logger.info(
            f"[subtitle:{subtitle_id}] 🔍 On-demand "
            f"| source={source_language} user={user_language}"
        )

        explanation = await self.ai.explain_sentence(
            text=subtitle["text"],
            source_language=source_language,
            user_language=user_language,
            context=user_question,
            include_structure=True,
            include_pronunciation=True,
        )

        # ── Lưu vào DB ───────────────────────────────────────────────────
        # Map từ explain format → subtitle format
        vocab_words = [
            {
                "word": v.get("word", ""),
                "meaning": v.get("meaning"),
                "type": v.get("type"),
                "pronunciation": None,
                "romanization": None,
                "example": v.get("usage_note"),
            }
            for v in explanation.get("key_vocabulary", [])
            if v.get("word")
        ]
        grammar_notes = [
            {
                "type": g.get("point", "grammar_point"),
                "word": None,
                "note": g.get("explanation"),
                "correction": None,
                "severity": "info",
            }
            for g in explanation.get("grammar_points", [])
        ]

        # Validate difficulty
        from app.workers.video_processor import _validate_difficulty
        difficulty = _validate_difficulty(
            explanation.get("difficulty_level"), source_language
        )

        # Merge romanization
        from app.workers.video_processor import get_romanization_system
        existing_rom: dict = subtitle.get("romanizations") or {}
        rom_system = get_romanization_system(source_language)
        pron_guide = explanation.get("pronunciation_guide") or {}
        if rom_system and pron_guide.get("full_sentence_pronunciation"):
            existing_rom[rom_system] = pron_guide["full_sentence_pronunciation"]

        try:
            from app.db.supabase import supabase
            if supabase:
                supabase.table("subtitles").update({
                    "vocabulary": {"words": vocab_words},
                    "grammar_notes": {"notes": grammar_notes},
                    "sentence_structure": explanation.get("sentence_structure"),
                    "romanizations": existing_rom,
                    "difficulty_level": difficulty,
                    # DB trigger trg_subtitle_ai_update sẽ tự set ai_ready
                }).eq("id", subtitle_id).execute()
                logger.info(f"[subtitle:{subtitle_id}] ✅ Cached to DB")
        except Exception as e:
            logger.warning(f"[subtitle:{subtitle_id}] Cache write failed: {e}")

        return {
            "subtitle_id": subtitle_id,
            "original_text": subtitle["text"],
            "translations": subtitle.get("translations", {}),
            "romanizations": existing_rom,
            "explanation": explanation,
            "from_cache": False,
        }

    def _build_response_from_cache(self, subtitle: dict) -> dict:
        """Build response từ data đã cache trong DB."""
        vocab_data = subtitle.get("vocabulary", {})
        grammar_data = subtitle.get("grammar_notes", {})
        return {
            "subtitle_id": subtitle.get("id"),
            "original_text": subtitle["text"],
            "translations": subtitle.get("translations", {}),
            "romanizations": subtitle.get("romanizations", {}),
            "explanation": {
                # Các field chi tiết của explain_sentence không được cache
                # User sẽ thấy vocab/grammar từ DB
                "simple_explanation": None,
                "detailed_breakdown": None,
                "key_vocabulary": [
                    {
                        "word": w.get("word"),
                        "meaning": w.get("meaning"),
                        "type": w.get("type"),
                        "usage_note": w.get("example"),
                    }
                    for w in (
                        vocab_data.get("words", [])
                        if isinstance(vocab_data, dict) else []
                    )
                ],
                "grammar_points": [
                    {
                        "point": n.get("type"),
                        "explanation": n.get("note"),
                        "example": None,
                    }
                    for n in (
                        grammar_data.get("notes", [])
                        if isinstance(grammar_data, dict) else []
                    )
                ],
                "sentence_structure": subtitle.get("sentence_structure"),
                "difficulty_level": subtitle.get("difficulty_level"),
                "cultural_context": None,
                "similar_expressions": [],
                "usage_tips": None,
                "common_mistakes": None,
            },
            "from_cache": True,
        }

    # ──────────────────────────────────────────────────────────────────────────
    # Trigger on-demand analysis (Celery async)
    # ──────────────────────────────────────────────────────────────────────────

    async def trigger_analysis(
        self,
        subtitle_id: str,
        user_language: str = "vi",
    ) -> dict:
        """
        Kích hoạt phân tích 1 câu bằng Celery (fire-and-forget).
        Dùng khi muốn pre-warm 1 câu mà không chờ kết quả.
        """
        task = analyze_subtitle_ondemand.delay(
            subtitle_id=subtitle_id,
            user_language=user_language,
        )
        return {"task_id": task.id, "subtitle_id": subtitle_id, "status": "queued"}

    # ──────────────────────────────────────────────────────────────────────────
    # Query helpers
    # ──────────────────────────────────────────────────────────────────────────

    async def get_segment_by_time(
        self,
        video_id: str,
        timestamp: float,
    ) -> Optional[SubtitleSegment]:
        """Lấy subtitle đang hiển thị tại timestamp."""
        subtitles = await self.repo.get_by_video(video_id)
        for sub in subtitles:
            if sub["start_time"] <= timestamp <= sub["end_time"]:
                return SubtitleSegment(**self._normalize(sub))
        return None

    async def search_subtitles(
        self,
        video_id: str,
        query: str,
        language: str = None,
    ) -> List[SubtitleSegment]:
        """Tìm kiếm subtitle theo text."""
        results = await self.repo.search_by_text(video_id, query)
        segments = []
        for sub in results:
            try:
                segments.append(SubtitleSegment(**self._normalize(sub)))
            except Exception as e:
                logger.error(f"search_subtitles parse error: {e}")
        return segments

    async def get_learning_highlights(self, video_id: str) -> dict:
        """Lấy các câu có slang/idiom/lỗi ngữ pháp (từ DB indexed columns)."""
        slang  = await self.repo.get_flagged_segments(video_id, "slang")
        idioms = await self.repo.get_flagged_segments(video_id, "idiom")
        errors = await self.repo.get_flagged_segments(video_id, "grammar_error")

        def build(lst):
            out = []
            for s in lst:
                try:
                    out.append(SubtitleSegment(**self._normalize(s)))
                except Exception:
                    pass
            return out

        return {
            "slang_segments": build(slang),
            "idiom_segments": build(idioms),
            "grammar_error_segments": build(errors),
            "total_highlights": len(slang) + len(idioms) + len(errors),
        }

    async def get_vocabulary_summary(self, video_id: str) -> List[Dict]:
        """
        Tổng hợp từ vựng duy nhất từ toàn bộ video.
        Chỉ lấy từ câu đã được AI phân tích (vocabulary.words != []).
        """
        subtitles = await self.repo.get_by_video(video_id)
        vocab_map: dict = {}
        for sub in subtitles:
            sub = self._normalize(sub)
            if not self._is_analyzed(sub):
                continue
            vocab = sub.get("vocabulary", {})
            for item in vocab.get("words", []):
                if isinstance(item, dict):
                    word = (item.get("word") or "").lower()
                    if word and word not in vocab_map:
                        vocab_map[word] = item
        return list(vocab_map.values())

    async def get_statistics(self, video_id: str) -> Dict:
        """Thống kê subtitle của video."""
        subtitles = await self.repo.get_by_video(video_id)
        stats: Dict = {
            "total_segments": len(subtitles),
            "analyzed_segments": 0,
            "total_words": 0,
            "avg_words_per_segment": 0.0,
            "difficulty_distribution": {},
            "has_slang": 0,
            "has_idiom": 0,
            "has_grammar_error": 0,
            "available_languages": set(),
        }

        for sub in subtitles:
            sub = self._normalize(sub)

            if self._is_analyzed(sub):
                stats["analyzed_segments"] += 1
            if sub.get("word_count"):
                stats["total_words"] += sub["word_count"]

            dl = sub.get("difficulty_level")
            if dl:
                stats["difficulty_distribution"][dl] = (
                    stats["difficulty_distribution"].get(dl, 0) + 1
                )

            if sub.get("has_slang"):
                stats["has_slang"] += 1
            if sub.get("has_idiom"):
                stats["has_idiom"] += 1
            if sub.get("has_grammar_error"):
                stats["has_grammar_error"] += 1
            if sub.get("translations"):
                stats["available_languages"].update(sub["translations"].keys())

        if stats["total_segments"] > 0:
            stats["avg_words_per_segment"] = round(
                stats["total_words"] / stats["total_segments"], 2
            )

        stats["available_languages"] = sorted(stats["available_languages"])
        return stats
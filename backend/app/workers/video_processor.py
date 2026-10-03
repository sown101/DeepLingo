"""
video_processor.py  –  DeepLingo Celery workers

Pipeline:
  1. process_video_async()        → import nhanh: transcript + translation
                                    status: transcript_ready (video phát ngay)
  2. analyze_subtitle_ondemand()  → on-demand khi user bấm "Giải thích"
  3. prewarm_video_analysis()     → optional background pre-fill cache

Ghi chú quan trọng về DB schema:
  - KHÔNG có cột ai_analyzed. Trạng thái "đã phân tích" = vocabulary->'words' != []
  - DB trigger trg_subtitle_ai_update tự set:
      has_ai_analysis=TRUE, processing_status='ai_ready'
    khi vocabulary/grammar_notes được UPDATE có dữ liệu.
  - DB trigger trg_subtitle_insert tự set:
      has_transcript=TRUE, processing_status='transcript_ready'
    khi subtitle đầu tiên được INSERT.
  - DB trigger compute_word_count() tính word_count tự động → không cần truyền vào.
  - difficulty_level CHECK constraint chỉ chấp nhận:
      CEFR  : A1 A2 B1 B2 C1 C2
      HSK   : HSK1..HSK6
      JLPT  : N5 N4 N3 N2 N1
      TOPIK : TOPIK1..TOPIK6
      NULL  : ok (chưa phân tích)
"""

from app.core.celery import celery_app
from app.services.video.youtube_service import YouTubeService
from app.services.ai.grammar_analyzer import GrammarAnalyzer

# Pinyin — không cần AI call
try:
    from pypinyin import lazy_pinyin, Style as PinyinStyle
    _PYPINYIN_AVAILABLE = True
except ImportError:
    _PYPINYIN_AVAILABLE = False

# Japanese romaji — cần MeCab, optional
try:
    import cutlet as _cutlet_module
    _CUTLET = _cutlet_module.Cutlet()
    _CUTLET_AVAILABLE = True
except (ImportError, RuntimeError, Exception):
    _CUTLET = None
    _CUTLET_AVAILABLE = False
from app.db.supabase import supabase
import logging
import asyncio

logger = logging.getLogger(__name__)


def run_async(coro):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ──────────────────────────────────────────────────────────────────────────────
# TASK 1 – Import video (nhanh nhất có thể)
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(bind=True, max_retries=3)
def process_video_async(self, video_id: str, user_language: str = "vi"):
    """
    Bước 1: Import video.

    Làm duy nhất 2 việc:
      a) Lấy transcript gốc → merge thành câu → lưu DB.
      b) Lấy bản dịch user_language:
           - YouTube có caption track sẵn → dùng luôn (FREE, nhanh).
           - Không có → AI dịch batch (chỉ dịch, prompt nhẹ).

    Sau bước này:
      • DB trigger tự set processing_status = 'transcript_ready'.
      • Video phát được ngay, sub hiển thị ngay.
      • vocabulary/grammar_notes = [] → fill khi user bấm "Giải thích".
    """
    youtube = YouTubeService()
    grammar = GrammarAnalyzer()

    try:
        logger.info(f"[{video_id}] 🚀 Start import | user_language={user_language}")
        _update_status(video_id, "pending")

        # ── Ngôn ngữ gốc từ DB ────────────────────────────────────────────
        video_rows = (
            supabase.table("videos")
            .select("original_language")
            .eq("video_id", video_id)
            .execute()
            .data
        )
        original_language = (
            video_rows[0].get("original_language") if video_rows else None
        ) or "en"

        # ── Transcript gốc ────────────────────────────────────────────────
        try:
            sentences = youtube.get_transcript_detailed(
                video_id, languages=_lang_priority(original_language)
            )
        except Exception as err:
            msg = _friendly_error(str(err))
            logger.error(f"[{video_id}] Transcript error: {msg}")
            _update_status(video_id, "failed", msg)
            return {"status": "failed", "video_id": video_id, "error": msg}

        if not sentences:
            msg = "Không thể lấy transcript cho video này."
            _update_status(video_id, "failed", msg)
            return {"status": "failed", "video_id": video_id, "error": msg}

        logger.info(
            f"[{video_id}] ✅ {len(sentences)} sentences | "
            f"original_language={original_language}"
        )

        # ── Bản dịch user_language ────────────────────────────────────────
        need_translation = bool(user_language and user_language != original_language)
        translation_map: dict[int, str] = {}   # seq_number → text dịch
        translation_source = "none"

        if need_translation:
            translation_map = _fetch_caption_track(youtube, video_id, user_language)
            if translation_map:
                translation_source = "caption_track"
                logger.info(
                    f"[{video_id}] ✅ Caption track '{user_language}' "
                    f"({len(translation_map)} segments) — no AI needed"
                )
            else:
                translation_map = run_async(
                    _ai_translate_batch(
                        grammar, sentences, user_language, original_language
                    )
                )
                translation_source = "ai_batch"
                logger.info(
                    f"[{video_id}] 🤖 AI translated {len(translation_map)} sentences"
                )

        # ── Lưu subtitles ─────────────────────────────────────────────────
        saved = 0
        failed = 0

        for sent in sentences:
            seq = sent["sequence_number"]
            translations: dict[str, str] = {}

            # Bản gốc (chỉ lưu nếu ngôn ngữ gốc != user_language)
            if original_language != user_language:
                translations[original_language] = sent["text"]

            # Bản dịch user_language
            if need_translation and translation_map.get(seq):
                translations[user_language] = translation_map[seq]

            # NOTE: word_count bỏ qua → DB trigger compute_word_count() tự tính
            subtitle_data = {
                "video_id": video_id,
                "start_time": sent["start"],
                "end_time": sent["start"] + sent["duration"],
                "sequence_number": seq,
                "text": sent["text"],
                "translations": translations,
                "romanizations": generate_romanization_local(sent["text"], original_language),
                # Rỗng → DB trigger KHÔNG set ai_ready (đúng hành vi mong muốn)
                "vocabulary": {"words": []},
                "grammar_notes": {"notes": []},
                "sentence_structure": None,
                "has_slang": False,
                "has_idiom": False,
                "has_grammar_error": False,
                "difficulty_level": None,    # NULL cho đến khi AI phân tích
                "speaking_rate": None,
            }

            if _save_subtitle(subtitle_data):
                saved += 1
            else:
                failed += 1

        # DB trigger trg_subtitle_insert đã set transcript_ready + has_transcript
        # Chỉ cần đảm bảo original_language đúng
        if saved > 0:
            supabase.table("videos").update(
                {"original_language": original_language}
            ).eq("video_id", video_id).execute()

            logger.info(
                f"[{video_id}] ✅ Done | saved={saved} failed={failed} "
                f"| source={translation_source}"
            )
            return {
                "status": "transcript_ready",
                "video_id": video_id,
                "sentences": len(sentences),
                "saved": saved,
                "failed": failed,
                "original_language": original_language,
                "user_language": user_language,
                "translation_source": translation_source,
            }
        else:
            msg = "Không lưu được subtitle nào."
            _update_status(video_id, "failed", msg)
            return {"status": "failed", "video_id": video_id, "error": msg}

    except Exception as exc:
        logger.error(f"[{video_id}] ❌ Error: {exc}", exc_info=True)
        msg = str(exc)
        retryable = not any(x in msg.lower() for x in [
            "không có phụ đề", "no transcript", "disabled", "transcripts bị tắt",
        ])
        if retryable and self.request.retries < self.max_retries:
            delay = 60 * (2 ** self.request.retries)
            _update_status(video_id, "pending", msg)
            raise self.retry(exc=exc, countdown=delay)
        _update_status(video_id, "failed", msg)
        raise


@celery_app.task(bind=True, max_retries=3)
def process_video_v3_async(self, url: str, target_language: str = None):
    """
    Round 4B v3 content ingestion task.

    This task only persists clean content/transcript data to v3. It does not run
    concept extraction, vocabulary extraction, grammar analysis, or learning-object creation.
    """
    try:
        from app.db.supabase import supabase_service
        from app.domain.services.content_ingestion import ContentIngestionError
        from app.services.content.factory import build_content_ingestion_service

        if supabase_service is None:
            raise RuntimeError("Supabase service client is not configured")

        result = build_content_ingestion_service(supabase_service).ingest_video(
            url,
            target_language=target_language,
        )
        return {
            "status": result.video.processing_status,
            "video_id": str(result.video.id),
            "external_video_id": result.video.external_video_id,
            "segments": len(result.segments),
            "translations": result.translation_count,
            "romanizations": result.romanization_count,
        }
    except ContentIngestionError as exc:
        logger.warning(
            "v3 content ingestion task failed code=%s retryable=%s",
            exc.code.value,
            exc.retryable,
        )
        if exc.retryable and self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
        return {
            "status": "failed",
            "failure_code": exc.code.value,
            "retryable": exc.retryable,
        }
    except Exception as exc:
        logger.error("v3 content ingestion task failed: %s", exc, exc_info=True)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
        raise


# ──────────────────────────────────────────────────────────────────────────────
# TASK 2 – On-demand: phân tích 1 câu khi user bấm "Giải thích"
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(bind=True, max_retries=2)
def analyze_subtitle_ondemand(self, subtitle_id: str, user_language: str = "vi"):
    """
    Phân tích vocab + grammar cho 1 câu (trigger khi user bấm "Giải thích").

    Cache: vocabulary->'words' có phần tử → đã analyzed, trả về ngay.
    Nếu chưa → gọi AI → lưu DB.
    DB trigger trg_subtitle_ai_update tự set ai_ready sau khi UPDATE.
    """
    grammar = GrammarAnalyzer()

    try:
        # Lấy subtitle + original_language của video trong 1 query
        result = (
            supabase.table("subtitles")
            .select(
                "id, video_id, text, vocabulary, grammar_notes, "
                "translations, romanizations, "
                "videos(original_language)"
            )
            .eq("id", subtitle_id)
            .single()
            .execute()
        )
        row = result.data
        if not row:
            return {"status": "not_found", "subtitle_id": subtitle_id}

        # Cache hit
        if _jsonb_words(row.get("vocabulary")):
            logger.info(f"[subtitle:{subtitle_id}] ✅ Cache hit")
            return {"status": "cached", "subtitle_id": subtitle_id}

        # Lấy source_language từ joined video
        source_language = "en"
        if isinstance(row.get("videos"), dict):
            source_language = row["videos"].get("original_language") or "en"

        logger.info(
            f"[subtitle:{subtitle_id}] 🔍 Analyzing "
            f"| source={source_language} user={user_language}"
        )

        analysis = run_async(
            grammar.analyze_sentence(
                text=row["text"],
                source_language=source_language,
                user_language=user_language,
                include_translation=False,
                include_structure=True,
            )
        )

        # Merge romanization
        existing_rom: dict = row.get("romanizations") or {}
        rom_system = get_romanization_system(source_language)
        if rom_system and analysis.get(rom_system):
            existing_rom[rom_system] = analysis[rom_system]

        difficulty = _validate_difficulty(
            analysis.get("difficulty_level"), source_language
        )

        update_data = {
            "vocabulary": {"words": analysis.get("vocabulary", [])},
            "grammar_notes": {"notes": analysis.get("grammar_notes", [])},
            "sentence_structure": analysis.get("sentence_structure") or None,
            "romanizations": existing_rom,
            "has_slang": bool(analysis.get("has_slang", False)),
            "has_idiom": bool(analysis.get("has_idiom", False)),
            "has_grammar_error": bool(analysis.get("has_grammar_error", False)),
            "difficulty_level": difficulty,
        }

        supabase.table("subtitles").update(update_data).eq("id", subtitle_id).execute()
        # ↑ DB trigger sẽ tự set ai_ready nếu vocab/grammar có data

        logger.info(
            f"[subtitle:{subtitle_id}] ✅ Saved "
            f"| vocab={len(analysis.get('vocabulary', []))} "
            f"difficulty={difficulty}"
        )
        return {"status": "analyzed", "subtitle_id": subtitle_id}

    except Exception as exc:
        logger.error(f"[subtitle:{subtitle_id}] ❌ Error: {exc}", exc_info=True)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=10)
        return {"status": "error", "subtitle_id": subtitle_id, "error": str(exc)}


# ──────────────────────────────────────────────────────────────────────────────
# TASK 3 – Pre-warm toàn bộ video (optional, low priority)
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task
def prewarm_video_analysis(video_id: str, user_language: str = "vi"):
    """
    (Optional) Phân tích vocab/grammar toàn bộ video silently.
    Chạy sau import với priority thấp.
    Chỉ xử lý câu chưa có vocabulary (words=[]).
    """
    grammar = GrammarAnalyzer()

    try:
        video_row = (
            supabase.table("videos")
            .select("original_language")
            .eq("video_id", video_id)
            .execute()
            .data
        )
        source_language = (
            video_row[0].get("original_language") if video_row else None
        ) or "en"

        all_rows = (
            supabase.table("subtitles")
            .select("id, text, vocabulary")
            .eq("video_id", video_id)
            .order("sequence_number")
            .execute()
            .data
        )

        # Lọc câu chưa analyzed
        pending = [r for r in all_rows if not _jsonb_words(r.get("vocabulary"))]

        if not pending:
            logger.info(f"[{video_id}] prewarm: nothing to do")
            return {"status": "already_done", "video_id": video_id}

        logger.info(
            f"[{video_id}] prewarm: {len(pending)}/{len(all_rows)} sentences pending"
        )

        batch_size = 10
        analyzed = 0

        for i in range(0, len(pending), batch_size):
            batch = pending[i:i + batch_size]
            try:
                analyses = run_async(
                    grammar.analyze_batch(
                        sentences=[r["text"] for r in batch],
                        source_language=source_language,
                        user_language=user_language,
                        include_translation=False,
                        include_structure=False,
                    )
                )
                for j, row in enumerate(batch):
                    a = analyses[j] if j < len(analyses) else {}
                    supabase.table("subtitles").update({
                        "vocabulary": {"words": a.get("vocabulary", [])},
                        "grammar_notes": {"notes": a.get("grammar_notes", [])},
                        "has_slang": bool(a.get("has_slang", False)),
                        "has_idiom": bool(a.get("has_idiom", False)),
                        "has_grammar_error": bool(a.get("has_grammar_error", False)),
                        "difficulty_level": _validate_difficulty(
                            a.get("difficulty_level"), source_language
                        ),
                    }).eq("id", row["id"]).execute()
                    analyzed += 1
            except Exception as be:
                logger.warning(f"[{video_id}] prewarm batch error: {be}")

        logger.info(f"[{video_id}] ✅ prewarm done: {analyzed} sentences")
        return {"status": "done", "video_id": video_id, "analyzed": analyzed}

    except Exception as exc:
        logger.error(f"[{video_id}] prewarm error: {exc}", exc_info=True)
        return {"status": "error", "video_id": video_id, "error": str(exc)}


# ──────────────────────────────────────────────────────────────────────────────
# PRIVATE HELPERS
# ──────────────────────────────────────────────────────────────────────────────

async def _ai_translate_batch(
    grammar: GrammarAnalyzer,
    sentences: list,
    target_language: str,
    source_language: str,
) -> dict:
    result = {}
    batch_size = 10
    for i in range(0, len(sentences), batch_size):
        batch = sentences[i:i + batch_size]
        try:
            translations = await grammar.translate_batch(
                sentences=[s["text"] for s in batch],
                target_language=target_language,
                source_language=source_language,
            )
            for j, sent in enumerate(batch):
                if j < len(translations) and translations[j]:
                    result[sent["sequence_number"]] = translations[j]
        except Exception as e:
            logger.warning(f"_ai_translate_batch chunk {i//batch_size+1} failed: {e}")
    return result


def _fetch_caption_track(
    youtube: YouTubeService,
    video_id: str,
    user_language: str,
) -> dict:
    """Lấy caption track sẵn có. Trả về {seq: text} hoặc {}."""
    try:
        available = youtube.list_available_transcripts(video_id)
        matched = next(
            (t["language_code"] for t in available
             if t["language_code"] == user_language
             or t["language_code"].startswith(user_language + "-")),
            None,
        )
        if not matched:
            return {}
        track = youtube.get_transcript_detailed(video_id, languages=[matched])
        return {s["sequence_number"]: s["text"] for s in track} if track else {}
    except Exception as e:
        logger.warning(f"[{video_id}] _fetch_caption_track failed: {e}")
        return {}


def _jsonb_words(vocab_jsonb) -> list:
    """Lấy words list từ JSONB vocabulary field."""
    if isinstance(vocab_jsonb, dict):
        return vocab_jsonb.get("words") or []
    return []


def _validate_difficulty(level, source_language: str):
    """
    Validate difficulty_level theo DB CHECK constraint.
    Trả về level hợp lệ, hoặc None nếu AI không trả về gì.
    """
    valid_by_lang = {
        "en": ["A1", "A2", "B1", "B2", "C1", "C2"],
        "zh": ["HSK1", "HSK2", "HSK3", "HSK4", "HSK5", "HSK6"],
        "ja": ["N5", "N4", "N3", "N2", "N1"],
        "ko": ["TOPIK1", "TOPIK2", "TOPIK3", "TOPIK4", "TOPIK5", "TOPIK6"],
    }
    all_valid = {v for vals in valid_by_lang.values() for v in vals}

    if not level:
        return None
    if level in all_valid:
        return level

    # Level không hợp lệ (vd AI trả CEFR cho Japanese) → dùng mức giữa đúng
    levels = valid_by_lang.get(source_language, valid_by_lang["en"])
    mid = levels[len(levels) // 2]
    logger.warning(
        f"Invalid difficulty '{level}' for lang '{source_language}', replaced with '{mid}'"
    )
    return mid


def get_romanization_system(lang_code: str):
    """Phải khớp với DB get_romanization() function: chỉ zh/ja/ko."""
    return {"zh": "pinyin", "ja": "romaji", "ko": "hangul-roman"}.get(lang_code)


def generate_romanization_local(text: str, lang_code: str) -> dict:
    """Generate romanization locally — không cần AI."""
    if lang_code == "zh" and _PYPINYIN_AVAILABLE:
        try:
            tokens = lazy_pinyin(text, style=PinyinStyle.TONE)
            # Lọc bỏ token không phải pinyin thực (dấu câu, số pypinyin giữ nguyên)
            # Nếu không lọc → Flutter bị lệch offset vì token "，" không được consume
            import re as _re
            _has_latin = _re.compile(r'[a-zA-Zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]')
            pinyin_only = [t for t in tokens if _has_latin.search(t)]
            return {"pinyin": " ".join(pinyin_only)}
        except Exception as e:
            logger.warning(f"pypinyin error: {e}")
            return {}
    if lang_code == "ja" and _CUTLET_AVAILABLE:
        try:
            return {"romaji": _CUTLET.romanize(text)}
        except Exception as e:
            logger.warning(f"cutlet error: {e}")
            return {}
    return {}


def _update_status(video_id: str, status: str, error: str = None):
    """Valid statuses: pending | transcript_ready | ai_ready | failed"""
    if not supabase:
        return
    try:
        data = {"processing_status": status}
        if error:
            data["processing_error"] = str(error)[:1000]
        supabase.table("videos").update(data).eq("video_id", video_id).execute()
    except Exception as e:
        logger.error(f"_update_status error: {e}")


def _save_subtitle(data: dict) -> bool:
    if not supabase:
        return False
    try:
        supabase.table("subtitles").insert(data).execute()
        return True
    except Exception as e:
        logger.error(
            f"_save_subtitle error seq={data.get('sequence_number')}: {e}"
        )
        return False


def _lang_priority(lang: str) -> list:
    lang = (lang or "en").lower()
    return {
        "zh": ["zh-Hans", "zh-CN", "zh", "zh-Hant", "zh-TW", "en"],
        "ja": ["ja", "en"],
        "ko": ["ko", "en"],
        "vi": ["vi", "en"],
        "th": ["th", "en"],
        "ar": ["ar", "en"],
        "hi": ["hi", "en"],
        "fr": ["fr", "en"],
        "de": ["de", "en"],
        "es": ["es", "en"],
        "pt": ["pt", "en"],
        "ru": ["ru", "en"],
    }.get(lang, ["en", "en-US", "en-GB"])


def _friendly_error(msg: str) -> str:
    m = msg.lower()
    if "no transcript" in m or "could not retrieve" in m:
        return "Video không có phụ đề. Vui lòng chọn video có phụ đề."
    if "disabled" in m or "bị tắt" in m:
        return "Video này đã tắt phụ đề."
    if "unavailable" in m:
        return "Video không khả dụng hoặc đã bị xóa."
    return msg


# ──────────────────────────────────────────────────────────────────────────────
# CHANNEL SYNC
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task
def sync_channel_videos_task(channel_id: str, max_videos: int = 50):
    logger.info("Channel sync requires YouTube Data API key")
    return {"status": "error", "message": "Channel sync requires YouTube Data API key"}

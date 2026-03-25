# app/features/dictionary/router.py
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from app.features.dictionary.service import DictionaryService
from app.features.dictionary.schemas import LookupResponse
from app.db.supabase import supabase as sb
import logging

logger = logging.getLogger(__name__)
router = APIRouter()


def get_service():
    return DictionaryService()


# ── Lookup ────────────────────────────────────────────────────────────────────

@router.get("/lookup", response_model=LookupResponse)
async def lookup_word(
    word: str = Query(..., min_length=1),
    language: str = Query(...),
    user_id: str = Query(None),
):
    svc = get_service()
    entry = await svc.lookup(word, language)
    if not entry:
        raise HTTPException(404, f"Không tìm thấy từ '{word}'")

    appearances = await svc.get_video_appearances(word, language)

    is_saved = False
    saved_word_id = None
    if user_id:
        try:
            res = sb.table("saved_words") \
                .select("id") \
                .eq("user_id", user_id) \
                .eq("word", word) \
                .eq("language", language) \
                .single() \
                .execute()
            if res.data:
                is_saved = True
                saved_word_id = res.data["id"]
        except Exception:
            pass

    return LookupResponse(
        entry=entry,
        video_appearances=appearances,
        is_saved=is_saved,
        saved_word_id=saved_word_id,
    )


# ── AI Enrich — dùng GeminiService (OpenAI-compatible) ───────────────────────

@router.get("/ai-enrich")
async def ai_enrich_word(
    word: str = Query(...),
    language: str = Query(...),
    user_language: str = Query("vi"),
):
    """
    Bổ sung thông tin từ bằng AI: đồng nghĩa, trái nghĩa, từ họ hàng,
    ví dụ tự nhiên, mẹo nhớ, sắc thái nghĩa.
    Dùng GeminiService (OpenAI-compatible endpoint).
    """
    from app.features.dictionary.ai_service import DictionaryAIService
    svc = DictionaryAIService()
    dict_svc = get_service()
    base = await dict_svc.lookup(word, language)
    base_entry = {}
    if base:
        # lookup() trả về DictionaryEntry trực tiếp, không phải LookupResponse
        base_entry = {
            "word_type": getattr(base, "word_type", None),
            "definitions": getattr(base, "definitions", {}),
        }
    enriched = await svc.enrich(
        word=word,
        language=language,
        base_entry=base_entry,
        user_language=user_language,
    )
    return enriched


# ── AI Chat — dùng GeminiService (OpenAI-compatible) ─────────────────────────

class AIChatRequest(BaseModel):
    word: str
    language: str
    question: str
    user_language: str = "vi"

class AIChatResponse(BaseModel):
    answer: str

@router.post("/ai-chat", response_model=AIChatResponse)
async def ai_chat(body: AIChatRequest):
    """
    Hỏi AI về từ: cách dùng, ví dụ, phân biệt từ đồng nghĩa, ...
    Dùng GeminiService (OpenAI-compatible endpoint).
    """
    from app.services.ai.nlp.gemini_service import GeminiService
    ai = GeminiService()

    lang_name = {
        "zh": "tiếng Trung", "en": "tiếng Anh", "ja": "tiếng Nhật",
        "ko": "tiếng Hàn", "fr": "tiếng Pháp", "de": "tiếng Đức",
    }.get(body.language, body.language)

    try:
        response = ai.client.chat.completions.create(
            model=ai.model_name,
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"Bạn là trợ lý từ điển {lang_name} thông minh. "
                        f"Người dùng đang hỏi về từ \"{body.word}\" ({lang_name}). "
                        f"Trả lời ngắn gọn, súc tích bằng {body.user_language}. "
                        "Nếu liệt kê từ, dùng dấu • ở đầu mỗi từ. Tối đa 200 từ."
                    ),
                },
                {"role": "user", "content": body.question},
            ],
            temperature=0.4,
            max_tokens=400,
        )
        answer = response.choices[0].message.content.strip()
        return AIChatResponse(answer=answer)
    except Exception as e:
        logger.error(f"AI chat error for '{body.word}': {e}")
        raise HTTPException(502, f"AI error: {e}")
# app/features/dictionary/schemas.py
from pydantic import BaseModel
from typing import Optional

class DictionaryEntry(BaseModel):
    word: str
    language: str
    pronunciation: Optional[str] = None
    audio_url: Optional[str] = None
    word_type: Optional[str] = None
    definitions: dict = {}
    examples: dict = {}
    synonyms: list[str] = []
    antonyms: list[str] = []
    hsk_level: Optional[int] = None
    jlpt_level: Optional[str] = None
    kanji: Optional[str] = None
    hiragana: Optional[str] = None
    frequency_rank: Optional[int] = None

class VideoAppearance(BaseModel):
    video_id: str
    video_title: str
    subtitle_id: str
    start_time: float
    end_time: float
    sentence_context: str

class LookupResponse(BaseModel):
    entry: Optional[DictionaryEntry]
    video_appearances: list[VideoAppearance] = []
    is_saved: bool = False
    saved_word_id: Optional[str] = None

# ── AI Chat ───────────────────────────────────────────────────────────────────

class AIChatRequest(BaseModel):
    word: str
    language: str
    question: str          # câu hỏi tự do: "từ đồng nghĩa?", "cách dùng?"...
    conversation: list[dict] = []  # [{"role": "user"|"ai", "text": "..."}]

class AIChatResponse(BaseModel):
    answer: str
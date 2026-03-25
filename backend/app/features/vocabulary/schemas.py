# app/features/vocabulary/schemas.py
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

# ── Word Groups ───────────────────────────────────────────────────────────────

class WordGroupCreate(BaseModel):
    name: str
    emoji: str = '📚'
    color: str = '#2196F3'
    description: Optional[str] = None
    language: Optional[str] = None

class WordGroupUpdate(BaseModel):
    name: Optional[str] = None
    emoji: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None

class WordGroupResponse(BaseModel):
    id: str
    name: str
    emoji: str
    color: str
    description: Optional[str]
    language: Optional[str]
    word_count: int
    created_at: datetime

# ── Saved Words ───────────────────────────────────────────────────────────────

class SaveWordRequest(BaseModel):
    word: str
    language: str
    video_id: Optional[str] = None
    subtitle_id: Optional[str] = None
    clip_start: Optional[float] = None
    clip_end: Optional[float] = None
    sentence_context: Optional[str] = None
    definition_snapshot: Optional[dict] = None
    pinyin_snapshot: Optional[str] = None
    note: Optional[str] = None
    group_ids: list[str] = []   # thêm vào nhóm nào luôn khi lưu

class SaveWordResponse(BaseModel):
    saved_word_id: str
    flashcard_id: str            # auto-created
    added_to_groups: list[str]
    already_existed: bool

class SavedWordDetail(BaseModel):
    id: str
    word: str
    language: str
    pinyin_snapshot: Optional[str]
    definition_snapshot: Optional[dict]
    sentence_context: Optional[str]
    video_id: Optional[str]
    clip_start: Optional[float]
    clip_end: Optional[float]
    note: Optional[str]
    created_at: datetime
    groups: list[dict] = []
    flashcard: Optional[dict] = None

# ── FSRS ─────────────────────────────────────────────────────────────────────

class FSRSRatingRequest(BaseModel):
    flashcard_id: str
    rating: int                  # 1=Again 2=Hard 3=Good 4=Easy
    review_mode: str = 'flip'    # 'flip' | 'input'
    user_input: Optional[str] = None
    is_correct: Optional[bool] = None

class FSRSRatingResponse(BaseModel):
    flashcard_id: str
    next_due: datetime
    new_state: str
    stability: float
    difficulty: float
    interval_days: int
    next_review_label: str = ""   # "10p", "4h", "3 ngày" — hiển thị trên nút rating

class DueCardsResponse(BaseModel):
    cards: list[dict]
    total_due: int
    new_cards: int
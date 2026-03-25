# app/features/vocabulary/router.py
from fastapi import APIRouter, Query, Path, HTTPException
from app.features.vocabulary.service import VocabularyService
from app.features.vocabulary.schemas import (
    WordGroupCreate, WordGroupUpdate, WordGroupResponse,
    SaveWordRequest, SaveWordResponse,
    FSRSRatingRequest, FSRSRatingResponse, DueCardsResponse,
)
from typing import Optional

router = APIRouter()

def svc() -> VocabularyService:
    return VocabularyService()

# ── GROUPS ────────────────────────────────────────────────────────────────────

@router.get("/groups", response_model=list[WordGroupResponse])
async def get_groups(user_id: str = Query(...)):
    return await svc().get_groups(user_id)

@router.post("/groups", response_model=WordGroupResponse, status_code=201)
async def create_group(body: WordGroupCreate, user_id: str = Query(...)):
    return await svc().create_group(user_id, body)

@router.patch("/groups/{group_id}", response_model=WordGroupResponse)
async def update_group(
    group_id: str = Path(...),
    body: WordGroupUpdate = ...,
    user_id: str = Query(...),
):
    return await svc().update_group(group_id, user_id, body)

@router.delete("/groups/{group_id}", status_code=204)
async def delete_group(group_id: str = Path(...), user_id: str = Query(...)):
    await svc().delete_group(group_id, user_id)

@router.get("/groups/smart")
async def get_smart_groups(user_id: str = Query(...)):
    """Nhóm thông minh: cần ôn hôm nay, từ mới tuần này, hay quên nhất."""
    return await svc().get_smart_groups(user_id)

# ── SAVED WORDS ───────────────────────────────────────────────────────────────

@router.get("/saved")
async def get_saved_words(
    user_id: str = Query(...),
    language: Optional[str] = Query(None),
    group_id: Optional[str] = Query(None),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
):
    return await svc().get_saved_words(user_id, language, group_id, limit, offset)

@router.post("/saved", response_model=SaveWordResponse, status_code=201)
async def save_word(body: SaveWordRequest, user_id: str = Query(...)):
    """
    Lưu từ vựng. Tự động:
    - Tạo flashcard word_to_meaning
    - Thêm vào các nhóm trong body.group_ids
    """
    return await svc().save_word(user_id, body)

@router.delete("/saved/{saved_word_id}", status_code=204)
async def delete_saved_word(
    saved_word_id: str = Path(...),
    user_id: str = Query(...),
):
    await svc().delete_saved_word(saved_word_id, user_id)

@router.post("/saved/{saved_word_id}/groups/{group_id}", status_code=204)
async def add_to_group(
    saved_word_id: str = Path(...),
    group_id: str = Path(...),
):
    await svc().add_to_group(saved_word_id, group_id)

@router.delete("/saved/{saved_word_id}/groups/{group_id}", status_code=204)
async def remove_from_group(
    saved_word_id: str = Path(...),
    group_id: str = Path(...),
):
    await svc().remove_from_group(saved_word_id, group_id)

# ── FSRS ──────────────────────────────────────────────────────────────────────

@router.get("/flashcards/due", response_model=DueCardsResponse)
async def get_due_cards(
    user_id: str = Query(...),
    group_id: Optional[str] = Query(None),
    limit: int = Query(20, le=100),
):
    """Lấy danh sách thẻ cần ôn hôm nay."""
    return await svc().get_due_cards(user_id, group_id, limit)

@router.post("/flashcards/rate", response_model=FSRSRatingResponse)
async def rate_card(body: FSRSRatingRequest, user_id: str = Query(...)):
    """
    Đánh giá thẻ sau khi ôn tập.
    rating: 1=Again, 2=Hard, 3=Good, 4=Easy
    """
    return await svc().rate_card(user_id, body)
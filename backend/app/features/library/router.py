from fastapi import APIRouter, Depends, HTTPException, Query
from app.features.library.service import LibraryService
from app.features.library.schemas import (
    AddToLibraryRequest,
    UpdateLibraryRequest,
    UpdateProgressRequest,
    LibraryResponse,
    LibraryItem
)
from typing import Optional

router = APIRouter()

def get_service():
    return LibraryService()

# FIX: Nhận user_id từ query param (Flutter truyền qua URL)
# Sau này thay bằng JWT token
def get_current_user_id(user_id: Optional[str] = Query(None)) -> str:
    if user_id:
        return user_id
    # Fallback placeholder
    return "test-user-123"


@router.post("/add", response_model=LibraryItem)
async def add_to_library(
    request: AddToLibraryRequest,
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Thêm video vào library"""
    return await service.add_to_library(user_id, request.video_id)


# FIX: Thêm cả route có và không có trailing slash để tránh 307 redirect
@router.get("", response_model=LibraryResponse)
@router.get("/", response_model=LibraryResponse)
async def get_my_library(
    status: Optional[str] = None,
    is_favorite: Optional[bool] = None,
    limit: int = Query(50, le=100),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Lấy library của user"""
    return await service.get_library(
        user_id,
        status,
        is_favorite,
        limit,
        offset
    )


@router.get("/favorites", response_model=LibraryResponse)
async def get_favorites(
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Lấy danh sách video yêu thích"""
    return await service.get_library(user_id, is_favorite=True)


@router.put("/{video_id}", response_model=LibraryItem)
async def update_library_item(
    video_id: str,
    request: UpdateLibraryRequest,
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Cập nhật library item"""
    return await service.update_library_item(user_id, video_id, request)


@router.post("/{video_id}/progress")
async def update_watch_progress(
    video_id: str,
    request: UpdateProgressRequest,
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Cập nhật tiến độ xem video"""
    success = await service.update_watch_progress(user_id, video_id, request)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update progress")
    return {"message": "Progress updated successfully"}


@router.post("/{video_id}/favorite", response_model=LibraryItem)
async def toggle_favorite(
    video_id: str,
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Toggle favorite status"""
    return await service.toggle_favorite(user_id, video_id)


@router.delete("/{video_id}")
async def remove_from_library(
    video_id: str,
    user_id: str = Depends(get_current_user_id),
    service: LibraryService = Depends(get_service)
):
    """Xóa video khỏi library"""
    success = await service.remove_from_library(user_id, video_id)
    if not success:
        raise HTTPException(status_code=404, detail="Video not found in library")
    return {"message": "Video removed from library"}
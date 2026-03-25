from fastapi import APIRouter, Depends, HTTPException, Query
from app.features.channels.service import ChannelService
from app.features.channels.schemas import (
    ChannelCreate,
    ChannelResponse,
    FeaturedChannelsResponse
)
from typing import List, Optional

router = APIRouter()

def get_service():
    return ChannelService()

@router.get("/featured", response_model=FeaturedChannelsResponse)
async def get_featured_channels(
    category: Optional[str] = None,
    limit: int = Query(20, le=50),
    service: ChannelService = Depends(get_service)
):
    """
    Lấy danh sách kênh featured
    - Filter theo category: education, entertainment, tech, etc.
    """
    channels = await service.get_featured_channels(category, limit)
    return FeaturedChannelsResponse(
        channels=channels,
        total=len(channels)
    )

@router.get("/", response_model=List[ChannelResponse])
async def get_all_channels(
    is_featured: Optional[bool] = None,
    category: Optional[str] = None,
    limit: int = Query(50, le=100),
    service: ChannelService = Depends(get_service)
):
    """Lấy tất cả channels"""
    return await service.get_all_channels(is_featured, category, limit)

@router.get("/{channel_id}", response_model=ChannelResponse)
async def get_channel(
    channel_id: str,
    service: ChannelService = Depends(get_service)
):
    """Lấy chi tiết một channel"""
    channel = await service.get_channel_by_id(channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")
    return channel

@router.post("/add", response_model=ChannelResponse)
async def add_featured_channel(
    channel_url: str,
    service: ChannelService = Depends(get_service)
):
    """
    Thêm kênh mới vào danh sách featured
    - Input: YouTube channel URL
    - Hệ thống sẽ tự động lấy metadata và sync videos
    """
    return await service.add_featured_channel(channel_url)

@router.post("/{channel_id}/sync")
async def sync_channel_videos(
    channel_id: str,
    max_videos: int = Query(50, le=200),
    service: ChannelService = Depends(get_service)
):
    """
    Đồng bộ video mới từ channel
    - Background task
    """
    await service.sync_channel_videos(channel_id, max_videos)
    return {
        "message": "Sync started",
        "channel_id": channel_id,
        "max_videos": max_videos
    }

@router.delete("/{channel_id}")
async def remove_channel(
    channel_id: str,
    service: ChannelService = Depends(get_service)
):
    """Xóa channel khỏi hệ thống"""
    success = await service.remove_channel(channel_id)
    if not success:
        raise HTTPException(status_code=404, detail="Channel not found")
    return {"message": "Channel removed successfully"}
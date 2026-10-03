from fastapi import APIRouter, Depends, HTTPException, Query
from app.features.videos.schemas import (
    VideoCreateRequest, 
    VideoDetailResponse,
    VideoListItem
)
from app.features.videos.service import VideoService
from app.features.videos.exceptions import VideoNotFoundException, VideoDownloadError
from typing import List, Optional

router = APIRouter()

def get_service():
    return VideoService()


# ============================================
# List Videos
# ============================================

@router.get("", response_model=List[VideoListItem])
async def get_all_videos(
    source_type: Optional[str] = Query(None, description="Filter: featured, user_import, trending"),
    processing_status: Optional[str] = Query(None, description="Filter: pending, transcript_ready, ai_ready, failed"),
    original_language: Optional[str] = Query(None, description="Filter by language: en, zh, ja, ko"),  # ⭐ NEW
    limit: int = Query(50, le=100, description="Max videos to return"),
    service: VideoService = Depends(get_service)
):
    """
    Lấy tất cả videos với filters
    
    **Query Parameters:**
    - `source_type`: featured (từ channels), user_import (người dùng thêm), trending
    - `processing_status`: pending, transcript_ready, ai_ready, failed
    - `original_language`: Filter by original video language (en, zh, ja, ko)
    - `limit`: Maximum number of videos (default: 50, max: 100)
    
    **Examples:**
    - `/videos?source_type=user_import` - User imported videos
    - `/videos?processing_status=ai_ready&original_language=zh` - Completed Chinese videos
    """
    try:
        videos = await service.get_all_videos(
            source_type, 
            processing_status,
            original_language,  # ⭐ Pass language filter
            limit
        )
        return videos
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/featured", response_model=List[VideoListItem])
async def get_featured_videos(
    category: Optional[str] = Query(None, description="Filter by category"),
    language: Optional[str] = Query(None, description="Filter by language: en, zh, ja, ko"),  # ⭐ NEW
    limit: int = Query(20, le=100),
    service: VideoService = Depends(get_service)
):
    """
    Lấy featured videos
    
    **Query Parameters:**
    - `category`: education, entertainment, tech, etc.
    - `language`: Filter by original language (en, zh, ja, ko)
    - `limit`: Max videos (default: 20)
    
    **Examples:**
    - `/videos/featured?language=zh` - Featured Chinese videos
    - `/videos/featured?category=education` - Educational videos
    """
    try:
        videos = await service.get_featured_videos(
            category, 
            limit,
            language  # ⭐ Pass language filter
        )
        return videos
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Import Video
# ============================================



# ============================================
# Video Detail
# ============================================

@router.get("/{video_id}", response_model=VideoDetailResponse)
async def get_video_detail(
    video_id: str,
    include_subtitles: bool = Query(True, description="Include subtitle data (set false for faster response)"),  # ⭐ NEW
    subtitle_limit: int = Query(50, le=200, description="Max subtitles to return"),  # ⭐ NEW
    service: VideoService = Depends(get_service)
):
    """
    Lấy chi tiết video với multi-language subtitles
    
    **Path Parameters:**
    - `video_id`: YouTube video ID
    
    **Query Parameters:**
    - `include_subtitles`: Load subtitle data (default: true)
    - `subtitle_limit`: Max subtitles to load (default: 50, max: 200)
    
    **Response includes:**
    - Video metadata (title, duration, etc.)
    - Original language & available translations
    - Processing status
    - Subtitles with multi-language translations
    - AI vocabulary analysis
    - Difficulty distribution
    
    **Examples:**
    - `/videos/abc123` - Full video with 50 subtitles
    - `/videos/abc123?include_subtitles=false` - Metadata only (fast)
    - `/videos/abc123?subtitle_limit=10` - Only first 10 subtitles
    """
    try:
        return await service.get_video_detail(
            video_id,
            include_subtitles=include_subtitles,
            subtitle_limit=subtitle_limit
        )
    except VideoNotFoundException as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Video Streaming (Optional)
# ============================================

@router.get("/{video_id}/stream")
async def get_video_stream_url(
    video_id: str,
    service: VideoService = Depends(get_service)
):
    """
    Lấy direct stream URL để phát video
    
    ⚠️ NOTE: This is experimental and may not work for all videos
    Recommend using YouTube iframe player instead
    
    **Use Case:**
    - Custom video player
    - Offline playback
    - Video download
    """
    stream_info = service.youtube.get_direct_video_url(video_id)
    if not stream_info:
        raise HTTPException(
            status_code=404, 
            detail="Cannot get stream URL. Use YouTube iframe player instead."
        )
    return stream_info


# ============================================
# ⭐ NEW: Processing Status
# ============================================

@router.get("/{video_id}/status")
async def get_processing_status(
    video_id: str,
    service: VideoService = Depends(get_service)
):
    """
    Lấy real-time processing status
    
    **Use Case:**
    - Poll this endpoint while video is processing
    - Show progress bar in UI
    - Display error messages if failed
    
    **Response:**
    ```json
    {
      "video_id": "abc123",
      "status": "processing",
      "progress": 45,
      "current_step": "Analyzing sentence 23/50",
      "error": null
    }
    ```
    """
    try:
        video = await service.video_repo.get_by_video_id(video_id)
        if not video:
            raise HTTPException(status_code=404, detail="Video not found")
        
        # Get processing progress from subtitles
        if video['processing_status'] == 'processing':
            subtitles = await service.subtitle_repo.get_by_video(video_id)
            # Estimate: assuming 50 total segments
            progress = min(int(len(subtitles) / 50 * 100), 99)
        elif video['processing_status'] == 'ai_ready':
            progress = 100
        else:
            progress = 0
        
        return {
            "video_id": video_id,
            "status": video['processing_status'],
            "progress": progress,
            "current_step": None,
            "error": video.get('processing_error')
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# ⭐ NEW: Retry Failed Processing
# ============================================



# ============================================
# Admin Endpoints (Optional)
# ============================================

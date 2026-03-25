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

@router.post("/import", response_model=VideoDetailResponse)
async def import_video(
    payload: VideoCreateRequest,
    service: VideoService = Depends(get_service)
):
    """
    Import video từ YouTube URL với multi-language support
    
    **Request Body:**
    ```json
    {
      "url": "https://www.youtube.com/watch?v=...",
      "target_languages": ["vi", "zh"]  // Optional, default: ["vi", "zh"]
    }
    ```
    
    **Supported Languages:**
    - `vi`: Vietnamese (default)
    - `zh`: Chinese Simplified (default)
    - `en`: English
    - `ja`: Japanese
    - `ko`: Korean
    - `th`: Thai
    
    **Processing:**
    - Video queued for background processing
    - Returns immediately with status "pending"
    - Check status via GET /videos/{video_id}
    
    **Examples:**
    ```
    POST /videos/import
    {
      "url": "https://www.youtube.com/watch?v=abc123",
      "target_languages": ["vi", "zh", "ja"]  // Vietnamese, Chinese, Japanese
    }
    ```
    """
    try:
        return await service.import_video(
            payload.url,
            # get_primary_language() xử lý cả user_language (str) lẫn target_languages (list)
            target_languages=[payload.get_primary_language()]
        )
    except VideoDownloadError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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

@router.post("/{video_id}/retry")
async def retry_processing(
    video_id: str,
    target_languages: List[str] = Query(["vi", "zh"], description="Target languages"),
    service: VideoService = Depends(get_service)
):
    """
    Retry processing for failed videos
    
    **Use Case:**
    - Video processing failed
    - Network error during first attempt
    - Want to add more translation languages
    
    **Example:**
    ```
    POST /videos/abc123/retry?target_languages=vi&target_languages=zh&target_languages=ja
    ```
    """
    try:
        video = await service.video_repo.get_by_video_id(video_id)
        if not video:
            raise HTTPException(status_code=404, detail="Video not found")
        
        # Reset status to pending
        await service.video_repo.update_status(video_id, "pending")
        await service.video_repo.update(video_id, {"processing_error": None})
        
        # Queue for processing
        try:
            from app.workers.video_processor import process_video_async
            process_video_async.delay(video_id, target_languages)
            
            return {
                "message": "Processing queued",
                "video_id": video_id,
                "target_languages": target_languages
            }
        except Exception as e:
            raise HTTPException(
                status_code=503, 
                detail=f"Could not queue processing: {str(e)}"
            )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Admin Endpoints (Optional)
# ============================================

@router.delete("/{video_id}")
async def delete_video(
    video_id: str,
    service: VideoService = Depends(get_service)
):
    """
    Delete video and all related data (Admin only)
    
    ⚠️ WARNING: This will also delete all subtitles
    Cascade delete is handled by database
    """
    try:
        video = await service.video_repo.get_by_video_id(video_id)
        if not video:
            raise HTTPException(status_code=404, detail="Video not found")
        
        # Database will cascade delete subtitles
        # DELETE FROM videos WHERE video_id = ? 
        # -> ON DELETE CASCADE -> subtitles deleted automatically
        
        # For now, just mark as deleted or implement actual deletion
        await service.video_repo.update_status(video_id, "deleted")
        
        return {"message": "Video marked as deleted", "video_id": video_id}
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
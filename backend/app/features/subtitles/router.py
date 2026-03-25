from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from app.features.subtitles.service import SubtitleService
from app.features.subtitles.schemas import SubtitlesResponse, SubtitleSegment
from typing import Optional, List

router = APIRouter()

def get_service():
    return SubtitleService()


class ExplainRequest(BaseModel):
    """Body JSON từ Flutter: {"user_language":"vi","source_language":"en"}"""
    user_language: str = "vi"
    source_language: str = "en"
    user_question: Optional[str] = None


# ============================================
# Get Subtitles
# ============================================

@router.get("/{video_id}", response_model=SubtitlesResponse)
async def get_video_subtitles(
    video_id: str,
    start_time: Optional[float] = None,
    end_time: Optional[float] = None,
    language: str = Query("vi", description="Preferred translation language (vi, zh, en, etc.)"),  # ⭐ NEW
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy tất cả subtitles của video với hỗ trợ đa ngôn ngữ
    
    **Query Parameters:**
    - `start_time`: Filter from this timestamp (seconds)
    - `end_time`: Filter to this timestamp (seconds)
    - `language`: Preferred translation language (vi, zh, en, ja, ko)
    
    **Response includes:**
    - Original text (English)
    - Translations in multiple languages (JSONB)
    - Romanizations (Pinyin for Chinese, Romaji for Japanese)
    - AI analysis (vocabulary, grammar notes, sentence structure)
    """
    return await service.get_subtitles(
        video_id, 
        start_time=start_time, 
        end_time=end_time,
        language=language  # ⭐ Pass language preference
    )


@router.get("/{video_id}/at/{timestamp}", response_model=SubtitleSegment)
async def get_subtitle_at_time(
    video_id: str,
    timestamp: float,
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy subtitle tại thời điểm cụ thể
    
    Useful for:
    - Syncing with video playback
    - Jump to specific timestamp
    """
    segment = await service.get_segment_by_time(video_id, timestamp)
    if not segment:
        raise HTTPException(
            status_code=404, 
            detail=f"No subtitle found at timestamp {timestamp}"
        )
    return segment


# ============================================
# Search
# ============================================

@router.get("/{video_id}/search", response_model=List[SubtitleSegment])
async def search_subtitles(
    video_id: str,
    q: str = Query(..., min_length=2, description="Search query"),
    language: str = Query("vi", description="Search in this language (vi, zh, en)"),  # ⭐ NEW
    service: SubtitleService = Depends(get_service)
):
    """
    Tìm kiếm trong subtitles
    
    **Search in:**
    - Original text (English)
    - Translations (Vietnamese, Chinese, etc.)
    
    **Examples:**
    - `/subtitles/video123/search?q=hello&language=en` - Search English text
    - `/subtitles/video123/search?q=xin chào&language=vi` - Search Vietnamese translation
    - `/subtitles/video123/search?q=你好&language=zh` - Search Chinese translation
    """
    return await service.search_subtitles(
        video_id, 
        q,
        language=language  # ⭐ Search in specific language
    )


# ============================================
# Learning Features
# ============================================

@router.get("/{video_id}/highlights")
async def get_learning_highlights(
    video_id: str,
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy các điểm đáng chú ý cho học tập
    
    **Returns:**
    - Slang expressions
    - Idioms
    - Grammar errors (for practice)
    
    **Use cases:**
    - Show "Hard Parts" section in UI
    - Create focused practice exercises
    - Highlight interesting phrases
    """
    return await service.get_learning_highlights(video_id)


@router.post("/{subtitle_id}/explain")
async def explain_subtitle(
    subtitle_id: str,
    body: ExplainRequest,
    service: SubtitleService = Depends(get_service)
):
    """
    AI Explain Mode - Giải thích chi tiết câu này.

    Flutter gửi JSON body:
    ```json
    {"user_language": "vi", "source_language": "en", "user_question": "..."}
    ```
    """
    return await service.explain_segment(
        subtitle_id,
        body.user_question,
        user_language=body.user_language,
        source_language=body.source_language,
    )


# ============================================
# ⭐ NEW: Advanced Features
# ============================================

@router.get("/{video_id}/vocabulary")
async def get_video_vocabulary(
    video_id: str,
    min_difficulty: str = Query("A1", description="Minimum difficulty level"),
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy tất cả vocabulary từ video (không trùng lặp)
    
    **Use cases:**
    - Create flashcards
    - Export to Anki
    - Vocabulary review list
    
    **Difficulty levels:**
    - English: A1, A2, B1, B2, C1, C2
    - Chinese: HSK1, HSK2, HSK3, HSK4, HSK5, HSK6
    - Japanese: N5, N4, N3, N2, N1
    """
    return await service.get_vocabulary_summary(video_id)


@router.get("/{video_id}/statistics")
async def get_video_statistics(
    video_id: str,
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy thống kê chi tiết về video
    
    **Returns:**
    - Total segments
    - Total words
    - Average words per segment
    - Difficulty distribution
    - Special features count (slang, idioms, errors)
    - Available translation languages
    
    **Use cases:**
    - Show video difficulty level
    - Recommend appropriate videos for user level
    - Display "What you'll learn" preview
    """
    return await service.get_statistics(video_id)


# ============================================
# ⭐ NEW: Batch Operations (for mobile apps)
# ============================================

@router.get("/{video_id}/by-difficulty")
async def get_subtitles_by_difficulty(
    video_id: str,
    levels: List[str] = Query(..., description="Difficulty levels: A1,A2,B1,HSK1,N5,etc."),
    service: SubtitleService = Depends(get_service)
):
    """
    Lấy subtitles theo độ khó
    
    **Example:**
    ```
    GET /subtitles/video123/by-difficulty?levels=A1&levels=A2
    ```
    
    **Use cases:**
    - Show only beginner-friendly sentences
    - Progressive difficulty learning
    - Filter advanced content for review
    """
    from app.features.subtitles.repository import SubtitleRepository
    repo = SubtitleRepository()
    
    subtitles_data = await repo.get_by_difficulty(video_id, levels)
    
    # Normalize and return
    from app.features.subtitles.service import SubtitleService
    service_instance = SubtitleService()
    
    segments = []
    for sub in subtitles_data:
        try:
            sub = service_instance._normalize(sub)
            segments.append(SubtitleSegment(**sub))
        except Exception as e:
            continue
    
    return segments


# ============================================
# Admin/Debug Endpoints (Optional)
# ============================================

@router.post("/{subtitle_id}/update-analysis")
async def update_subtitle_analysis(
    subtitle_id: str,
    analysis_data: dict,
    service: SubtitleService = Depends(get_service)
):
    """
    Cập nhật AI analysis cho subtitle (Admin only)
    
    ⚠️ IMPORTANT: analysis_data must use wrapper objects:
    ```json
    {
      "vocabulary": {"words": [...]},
      "grammar_notes": {"notes": [...]},
      "translations": {"vi": "...", "zh": "..."},
      "romanizations": {"pinyin": "..."}
    }
    ```
    """
    from app.features.subtitles.repository import SubtitleRepository
    repo = SubtitleRepository()
    
    success = await repo.update_analysis(subtitle_id, analysis_data)
    
    if not success:
        raise HTTPException(status_code=404, detail="Subtitle not found or update failed")
    
    return {"message": "Analysis updated successfully", "subtitle_id": subtitle_id}
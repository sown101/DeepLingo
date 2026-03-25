from pydantic import BaseModel, field_validator
from typing import Optional, List, Dict
from datetime import datetime
from enum import Enum


# ============================================
# Enums
# ============================================

class ProcessingStatus(str, Enum):
    PENDING = "pending"
    TRANSCRIPT_READY = "transcript_ready"  # ⭐ NEW (from database)
    AI_READY = "ai_ready"  # ⭐ NEW (from database)
    FAILED = "failed"


class SourceType(str, Enum):
    FEATURED = "featured"
    USER_IMPORT = "user_import"
    TRENDING = "trending"


# ============================================
# Request Models
# ============================================

class VideoCreateRequest(BaseModel):
    url: str
    
    # user_language: ngôn ngữ user chọn trong import dialog (Flutter gửi string)
    user_language: Optional[str] = None   # "vi" | "en" | "zh" | "ja" | ...

    # target_languages: backward compat — nếu client cũ gửi list
    target_languages: Optional[List[str]] = None

    def get_primary_language(self) -> str:
        """Trả về ngôn ngữ chính cần dịch."""
        if self.user_language:
            return self.user_language
        if self.target_languages:
            return self.target_languages[0]
        return "vi"  # default

    @field_validator('url')
    @classmethod
    def validate_url(cls, v):
        """Validate YouTube URL"""
        if not v:
            raise ValueError('URL is required')
        
        # Basic YouTube URL validation
        if 'youtube.com' not in v and 'youtu.be' not in v:
            raise ValueError('Must be a valid YouTube URL')
        
        return v


# ============================================
# Vocabulary & Grammar (for response)
# ============================================

class VocabularyItem(BaseModel):
    """Vocabulary item with multi-language support"""
    word: str
    meaning: Optional[str] = None  # English definition
    meaning_vi: Optional[str] = None
    meaning_zh: Optional[str] = None  # ⭐ NEW
    type: Optional[str] = None
    pronunciation: Optional[str] = None
    example: Optional[str] = None


class GrammarNote(BaseModel):
    """Grammar note item"""
    type: Optional[str] = None
    word: Optional[str] = None
    note: Optional[str] = None
    correction: Optional[str] = None
    severity: str = "info"


# ============================================
# Subtitle Segment (Embedded in Video Response)
# ============================================

class SubtitleSegment(BaseModel):
    """
    Subtitle segment for video detail response
    
    ⚠️ IMPORTANT: This uses simplified structure for API response
    For full subtitle data with JSONB wrappers, use subtitles endpoints
    """
    id: str
    video_id: str
    start_time: float
    end_time: float
    sequence_number: int
    text: str
    
    # ⭐ Multi-language translations
    translations: Dict[str, str] = {}  # {"vi": "...", "zh": "...", "en": "..."}
    romanizations: Dict[str, str] = {}  # {"pinyin": "...", "romaji": "..."}
    
    # ⭐ Simplified AI analysis (flat arrays for easier consumption)
    grammar_notes: List[GrammarNote] = []
    vocabulary: List[VocabularyItem] = []
    sentence_structure: Optional[dict] = None
    
    # Flags
    has_slang: bool = False
    has_idiom: bool = False
    has_grammar_error: bool = False
    difficulty_level: Optional[str] = None
    
    # Metadata
    word_count: Optional[int] = None
    speaking_rate: Optional[float] = None
    
    class Config:
        from_attributes = True
    
    # ============================================
    # Helper methods
    # ============================================
    
    @classmethod
    def from_db_row(cls, row: dict) -> "SubtitleSegment":
        """
        Convert database row (with JSONB wrappers) to API response format
        
        Database format:
        - vocabulary: {"words": [...]}
        - grammar_notes: {"notes": [...]}
        
        API format (this model):
        - vocabulary: [...]  (flat array)
        - grammar_notes: [...]  (flat array)
        """
        # Extract vocabulary from wrapper
        vocab_data = row.get("vocabulary", {})
        if isinstance(vocab_data, dict) and "words" in vocab_data:
            vocabulary = [VocabularyItem(**item) for item in vocab_data["words"]]
        else:
            vocabulary = []
        
        # Extract grammar_notes from wrapper
        grammar_data = row.get("grammar_notes", {})
        if isinstance(grammar_data, dict) and "notes" in grammar_data:
            grammar_notes = [GrammarNote(**item) for item in grammar_data["notes"]]
        else:
            grammar_notes = []
        
        return cls(
            id=str(row["id"]),
            video_id=row["video_id"],
            start_time=row["start_time"],
            end_time=row["end_time"],
            sequence_number=row["sequence_number"],
            text=row["text"],
            translations=row.get("translations", {}),
            romanizations=row.get("romanizations", {}),
            grammar_notes=grammar_notes,
            vocabulary=vocabulary,
            sentence_structure=row.get("sentence_structure"),
            has_slang=row.get("has_slang", False),
            has_idiom=row.get("has_idiom", False),
            has_grammar_error=row.get("has_grammar_error", False),
            difficulty_level=row.get("difficulty_level"),
            word_count=row.get("word_count"),
            speaking_rate=row.get("speaking_rate")
        )


# ============================================
# Video Response Models
# ============================================

class VideoDetailResponse(BaseModel):
    """
    Complete video detail with subtitles and metadata
    """
    # Basic Info
    video_id: str
    title: str
    channel_name: str
    thumbnail_url: str
    duration: int
    view_count: int
    published_at: Optional[datetime] = None
    
    # ⭐ Multi-language support
    original_language: str = "en"  # en, zh, ja, ko
    available_translations: List[str] = ["vi"]  # ["vi", "zh", "en"]
    
    # Processing
    processing_status: str
    processing_error: Optional[str] = None  # ⭐ NEW: Show error if failed
    has_transcript: bool
    has_ai_analysis: bool
    
    # Content (if processed)
    subtitles: List[SubtitleSegment] = []
    ai_vocabulary: List[VocabularyItem] = []
    
    # ⭐ NEW: Statistics
    total_segments: int = 0
    difficulty_distribution: Dict[str, int] = {}  # {"A1": 5, "B1": 10, ...}
    
    # User-specific (if user_id provided)
    is_in_library: bool = False
    watch_progress: float = 0.0
    
    class Config:
        from_attributes = True


class VideoListItem(BaseModel):
    """
    Simplified video item for list views (no subtitles)
    """
    video_id: str
    title: str
    channel_name: str
    thumbnail_url: str
    duration: int
    view_count: int
    
    # ⭐ Multi-language
    original_language: str = "en"
    available_translations: List[str] = ["vi"]
    
    # Processing
    processing_status: str
    has_transcript: bool
    has_ai_analysis: bool
    
    # ⭐ Quick stats
    total_segments: int = 0
    difficulty_level: Optional[str] = None  # Average difficulty
    
    # User-specific
    is_in_library: bool = False
    
    class Config:
        from_attributes = True


# ============================================
# Legacy Support (⭐ For backward compatibility)
# ============================================

class SubtitleSegmentLegacy(BaseModel):
    """
    Legacy format - DEPRECATED
    Use SubtitleSegment with translations dict instead
    """
    id: str
    video_id: str
    start_time: float
    end_time: float
    sequence_number: int
    text: str
    text_vi: Optional[str] = None  # ⚠️ DEPRECATED - use translations["vi"]
    
    grammar_notes: List[dict] = []
    vocabulary: List[dict] = []
    sentence_structure: Optional[dict] = None
    
    has_slang: bool = False
    has_idiom: bool = False
    has_grammar_error: bool = False
    difficulty_level: Optional[str] = None
    
    word_count: Optional[int] = None
    speaking_rate: Optional[float] = None
    
    class Config:
        from_attributes = True


# ============================================
# Processing Status Response
# ============================================

class VideoProcessingStatus(BaseModel):
    """Real-time processing status"""
    video_id: str
    status: str
    progress: int = 0  # 0-100
    current_step: Optional[str] = None
    error: Optional[str] = None
    
    # Estimates
    estimated_completion_time: Optional[int] = None  # seconds
    
    class Config:
        from_attributes = True
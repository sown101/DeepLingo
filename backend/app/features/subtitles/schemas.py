from pydantic import BaseModel, Field
from typing import Optional, List, Dict


# ============================================
# Grammar & Vocabulary Items
# ============================================

class GrammarNote(BaseModel):
    """Single grammar note item"""
    type: Optional[str] = None  # slang | idiom | grammar_error | informal | tense | etc.
    word: Optional[str] = None
    note: Optional[str] = None
    correction: Optional[str] = None
    severity: str = "info"  # info | warning | error


class VocabularyItem(BaseModel):
    """Single vocabulary item with multi-language support"""
    word: str
    meaning: Optional[str] = None  # English definition
    meaning_vi: Optional[str] = None  # Vietnamese
    meaning_zh: Optional[str] = None  # Chinese (⭐ NEW)
    type: Optional[str] = None  # noun, verb, adjective, etc.
    pronunciation: Optional[str] = None  # IPA or romanization
    example: Optional[str] = None


# ============================================
# JSONB Wrapper Models (⭐ NEW for database)
# ============================================

class GrammarNotesWrapper(BaseModel):
    """Wrapper for grammar_notes JSONB: {"notes": [...]}"""
    notes: List[GrammarNote] = []


class VocabularyWrapper(BaseModel):
    """Wrapper for vocabulary JSONB: {"words": [...]}"""
    words: List[VocabularyItem] = []


# ============================================
# Sentence Structure
# ============================================

class SentenceStructure(BaseModel):
    """Sentence structure analysis (ALL fields optional)"""
    subject: Optional[str] = None
    verb: Optional[str] = None
    object: Optional[str] = Field(default=None, alias="obj")
    complements: List[str] = []
    pattern: Optional[str] = None  # SVO, SV, etc. (⭐ OPTIONAL to avoid crashes)

    class Config:
        populate_by_name = True


# ============================================
# Subtitle Segment (Main model)
# ============================================

class SubtitleSegment(BaseModel):
    """
    Single subtitle segment with multi-language support
    
    ⚠️ IMPORTANT: Database uses JSONB wrapper objects:
    - vocabulary: {"words": [...]}
    - grammar_notes: {"notes": [...]}
    - translations: {"vi": "...", "zh": "...", "en": "..."}
    - romanizations: {"pinyin": "...", "romaji": "..."}
    """
    id: str
    video_id: str
    start_time: float
    end_time: float
    sequence_number: int
    text: str

    # ⭐ Multi-language translations (JSONB)
    translations: Dict[str, str] = {}  # {"vi": "...", "zh": "...", "en": "..."}
    romanizations: Dict[str, str] = {}  # {"pinyin": "...", "romaji": "..."}

    # ⭐ AI Analysis (using wrapper models for database compatibility)
    vocabulary: VocabularyWrapper = Field(default_factory=VocabularyWrapper)
    grammar_notes: GrammarNotesWrapper = Field(default_factory=GrammarNotesWrapper)
    sentence_structure: Optional[SentenceStructure] = None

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

    def get_translation(self, lang: str, fallback: str = "en") -> Optional[str]:
        """Get translation by language code with fallback"""
        return self.translations.get(lang) or self.translations.get(fallback)

    def get_romanization(self, system: str = "pinyin") -> Optional[str]:
        """Get romanization by system (pinyin, romaji, etc.)"""
        return self.romanizations.get(system)

    @property
    def vocabulary_list(self) -> List[VocabularyItem]:
        """Get vocabulary items as list (for backward compatibility)"""
        return self.vocabulary.words if self.vocabulary else []

    @property
    def grammar_notes_list(self) -> List[GrammarNote]:
        """Get grammar notes as list (for backward compatibility)"""
        return self.grammar_notes.notes if self.grammar_notes else []


# ============================================
# Response Wrapper
# ============================================

class SubtitlesResponse(BaseModel):
    """Response containing all subtitles for a video"""
    video_id: str
    total_segments: int
    duration: float
    segments: List[SubtitleSegment]
    
    # ⭐ NEW: Available languages info
    available_translations: List[str] = []  # ["vi", "zh", "en"]
    has_romanization: bool = False
    
    class Config:
        from_attributes = True


# ============================================
# Legacy Support (⭐ For backward compatibility)
# ============================================

# Keep old models for APIs that haven't migrated yet
class SubtitleSegmentLegacy(BaseModel):
    """Legacy format (flat structure) - will be deprecated"""
    id: str
    video_id: str
    start_time: float
    end_time: float
    sequence_number: int
    text: str
    text_vi: Optional[str] = None  # ⚠️ DEPRECATED - use translations["vi"]
    
    grammar_notes: List[GrammarNote] = []
    vocabulary: List[VocabularyItem] = []
    sentence_structure: Optional[SentenceStructure] = None
    
    has_slang: bool = False
    has_idiom: bool = False
    has_grammar_error: bool = False
    difficulty_level: Optional[str] = None
    
    word_count: Optional[int] = None
    speaking_rate: Optional[float] = None
    
    class Config:
        from_attributes = True
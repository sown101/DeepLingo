from app.db.supabase import supabase
from typing import List, Optional, Dict
from uuid import UUID
import logging

logger = logging.getLogger(__name__)

class SubtitleRepository:
    def __init__(self):
        self.table = "subtitles"
    
    async def create(self, subtitle_data: dict) -> Optional[Dict]:
        """
        Tạo subtitle segment mới
        
        ⚠️ IMPORTANT: subtitle_data phải có format đúng cho database:
        - vocabulary: {"words": [...]}  (wrapper object)
        - grammar_notes: {"notes": [...]}  (wrapper object)
        - translations: {"vi": "...", "zh": "..."}
        - romanizations: {"pinyin": "..."}
        """
        if not supabase:
            logger.warning("Supabase not configured")
            return None
        
        try:
            result = supabase.table(self.table).insert(subtitle_data).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error creating subtitle: {e}")
            raise
    
    async def bulk_create(self, subtitles: List[dict]) -> bool:
        """
        Tạo nhiều subtitles cùng lúc (bulk insert)
        
        ⚠️ IMPORTANT: Each subtitle must have correct JSONB structure
        """
        if not supabase or not subtitles:
            return False
        
        try:
            result = supabase.table(self.table).insert(subtitles).execute()
            logger.info(f"✅ Inserted {len(subtitles)} subtitles")
            return True
        except Exception as e:
            logger.error(f"Error bulk creating subtitles: {e}")
            raise
    
    async def get_by_video(
        self, 
        video_id: str,
        start_time: float = None,
        end_time: float = None
    ) -> List[Dict]:
        """Lấy subtitles của video (có thể filter theo time range)"""
        if not supabase:
            return []
        
        try:
            query = supabase.table(self.table)\
                .select("*")\
                .eq("video_id", video_id)\
                .order("sequence_number")
            
            if start_time is not None:
                query = query.gte("start_time", start_time)
            if end_time is not None:
                query = query.lte("end_time", end_time)
            
            result = query.execute()
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting subtitles: {e}")
            return []
    
    async def get_by_id(self, subtitle_id: str) -> Optional[Dict]:
        """Lấy 1 subtitle cụ thể"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("id", subtitle_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error getting subtitle by id: {e}")
            return None
    
    async def search_by_text(
        self, 
        video_id: str, 
        search_text: str
    ) -> List[Dict]:
        """
        Tìm kiếm trong subtitle theo text (English text only)
        
        ⭐ For JSONB search in translations, use search_by_translation()
        """
        if not supabase:
            return []
        
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("video_id", video_id)\
                .ilike("text", f"%{search_text}%")\
                .order("sequence_number")\
                .execute()
            
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error searching subtitles: {e}")
            return []
    
    # ============================================
    # ⭐ NEW: JSONB Query Methods
    # ============================================
    
    async def search_by_translation(
        self,
        video_id: str,
        search_text: str,
        language: str = "vi"
    ) -> List[Dict]:
        """
        Search in translations JSONB
        
        Uses PostgreSQL JSONB operators:
        - translations->>'vi' extracts Vietnamese translation
        
        Example:
            search_by_translation("video123", "xin chào", "vi")
        """
        if not supabase:
            return []
        
        try:
            # Use RPC to call database function (more efficient)
            result = supabase.rpc(
                "search_subtitles",
                {
                    "p_video_id": video_id,
                    "p_query": search_text,
                    "p_lang": language
                }
            ).execute()
            
            return result.data if result.data else []
            
        except Exception as e:
            logger.warning(f"RPC search failed, falling back to client-side: {e}")
            
            # Fallback: Get all and filter client-side
            all_subs = await self.get_by_video(video_id)
            results = []
            
            for sub in all_subs:
                translations = sub.get("translations", {})
                if isinstance(translations, dict):
                    trans_text = translations.get(language, "")
                    if search_text.lower() in trans_text.lower():
                        results.append(sub)
            
            return results
    
    async def get_by_difficulty(
        self,
        video_id: str,
        difficulty_levels: List[str]
    ) -> List[Dict]:
        """
        Get subtitles by difficulty level
        
        Example:
            get_by_difficulty("video123", ["A1", "A2", "HSK1"])
        """
        if not supabase:
            return []
        
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("video_id", video_id)\
                .in_("difficulty_level", difficulty_levels)\
                .order("sequence_number")\
                .execute()
            
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting subtitles by difficulty: {e}")
            return []
    
    async def get_flagged_segments(
        self, 
        video_id: str,
        flag_type: str = "all"  # slang | idiom | grammar_error | all
    ) -> List[Dict]:
        """Lấy các segment có cờ đặc biệt"""
        if not supabase:
            return []
        
        try:
            query = supabase.table(self.table)\
                .select("*")\
                .eq("video_id", video_id)
            
            if flag_type == "slang":
                query = query.eq("has_slang", True)
            elif flag_type == "idiom":
                query = query.eq("has_idiom", True)
            elif flag_type == "grammar_error":
                query = query.eq("has_grammar_error", True)
            else:  # all
                query = query.or_(
                    "has_slang.eq.true,has_idiom.eq.true,has_grammar_error.eq.true"
                )
            
            query = query.order("sequence_number")
            result = query.execute()
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting flagged segments: {e}")
            return []
    
    async def update_analysis(
        self, 
        subtitle_id: str, 
        analysis_data: dict
    ) -> bool:
        """
        Cập nhật AI analysis cho subtitle
        
        ⚠️ analysis_data should contain JSONB wrapper objects:
        {
            "vocabulary": {"words": [...]},
            "grammar_notes": {"notes": [...]},
            "translations": {"vi": "...", "zh": "..."},
            etc.
        }
        """
        if not supabase:
            return False
        
        try:
            result = supabase.table(self.table)\
                .update(analysis_data)\
                .eq("id", subtitle_id)\
                .execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Error updating subtitle analysis: {e}")
            return False
    
    # ============================================
    # ⭐ NEW: Statistics & Aggregation
    # ============================================
    
    async def get_video_stats(self, video_id: str) -> Dict:
        """
        Get statistics for a video using materialized view
        
        Returns data from mv_video_stats if available
        """
        if not supabase:
            return {}
        
        try:
            # Try to get from materialized view first
            result = supabase.from_("mv_video_stats")\
                .select("*")\
                .eq("video_id", video_id)\
                .execute()
            
            if result.data and len(result.data) > 0:
                return result.data[0]
            
            # Fallback: manual aggregation
            return await self._calculate_stats_manual(video_id)
            
        except Exception as e:
            logger.error(f"Error getting video stats: {e}")
            return {}
    
    async def _calculate_stats_manual(self, video_id: str) -> Dict:
        """Fallback: Calculate stats manually"""
        subtitles = await self.get_by_video(video_id)
        
        stats = {
            "total_segments": len(subtitles),
            "beginner_segments": 0,
            "intermediate_segments": 0,
            "advanced_segments": 0,
            "slang_count": 0,
            "idiom_count": 0,
            "grammar_error_count": 0,
        }
        
        beginner_levels = {"A1", "A2", "HSK1", "HSK2", "N5", "N4"}
        intermediate_levels = {"B1", "B2", "HSK3", "HSK4", "N3", "N2"}
        advanced_levels = {"C1", "C2", "HSK5", "HSK6", "N1"}
        
        for sub in subtitles:
            level = sub.get("difficulty_level")
            if level in beginner_levels:
                stats["beginner_segments"] += 1
            elif level in intermediate_levels:
                stats["intermediate_segments"] += 1
            elif level in advanced_levels:
                stats["advanced_segments"] += 1
            
            if sub.get("has_slang"):
                stats["slang_count"] += 1
            if sub.get("has_idiom"):
                stats["idiom_count"] += 1
            if sub.get("has_grammar_error"):
                stats["grammar_error_count"] += 1
        
        return stats
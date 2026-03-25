from app.db.supabase import supabase
from typing import Optional, Dict, List
import logging

logger = logging.getLogger(__name__)

class VideoRepository:
    def __init__(self):
        self.table = "videos"
    
    async def create(self, video_data: dict) -> Optional[Dict]:
        """Tạo video mới"""
        if not supabase:
            logger.warning("⚠️ Supabase chưa được cấu hình")
            return None
            
        try:
            result = supabase.table(self.table).insert(video_data).execute()
            return result.data[0] if result.data else None
            
        except Exception as e:
            logger.error(f"Lỗi tạo video: {e}")
            raise
    
    async def get_by_video_id(self, video_id: str) -> Optional[Dict]:
        """Lấy video theo video_id"""
        if not supabase:
            return None
            
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("video_id", video_id)\
                .execute()
            
            return result.data[0] if result.data else None
            
        except Exception as e:
            logger.error(f"Lỗi lấy video: {e}")
            return None
    
    async def get_by_id(self, id: str) -> Optional[Dict]:
        """Lấy video theo UUID"""
        if not supabase:
            return None
            
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("id", id)\
                .execute()
            
            return result.data[0] if result.data else None
            
        except Exception as e:
            logger.error(f"Lỗi lấy video by id: {e}")
            return None
    
    async def update(self, video_id: str, update_data: dict) -> bool:
        """Cập nhật video"""
        if not supabase:
            return False
            
        try:
            result = supabase.table(self.table)\
                .update(update_data)\
                .eq("video_id", video_id)\
                .execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Lỗi cập nhật video: {e}")
            return False
    
    async def update_status(self, video_id: str, status: str) -> bool:
        """Cập nhật processing status"""
        return await self.update(video_id, {"processing_status": status})
    
    async def update_flags(self, video_id: str, **flags) -> bool:
        """Cập nhật content flags"""
        return await self.update(video_id, flags)
    
    async def get_all(
        self,
        source_type: str = None,
        processing_status: str = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict]:
        """Lấy danh sách videos"""
        if not supabase:
            return []
            
        try:
            query = supabase.table(self.table).select("*")
            
            if source_type:
                query = query.eq("source_type", source_type)
            if processing_status:
                query = query.eq("processing_status", processing_status)
            
            query = query.order("created_at", desc=True)\
                .range(offset, offset + limit - 1)
            
            result = query.execute()
            return result.data if result.data else []
            
        except Exception as e:
            logger.error(f"Lỗi lấy danh sách videos: {e}")
            return []
    
    async def video_exists(self, video_id: str) -> bool:
        """Kiểm tra video đã tồn tại chưa"""
        video = await self.get_by_video_id(video_id)
        return video is not None

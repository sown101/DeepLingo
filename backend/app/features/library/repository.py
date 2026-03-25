from app.db.supabase import supabase
from typing import List, Optional, Dict
import logging

logger = logging.getLogger(__name__)

class LibraryRepository:
    def __init__(self):
        self.table = "user_library"
    
    async def add_item(self, user_id: str, video_id: str) -> Optional[Dict]:
        """Thêm video vào library"""
        if not supabase:
            return None
        
        try:
            data = {
                "user_id": user_id,
                "video_id": video_id,
                "status": "added"
            }
            
            result = supabase.table(self.table).insert(data).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            # Video đã tồn tại trong library
            if "unique" in str(e).lower():
                logger.warning(f"Video {video_id} already in library for user {user_id}")
                return await self.get_item(user_id, video_id)
            logger.error(f"Error adding to library: {e}")
            raise
    
    async def get_item(self, user_id: str, video_id: str) -> Optional[Dict]:
        """Lấy 1 item trong library"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .select("*, videos(title, thumbnail_url, duration)")\
                .eq("user_id", user_id)\
                .eq("video_id", video_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error getting library item: {e}")
            return None
    
    async def get_all(
        self, 
        user_id: str,
        status: str = None,
        is_favorite: bool = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict]:
        """Lấy tất cả items trong library của user"""
        if not supabase:
            return []
        
        try:
            query = supabase.table(self.table)\
                .select("*, videos(title, thumbnail_url, duration)")\
                .eq("user_id", user_id)
            
            if status:
                query = query.eq("status", status)
            if is_favorite is not None:
                query = query.eq("is_favorite", is_favorite)
            
            query = query.order("last_watched_at", desc=True)\
                .range(offset, offset + limit - 1)
            
            result = query.execute()
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting library: {e}")
            return []
    
    async def update_item(
        self, 
        user_id: str, 
        video_id: str, 
        update_data: dict
    ) -> Optional[Dict]:
        """Cập nhật library item"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .update(update_data)\
                .eq("user_id", user_id)\
                .eq("video_id", video_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error updating library item: {e}")
            raise
    
    async def update_progress(
        self, 
        user_id: str, 
        video_id: str,
        last_watched_time: float,
        total_watch_time: int
    ) -> bool:
        """Cập nhật tiến độ xem"""
        if not supabase:
            return False
        
        try:
            # Increment watch count
            result = supabase.rpc(
                'increment_watch_count',
                {'p_user_id': user_id, 'p_video_id': video_id}
            ).execute()
            
            # Update times
            update_data = {
                "last_watched_time": last_watched_time,
                "total_watch_time": total_watch_time,
                "last_watched_at": "now()"
            }
            
            await self.update_item(user_id, video_id, update_data)
            return True
        except Exception as e:
            logger.error(f"Error updating progress: {e}")
            return False
    
    async def remove_item(self, user_id: str, video_id: str) -> bool:
        """Xóa video khỏi library"""
        if not supabase:
            return False
        
        try:
            result = supabase.table(self.table)\
                .delete()\
                .eq("user_id", user_id)\
                .eq("video_id", video_id)\
                .execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Error removing from library: {e}")
            return False
    
    async def get_statistics(self, user_id: str) -> dict:
        """Lấy thống kê library của user"""
        if not supabase:
            return {}
        
        try:
            result = supabase.table(self.table)\
                .select("status, is_favorite")\
                .eq("user_id", user_id)\
                .execute()
            
            data = result.data if result.data else []
            
            return {
                "total_videos": len(data),
                "favorites": len([d for d in data if d.get('is_favorite')]),
                "watching": len([d for d in data if d.get('status') == 'watching']),
                "completed": len([d for d in data if d.get('status') == 'completed'])
            }
        except Exception as e:
            logger.error(f"Error getting statistics: {e}")
            return {}
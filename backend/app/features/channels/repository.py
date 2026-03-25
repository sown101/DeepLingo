from app.db.supabase import supabase
from typing import List, Optional, Dict
import logging

logger = logging.getLogger(__name__)

class ChannelRepository:
    def __init__(self):
        self.table = "channels"
    
    async def create(self, channel_data: dict) -> Optional[Dict]:
        """Tạo channel mới"""
        if not supabase:
            logger.warning("Supabase not configured")
            return None
        
        try:
            result = supabase.table(self.table).insert(channel_data).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            # Handle duplicate
            if "unique" in str(e).lower():
                logger.warning(f"Channel {channel_data.get('channel_id')} already exists")
                return await self.get_by_channel_id(channel_data.get('channel_id'))
            logger.error(f"Error creating channel: {e}")
            raise
    
    async def get_by_id(self, channel_id: str) -> Optional[Dict]:
        """Lấy channel theo UUID"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("id", channel_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error getting channel by id: {e}")
            return None
    
    async def get_by_channel_id(self, channel_id: str) -> Optional[Dict]:
        """Lấy channel theo channel_id (YouTube channel ID)"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .select("*")\
                .eq("channel_id", channel_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error getting channel by channel_id: {e}")
            return None
    
    async def get_featured(
        self, 
        category: str = None,
        limit: int = 20,
        offset: int = 0
    ) -> List[Dict]:
        """Lấy danh sách featured channels"""
        if not supabase:
            return []
        
        try:
            query = supabase.table(self.table)\
                .select("*")\
                .eq("is_featured", True)\
                .eq("sync_status", "active")
            
            if category:
                query = query.eq("category", category)
            
            query = query.order("subscriber_count", desc=True)\
                .range(offset, offset + limit - 1)
            
            result = query.execute()
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting featured channels: {e}")
            return []
    
    async def get_all(
        self,
        is_featured: bool = None,
        category: str = None,
        limit: int = 50
    ) -> List[Dict]:
        """Lấy tất cả channels"""
        if not supabase:
            return []
        
        try:
            query = supabase.table(self.table).select("*")
            
            if is_featured is not None:
                query = query.eq("is_featured", is_featured)
            if category:
                query = query.eq("category", category)
            
            query = query.order("created_at", desc=True).limit(limit)
            
            result = query.execute()
            return result.data if result.data else []
        except Exception as e:
            logger.error(f"Error getting all channels: {e}")
            return []
    
    async def update(self, channel_id: str, update_data: dict) -> Optional[Dict]:
        """Cập nhật channel"""
        if not supabase:
            return None
        
        try:
            result = supabase.table(self.table)\
                .update(update_data)\
                .eq("channel_id", channel_id)\
                .execute()
            
            return result.data[0] if result.data else None
        except Exception as e:
            logger.error(f"Error updating channel: {e}")
            raise
    
    async def update_sync_status(
        self, 
        channel_id: str, 
        status: str,
        error_message: str = None
    ) -> bool:
        """Cập nhật trạng thái sync"""
        if not supabase:
            return False
        
        try:
            update_data = {
                "sync_status": status,
                "last_sync_at": "now()"
            }
            
            if error_message:
                update_data["description"] = error_message  # Store error in description temporarily
            
            result = supabase.table(self.table)\
                .update(update_data)\
                .eq("channel_id", channel_id)\
                .execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Error updating sync status: {e}")
            return False
    
    async def delete(self, channel_id: str) -> bool:
        """Xóa channel"""
        if not supabase:
            return False
        
        try:
            result = supabase.table(self.table)\
                .delete()\
                .eq("channel_id", channel_id)\
                .execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Error deleting channel: {e}")
            return False
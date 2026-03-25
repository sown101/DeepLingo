from app.features.library.repository import LibraryRepository
from app.features.library.schemas import (
    LibraryItem,
    LibraryResponse,
    UpdateLibraryRequest,
    UpdateProgressRequest,
    LibraryStatus
)
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)

class LibraryService:
    def __init__(self):
        self.repo = LibraryRepository()
    
    async def add_to_library(
        self, 
        user_id: str, 
        video_id: str
    ) -> LibraryItem:
        """Thêm video vào library"""
        item_data = await self.repo.add_item(user_id, video_id)
        if not item_data:
            raise Exception("Failed to add to library")
        
        return LibraryItem(**item_data)
    
    async def get_library(
        self,
        user_id: str,
        status: Optional[str] = None,
        is_favorite: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0
    ) -> LibraryResponse:
        """Lấy library của user"""
        items_data = await self.repo.get_all(
            user_id, 
            status, 
            is_favorite, 
            limit, 
            offset
        )
        
        items = [self._map_to_library_item(item) for item in items_data]
        stats = await self.repo.get_statistics(user_id)
        
        return LibraryResponse(
            items=items,
            total=stats.get('total_videos', 0),
            favorites_count=stats.get('favorites', 0),
            completed_count=stats.get('completed', 0)
        )
    
    async def update_library_item(
        self,
        user_id: str,
        video_id: str,
        update_data: UpdateLibraryRequest
    ) -> LibraryItem:
        """Cập nhật library item"""
        update_dict = update_data.dict(exclude_none=True)
        
        result = await self.repo.update_item(user_id, video_id, update_dict)
        if not result:
            raise Exception("Failed to update library item")
        
        return LibraryItem(**result)
    
    async def update_watch_progress(
        self,
        user_id: str,
        video_id: str,
        progress_data: UpdateProgressRequest
    ) -> bool:
        """Cập nhật tiến độ xem video"""
        return await self.repo.update_progress(
            user_id,
            video_id,
            progress_data.last_watched_time,
            progress_data.total_watch_time
        )
    
    async def toggle_favorite(
        self,
        user_id: str,
        video_id: str
    ) -> LibraryItem:
        """Toggle favorite status"""
        item = await self.repo.get_item(user_id, video_id)
        if not item:
            raise ValueError("Video not in library")
        
        new_status = not item.get('is_favorite', False)
        
        result = await self.repo.update_item(
            user_id, 
            video_id, 
            {"is_favorite": new_status}
        )
        
        return LibraryItem(**result)
    
    async def remove_from_library(
        self,
        user_id: str,
        video_id: str
    ) -> bool:
        """Xóa video khỏi library"""
        return await self.repo.remove_item(user_id, video_id)
    
    def _map_to_library_item(self, data: dict) -> LibraryItem:
        """Map DB data to LibraryItem schema"""
        video_info = data.pop('videos', {})
        
        return LibraryItem(
            **data,
            video_title=video_info.get('title'),
            video_thumbnail=video_info.get('thumbnail_url'),
            video_duration=video_info.get('duration')
        )
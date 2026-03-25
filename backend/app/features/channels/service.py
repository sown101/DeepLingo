from typing import List
from app.features.channels.repository import ChannelRepository
from app.features.channels.schemas import ChannelCreate, ChannelResponse
from app.services.video.youtube_service import YouTubeService
import logging

logger = logging.getLogger(__name__)

class ChannelService:
    def __init__(self):
        self.repo = ChannelRepository()
        self.youtube = YouTubeService()
    
    async def get_featured_channels(
        self, 
        category: str = None, 
        limit: int = 20
    ) -> List[ChannelResponse]:
        """Lấy danh sách kênh featured"""
        return await self.repo.get_featured(category, limit)
    
    async def add_featured_channel(self, channel_url: str) -> ChannelResponse:
        """Thêm kênh mới vào danh sách featured"""
        # 1. Lấy metadata từ YouTube
        channel_info = self.youtube.get_channel_info(channel_url)
        
        # 2. Tạo channel data
        channel_data = ChannelCreate(
            channel_id=channel_info['id'],
            channel_name=channel_info['title'],
            channel_url=channel_url,
            description=channel_info.get('description'),
            thumbnail_url=channel_info.get('thumbnail'),
            is_featured=True,
            category="education"  # Có thể auto-detect bằng AI
        )
        
        # 3. Lưu vào DB
        channel = await self.repo.create(channel_data)
        
        # 4. Trigger sync videos (Background task)
        # await self.sync_channel_videos(channel.id)
        
        return channel
    
    async def sync_channel_videos(self, channel_id: str, max_videos: int = 50):
        """Đồng bộ video mới từ kênh"""
        # TODO: Implement background job để lấy video từ channel
        pass
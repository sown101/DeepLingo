from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class ChannelBase(BaseModel):
    channel_id: str
    channel_name: str
    channel_url: str
    description: Optional[str] = None
    thumbnail_url: Optional[str] = None

class ChannelCreate(ChannelBase):
    is_featured: bool = False
    category: Optional[str] = None

class ChannelResponse(ChannelBase):
    id: str
    subscriber_count: int
    is_featured: bool
    category: Optional[str]
    sync_status: str
    last_sync_at: Optional[datetime]
    created_at: datetime
    
    class Config:
        from_attributes = True

class FeaturedChannelsResponse(BaseModel):
    channels: list[ChannelResponse]
    total: int
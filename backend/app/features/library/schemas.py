from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from enum import Enum

class LibraryStatus(str, Enum):
    ADDED = "added"
    WATCHING = "watching"
    COMPLETED = "completed"
    ARCHIVED = "archived"

class AddToLibraryRequest(BaseModel):
    video_id: str

class UpdateLibraryRequest(BaseModel):
    status: Optional[LibraryStatus] = None
    is_favorite: Optional[bool] = None
    personal_notes: Optional[str] = None
    tags: Optional[List[str]] = None
    rating: Optional[int] = None

class UpdateProgressRequest(BaseModel):
    last_watched_time: float
    total_watch_time: int

class LibraryItem(BaseModel):
    id: str
    user_id: str
    video_id: str
    
    # Video info (joined)
    video_title: Optional[str] = None
    video_thumbnail: Optional[str] = None
    video_duration: Optional[int] = None
    
    # Status
    status: LibraryStatus
    
    # Progress
    last_watched_time: float
    total_watch_time: int
    watch_count: int
    completion_percentage: float
    
    # User data
    is_favorite: bool
    personal_notes: Optional[str] = None
    tags: List[str] = []
    rating: Optional[int] = None
    
    # Timestamps
    added_at: datetime
    last_watched_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class LibraryResponse(BaseModel):
    items: List[LibraryItem]
    total: int
    favorites_count: int
    completed_count: int
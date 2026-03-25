from supabase import create_client, Client
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

class SupabaseClient:
    _instance = None
    _client: Client = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._client is None:
            self._initialize_client()
    
    def _initialize_client(self):
        """Initialize Supabase client"""
        try:
            if settings.SUPABASE_URL and settings.SUPABASE_KEY:
                self._client = create_client(
                    settings.SUPABASE_URL, 
                    settings.SUPABASE_KEY
                )
                logger.info("✅ Supabase connected successfully")
            else:
                logger.warning("⚠️ Supabase credentials not configured")
        except Exception as e:
            logger.error(f"❌ Supabase connection failed: {e}")
    
    @property
    def client(self) -> Client:
        return self._client
    
    def is_connected(self) -> bool:
        return self._client is not None

# Singleton instance
supabase_client = SupabaseClient()
supabase = supabase_client.client

if supabase is None:
    logger.warning("⚠️ Supabase client is None. Check SUPABASE_URL/SUPABASE_KEY in .env")
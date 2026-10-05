"""Lazy PID-owned clients, including compatibility aliases used by API/worker imports."""
import logging
from supabase import Client, create_client
from app.platform.config import settings
from app.platform.process_clients import ProcessClientCache, ProcessClientProxy

logger = logging.getLogger(__name__)


def _close_client(client):
    # Supabase2.10 sync clients expose synchronous aclose/close. Avoid creating
    # unused network resources at shutdown. Hard-killed children rely on OS teardown.
    for resource, method in ((getattr(client, "_postgrest", None), "aclose"),
                             (getattr(client, "auth", None), "close")):
        if resource is not None and callable(getattr(resource, method, None)):
            try:
                getattr(resource, method)()
            except Exception:
                logger.warning("Supabase process resource close failed")


def _build_client(service):
    key = settings.SUPABASE_SERVICE_ROLE_KEY if service else settings.SUPABASE_KEY
    if not settings.SUPABASE_URL or not key:
        return None
    try:
        return create_client(settings.SUPABASE_URL, key)
    except Exception:
        # Vendor messages can contain sensitive endpoints/keys.
        logger.error("Supabase process client initialization failed")
        raise RuntimeError("Supabase client initialization failed") from None


class SupabaseClient:
    _instance = None
    service = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_cache"):
            self._cache = ProcessClientCache(lambda: _build_client(self.service), _close_client)

    @property
    def client(self) -> Client | None:
        return self._cache.get()

    def is_connected(self) -> bool:
        return self.client is not None


class SupabaseServiceClient(SupabaseClient):
    _instance = None
    service = True


supabase_client = SupabaseClient()
supabase_service_client = SupabaseServiceClient()
supabase = ProcessClientProxy(supabase_client)
supabase_service = ProcessClientProxy(supabase_service_client)


def close_process_clients():
    supabase_client._cache.shutdown()
    supabase_service_client._cache.shutdown()

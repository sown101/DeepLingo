"""Content module object graph and FastAPI dependency providers (migration in progress)."""
from app.modules.content.application.language_catalog import LanguageCatalogService
from app.platform.supabase import supabase
from app.repositories.v3.languages import LanguageRepository


def get_language_catalog_service() -> LanguageCatalogService:
    return LanguageCatalogService(languages=LanguageRepository(supabase))

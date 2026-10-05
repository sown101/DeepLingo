from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import get_current_user, require_self_scoped_user
from app.platform.supabase import supabase
from app.modules.identity.contracts import CurrentUser
from app.domain.models.v3 import Language, Profile, UserLanguagePreference
from app.domain.services.v3_foundation import V3FoundationService
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.profiles import ProfileRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository

router = APIRouter()


def get_v3_foundation_service() -> V3FoundationService:
    return V3FoundationService(
        profiles=ProfileRepository(supabase),
        languages=LanguageRepository(supabase),
        language_preferences=UserLanguagePreferenceRepository(supabase),
    )


@router.get("/languages", response_model=list[Language])
async def list_languages(
    service: V3FoundationService = Depends(get_v3_foundation_service),
) -> list[Language]:
    return service.list_languages()


@router.get("/me", response_model=CurrentUser)
async def read_current_user(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    return current_user


@router.get("/profile", response_model=Profile)
async def read_profile(
    current_user: CurrentUser = Depends(get_current_user),
    service: V3FoundationService = Depends(get_v3_foundation_service),
) -> Profile:
    profile = service.get_profile(current_user)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return profile


@router.get("/language-preferences", response_model=list[UserLanguagePreference])
async def list_language_preferences(
    current_user: CurrentUser = Depends(require_self_scoped_user),
    service: V3FoundationService = Depends(get_v3_foundation_service),
) -> list[UserLanguagePreference]:
    return service.list_language_preferences(current_user)

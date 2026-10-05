from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.domain.models.v3 import Language, Profile, UserLanguagePreference
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.profiles import ProfileRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository


class V3FoundationService:
    def __init__(
        self,
        profiles: ProfileRepository,
        languages: LanguageRepository,
        language_preferences: UserLanguagePreferenceRepository,
    ):
        self.profiles = profiles
        self.languages = languages
        self.language_preferences = language_preferences

    def list_languages(self) -> list[Language]:
        return self.languages.list_active()

    def get_profile(self, current_user: CurrentUser) -> Profile | None:
        return self.profiles.get_by_user_id(current_user.id)

    def list_language_preferences(
        self,
        current_user: CurrentUser,
    ) -> list[UserLanguagePreference]:
        return self.language_preferences.list_for_user(current_user.id)

    def get_language_preference(
        self,
        preference_id: UUID,
        current_user: CurrentUser,
    ) -> UserLanguagePreference | None:
        return self.language_preferences.get_for_user(preference_id, current_user.id)


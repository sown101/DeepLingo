from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.ports import LanguagePreferenceStore, ProfileStore
from app.modules.learner.domain.models import Profile, UserLanguagePreference


class LearnerProfileQueryService:
    def __init__(
        self,
        profiles: ProfileStore,
        language_preferences: LanguagePreferenceStore,
    ):
        self.profiles = profiles
        self.language_preferences = language_preferences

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

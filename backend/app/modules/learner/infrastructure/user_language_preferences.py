from datetime import datetime, timezone
from uuid import UUID

from app.modules.learner.domain.models import UserLanguagePreference
from app.platform.persistence import V3Repository


class UserLanguagePreferenceRepository(V3Repository):
    table_name = "user_language_preferences"

    def list_for_user(self, user_id: UUID) -> list[UserLanguagePreference]:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .order("is_primary", desc=True)
            .execute()
        )
        return [UserLanguagePreference(**row) for row in (result.data or [])]

    def get_for_user(self, preference_id: UUID, user_id: UUID) -> UserLanguagePreference | None:
        result = (
            self.table()
            .select("*")
            .eq("id", str(preference_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return UserLanguagePreference(**rows[0]) if rows else None

    def get_by_language_for_user(self, *, user_id: UUID, language_code: str) -> UserLanguagePreference | None:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("language_code", language_code)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return UserLanguagePreference(**rows[0]) if rows else None

    def get_profile_for_user(self, user_id: UUID) -> UserLanguagePreference | None:
        primary = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("is_primary", True)
            .limit(1)
            .execute()
        )
        rows = primary.data or []
        if rows:
            return UserLanguagePreference(**rows[0])
        preferences = self.list_for_user(user_id)
        return preferences[0] if preferences else None

    def upsert_for_user(self, *, user_id: UUID, language_code: str, data: dict) -> UserLanguagePreference:
        payload = {
            "user_id": str(user_id),
            "language_code": language_code,
            **data,
        }
        result = (
            self.table()
            .upsert(payload, on_conflict="user_id,language_code")
            .execute()
        )
        return UserLanguagePreference(**result.data[0])

    def upsert_profile_for_user(
        self,
        *,
        user_id: UUID,
        learning_language: str,
        support_language: str,
        extra: dict | None = None,
    ) -> UserLanguagePreference:
        updated_at = datetime.now(timezone.utc).isoformat()
        (
            self.table()
            .update({"is_primary": False, "updated_at": updated_at})
            .eq("user_id", str(user_id))
            .eq("is_primary", True)
            .execute()
        )
        return self.upsert_for_user(
            user_id=user_id,
            language_code=learning_language,
            data={
                "support_language_code": support_language,
                "is_primary": True,
                "updated_at": updated_at,
                **(extra or {}),
            },
        )

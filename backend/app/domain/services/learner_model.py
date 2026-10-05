from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.domain.models.learner import (
    ConceptMasteryRead,
    LearnerLanguageProfile,
    LearnerLanguageProfileUpdate,
    LanguagePreferenceUpsertRequest,
    LearnerInitializationResult,
    LearnerModelSnapshot,
    LearnerSkillState,
    SkillType,
)
from app.domain.models.v3 import Profile, UserLanguagePreference
from app.repositories.v3.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.languages import LanguageRepository
from app.repositories.v3.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.profiles import ProfileRepository
from app.repositories.v3.user_language_preferences import UserLanguagePreferenceRepository


class LearnerModelError(ValueError):
    pass


class LearnerModelService:
    def __init__(
        self,
        *,
        profiles: ProfileRepository,
        languages: LanguageRepository,
        language_preferences: UserLanguagePreferenceRepository,
        learner_skill_states: LearnerSkillStateRepository,
        concept_mastery: ConceptMasteryRepository,
        concepts: ConceptRepository,
    ):
        self.profiles = profiles
        self.languages = languages
        self.language_preferences = language_preferences
        self.learner_skill_states = learner_skill_states
        self.concept_mastery = concept_mastery
        self.concepts = concepts

    def get_profile(self, current_user: CurrentUser) -> Profile | None:
        return self.profiles.get_by_user_id(current_user.id)

    def list_language_preferences(self, current_user: CurrentUser) -> list[UserLanguagePreference]:
        return self.language_preferences.list_for_user(current_user.id)

    def get_language_profile(self, current_user: CurrentUser) -> LearnerLanguageProfile:
        preference = self.language_preferences.get_profile_for_user(current_user.id)
        if preference is None:
            return LearnerLanguageProfile()
        return self._language_profile(preference)

    def update_language_profile(
        self,
        current_user: CurrentUser,
        request: LearnerLanguageProfileUpdate,
    ) -> LearnerLanguageProfile:
        for language_code in (request.learning_language, request.support_language):
            if self.languages.get_active(language_code) is None:
                raise LearnerModelError(f"Unknown or inactive language: {language_code}")
        preference = self.language_preferences.upsert_profile_for_user(
            user_id=current_user.id,
            learning_language=request.learning_language,
            support_language=request.support_language,
        )
        return self._language_profile(preference)

    def upsert_language_preference(
        self,
        current_user: CurrentUser,
        *,
        language_code: str,
        request: LanguagePreferenceUpsertRequest,
    ) -> UserLanguagePreference:
        language_code = language_code.strip().casefold()
        if self.languages.get_active(language_code) is None:
            raise LearnerModelError(f"Unknown or inactive language: {language_code}")
        return self.language_preferences.upsert_for_user(
            user_id=current_user.id,
            language_code=language_code,
            data=request.model_dump(),
        )

    def list_skill_states(
        self,
        current_user: CurrentUser,
        *,
        language_code: str | None = None,
    ) -> list[LearnerSkillState]:
        normalized_language = language_code.strip().casefold() if language_code else None
        return self.learner_skill_states.list_for_user(current_user.id, normalized_language)

    def get_snapshot(self, current_user: CurrentUser) -> LearnerModelSnapshot:
        preferences = self.list_language_preferences(current_user)
        skill_states = self.list_skill_states(current_user)
        return LearnerModelSnapshot(
            user_id=current_user.id,
            profile=self.get_profile(current_user),
            language_preferences=preferences,
            skill_states=skill_states,
            missing_skill_states=self._missing_skill_states(preferences, skill_states),
        )

    def initialize(
        self,
        current_user: CurrentUser,
        *,
        language_codes: list[str],
        create_profile: bool = True,
    ) -> LearnerInitializationResult:
        profile_status = "skipped"
        if create_profile:
            existing_profile = self.profiles.get_by_user_id(current_user.id)
            if existing_profile is None:
                self.profiles.upsert_current_user(current_user.id)
                profile_status = "created"
            else:
                profile_status = "reused"

        if not language_codes:
            language_codes = [pref.language_code for pref in self.language_preferences.list_for_user(current_user.id)]

        initialized: list[LearnerSkillState] = []
        existing: list[LearnerSkillState] = []
        for language_code in _normalize_language_codes(language_codes):
            if self.languages.get_active(language_code) is None:
                raise LearnerModelError(f"Unknown or inactive language: {language_code}")
            for skill in SkillType:
                current_state = self.learner_skill_states.get_for_user(
                    user_id=current_user.id,
                    language_code=language_code,
                    skill=skill.value,
                )
                if current_state:
                    existing.append(current_state)
                    continue
                initialized.append(
                    self.learner_skill_states.upsert_initial(
                        user_id=current_user.id,
                        language_code=language_code,
                        skill=skill.value,
                    )
                )

        return LearnerInitializationResult(
            user_id=current_user.id,
            profile_status=profile_status,
            initialized_skill_states=initialized,
            existing_skill_states=existing,
        )

    def get_concept_mastery(self, current_user: CurrentUser, concept_id: UUID) -> ConceptMasteryRead:
        if self.concepts.get_by_id(concept_id) is None:
            raise LearnerModelError("Concept not found")
        mastery = self.concept_mastery.get_for_user(user_id=current_user.id, concept_id=concept_id)
        return ConceptMasteryRead(
            user_id=current_user.id,
            concept_id=concept_id,
            status="observed" if mastery else "absent",
            mastery=mastery,
        )

    def _missing_skill_states(
        self,
        preferences: list[UserLanguagePreference],
        skill_states: list[LearnerSkillState],
    ) -> list[dict[str, str]]:
        existing = {(state.language_code, state.skill.value) for state in skill_states}
        missing = []
        for preference in preferences:
            for skill in SkillType:
                key = (preference.language_code, skill.value)
                if key not in existing:
                    missing.append({"language_code": preference.language_code, "skill": skill.value})
        return missing

    @staticmethod
    def _language_profile(preference: UserLanguagePreference) -> LearnerLanguageProfile:
        support_language = preference.support_language_code
        return LearnerLanguageProfile(
            learning_language=preference.language_code,
            support_language=support_language,
            is_complete=bool(preference.language_code and support_language),
        )


def _normalize_language_codes(language_codes: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for code in language_codes:
        language_code = (code or "").strip().casefold()
        if not language_code:
            raise LearnerModelError("language_codes cannot contain empty values")
        if language_code not in seen:
            seen.add(language_code)
            normalized.append(language_code)
    return normalized

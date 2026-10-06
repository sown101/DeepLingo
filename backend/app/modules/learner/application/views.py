from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.learner.domain.models import ConceptMastery, LearnerSkillState, Profile, UserLanguagePreference


class ConceptMasteryRead(BaseModel):
    user_id: UUID
    concept_id: UUID
    status: str
    mastery: ConceptMastery | None = None


class LearnerModelSnapshot(BaseModel):
    user_id: UUID
    profile: Profile | None = None
    language_preferences: list[UserLanguagePreference] = Field(default_factory=list)
    skill_states: list[LearnerSkillState] = Field(default_factory=list)
    missing_skill_states: list[dict[str, str]] = Field(default_factory=list)


class LearnerInitializationResult(BaseModel):
    user_id: UUID
    profile_status: str
    initialized_skill_states: list[LearnerSkillState] = Field(default_factory=list)
    existing_skill_states: list[LearnerSkillState] = Field(default_factory=list)


class LearnerLanguageProfile(BaseModel):
    learning_language: str | None = None
    support_language: str | None = None
    is_complete: bool = False

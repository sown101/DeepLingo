from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.learner.domain.models import LearnerSkillState, Profile


class LearnerInitializationResult(BaseModel):
    user_id: UUID
    profile_status: str
    initialized_skill_states: list[LearnerSkillState] = Field(default_factory=list)
    existing_skill_states: list[LearnerSkillState] = Field(default_factory=list)


class LearnerLanguageProfile(BaseModel):
    learning_language: str | None = None
    support_language: str | None = None
    is_complete: bool = False
    declared_level: str | None = None
    daily_new_limit: int = 10

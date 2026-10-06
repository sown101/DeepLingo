from uuid import UUID

from app.modules.learner.domain.models import LearnerSkillState
from app.platform.persistence import V3Repository


class LearnerSkillStateRepository(V3Repository):
    table_name = "learner_skill_states"

    def list_for_user(self, user_id: UUID, language_code: str | None = None) -> list[LearnerSkillState]:
        query = self.table().select("*").eq("user_id", str(user_id)).order("language_code").order("skill")
        if language_code:
            query = query.eq("language_code", language_code)
        result = query.execute()
        return [LearnerSkillState(**row) for row in (result.data or [])]

    def get_for_user(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState | None:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("language_code", language_code)
            .eq("skill", skill)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return LearnerSkillState(**rows[0]) if rows else None

    def upsert_initial(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState:
        result = (
            self.table()
            .upsert(
                {
                    "user_id": str(user_id),
                    "language_code": language_code,
                    "skill": skill,
                    "score": 0,
                    "confidence": 0,
                    "sample_count": 0,
                },
                on_conflict="user_id,language_code,skill",
            )
            .execute()
        )
        return LearnerSkillState(**result.data[0])

    def upsert_state(self, data: dict) -> LearnerSkillState:
        result = (
            self.table()
            .upsert(data, on_conflict="user_id,language_code,skill")
            .execute()
        )
        return LearnerSkillState(**result.data[0])

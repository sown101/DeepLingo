from uuid import UUID

from app.modules.learner.domain.models import ConceptMastery
from app.platform.persistence import V3Repository


class ConceptMasteryRepository(V3Repository):
    table_name = "concept_mastery"

    def list_for_user(self, *, user_id: UUID) -> list[ConceptMastery]:
        """All mastery rows owned by one learner (summary projection)."""
        result = self.table().select("*").eq("user_id", str(user_id)).limit(20000).execute()
        return [ConceptMastery(**row) for row in (result.data or [])]

    def list_for_user_concepts(self, *, user_id: UUID, concept_ids: list[UUID]) -> list[ConceptMastery]:
        if not concept_ids:
            return []
        result = (self.table().select("*").eq("user_id", str(user_id))
                  .in_("concept_id", [str(item) for item in concept_ids]).execute())
        return [ConceptMastery(**row) for row in (result.data or [])]

    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("concept_id", str(concept_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return ConceptMastery(**rows[0]) if rows else None

    def upsert_for_user(self, data: dict) -> ConceptMastery:
        result = (
            self.table()
            .upsert(data, on_conflict="user_id,concept_id")
            .execute()
        )
        return ConceptMastery(**result.data[0])

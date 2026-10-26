"""Words the learner proved they know (ADR-020). Rows are written only by the
`v3.mark_concept_known` RPC; the learner may remove one to practise the word again."""
from __future__ import annotations

from uuid import UUID

from app.modules.learner.domain.concept_lists import KnownWord
from app.platform.persistence import V3Repository

MAX_LISTED = 2000


class KnownConceptRepository(V3Repository):
    table_name = "learner_known_concepts"

    def list_for_user(self, user_id: UUID) -> list[KnownWord]:
        rows = (
            self.table().select("concept_id,language_code,created_at").eq("user_id", str(user_id))
            .order("updated_at", desc=True).limit(MAX_LISTED).execute().data or []
        )
        return [KnownWord(**row) for row in rows]

    def concept_ids_for(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]:
        if not concept_ids:
            return set()
        rows = (
            self.table().select("concept_id").eq("user_id", str(user_id))
            .in_("concept_id", [str(item) for item in dict.fromkeys(concept_ids)]).execute().data or []
        )
        return {UUID(str(row["concept_id"])) for row in rows}

    def remove(self, user_id: UUID, *, concept_id: UUID) -> bool:
        result = self.table().delete().eq("user_id", str(user_id)).eq("concept_id", str(concept_id)).execute()
        return bool(result.data)

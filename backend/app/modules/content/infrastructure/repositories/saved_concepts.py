"""The learner's own Concept saves (`saved_concepts`, ADR-020 My words). Service-role writes
with an explicit learner filter; a save is a priority request, never learner state."""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.platform.persistence import V3Repository

MAX_LISTED = 2000


class SavedConceptRepository(V3Repository):
    table_name = "saved_concepts"

    def list_for_user(self, user_id: UUID) -> list[dict]:
        return (
            self.table().select("concept_id,save_source,created_at").eq("user_id", str(user_id))
            .order("created_at", desc=True).limit(MAX_LISTED).execute().data or []
        )

    def concept_ids_for(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]:
        if not concept_ids:
            return set()
        rows = (
            self.table().select("concept_id").eq("user_id", str(user_id))
            .in_("concept_id", [str(item) for item in dict.fromkeys(concept_ids)]).execute().data or []
        )
        return {UUID(str(row["concept_id"])) for row in rows}

    def save(self, user_id: UUID, *, concept_id: UUID, save_source: str,
             source_learning_object_id: UUID | None = None) -> dict:
        """Idempotent: saving a word again keeps the first save."""
        self.table().upsert(
            {
                "user_id": str(user_id), "concept_id": str(concept_id), "save_source": save_source,
                "source_learning_object_id": str(source_learning_object_id) if source_learning_object_id else None,
                "updated_at": datetime.now(UTC).isoformat(),
            },
            on_conflict="user_id,concept_id", ignore_duplicates=True,
        ).execute()
        rows = (
            self.table().select("concept_id,save_source,created_at").eq("user_id", str(user_id))
            .eq("concept_id", str(concept_id)).limit(1).execute().data or []
        )
        return rows[0]

    def remove(self, user_id: UUID, *, concept_id: UUID) -> bool:
        result = self.table().delete().eq("user_id", str(user_id)).eq("concept_id", str(concept_id)).execute()
        return bool(result.data)

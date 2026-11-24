from uuid import UUID

from app.platform.persistence import V3Repository


class ConceptImageRepository(V3Repository):
    table_name = "concept_images"

    def list_for(self, concept_ids: list[UUID]) -> list[dict]:
        if not concept_ids:
            return []
        return self.table().select("*").in_("concept_id", [str(item) for item in concept_ids]).execute().data or []

    def save(self, row: dict) -> None:
        self.table().upsert(row, on_conflict="concept_id", ignore_duplicates=True).execute()

    def list_personal(self, user_id: UUID, concept_ids: list[UUID]) -> list[dict]:
        if not concept_ids:
            return []
        return (self.client.schema(self.schema).table("learner_concept_images").select("*")
                .eq("user_id", str(user_id)).in_("concept_id", [str(item) for item in concept_ids]).execute().data or [])

    def save_personal(self, user_id: UUID, row: dict) -> None:
        self.client.schema(self.schema).table("learner_concept_images").upsert(
            row | {"user_id": str(user_id)}, on_conflict="user_id,concept_id",
        ).execute()

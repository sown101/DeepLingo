from uuid import UUID

from app.platform.persistence import V3Repository


class ConceptImageRepository(V3Repository):
    table_name = "concept_images"

    def _lease_rpc(self, name, concept_id, **params):
        return self.client.schema(self.schema).rpc(
            name, {"p_concept_id": str(concept_id), **params}
        ).execute().data

    def claim(self, concept_id: UUID) -> str | None:
        return self._lease_rpc("claim_concept_image_search", concept_id)

    def release(self, concept_id: UUID, token: str) -> None:
        self._lease_rpc("release_concept_image_search", concept_id, p_token=token)

    def store_claimed(self, concept_id: UUID, token: str, row: dict) -> dict | None:
        return self._lease_rpc("store_claimed_concept_image", concept_id, p_token=token, p_image=row)

    def list_for(self, concept_ids: list[UUID]) -> list[dict]:
        if not concept_ids:
            return []
        return self.table().select("*").in_("concept_id", [str(item) for item in concept_ids]).execute().data or []

    def save(self, row: dict) -> None:
        self.table().upsert(row, on_conflict="concept_id").execute()

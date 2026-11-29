"""Read evidence recorded by the review and speaking transactions."""
from __future__ import annotations

from uuid import UUID

from app.platform.persistence import MAX_SELECT_ROWS, V3Repository, fetch_pages, SelectTooLarge


class TargetEventRepository(V3Repository):
    table_name = "target_events"

    def list_for_concept(self, user_id: UUID, concept_id: UUID) -> list[dict]:
        query = (self.table().select("kind,outcome,occurred_at,context_key")
                 .eq("user_id", str(user_id)).eq("concept_id", str(concept_id))
                 .order("occurred_at").order("id"))
        rows = fetch_pages(query, MAX_SELECT_ROWS + 1)
        if len(rows) > MAX_SELECT_ROWS:
            raise SelectTooLarge(self.table_name)
        return rows

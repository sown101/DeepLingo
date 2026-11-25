"""The learner's own Concept saves and targets (`saved_concepts`, My words, L1a). Service-role
writes with an explicit learner filter; a save is a priority request, never learner state.

Since L1a the same row is the learner's target: `status` (active, suspended), `priority`,
`level_label`, `activated_at` and the ladder `rung`. The table name is historical."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from uuid import UUID

from app.platform.persistence import IN_CHUNK, V3Repository, fetch_pages

MAX_LISTED = 2000
TARGET_COLUMNS = ("id,concept_id,save_source,created_at,status,explicit,priority,level_label,rung,activated_at,"
                  "language_code,note,favorite")


class SavedConceptRepository(V3Repository):
    table_name = "saved_concepts"

    def list_for_user(self, user_id: UUID, *, language_code: str | None = None, status: str | None = None) -> list[dict]:
        query = self.table().select(TARGET_COLUMNS).eq("user_id", str(user_id))
        if language_code:
            query = query.eq("language_code", language_code)
        if status:
            query = query.eq("status", status)
        return fetch_pages(query.order("created_at", desc=True), MAX_LISTED)

    def update_personal(self, user_id: UUID, *, concept_id: UUID, fields: dict) -> dict | None:
        rows = (self.table().update(fields).eq("user_id", str(user_id)).eq("concept_id", str(concept_id))
                .execute().data or [])
        return rows[0] if rows else None

    def get(self, user_id: UUID, concept_id: UUID) -> dict | None:
        rows = (self.table().select(TARGET_COLUMNS + ",rung_revision").eq("user_id", str(user_id))
                .eq("concept_id", str(concept_id)).limit(1).execute().data or [])
        return rows[0] if rows else None

    def concept_ids_for(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]:
        return {UUID(str(row["concept_id"])) for row in
                self._subset(user_id, "concept_id", concept_ids, columns="concept_id")}

    def active_ids(self, user_id: UUID, concept_ids: list[UUID], language_code: str) -> set[UUID]:
        return {UUID(str(row["concept_id"])) for row in self._subset(
            user_id, "concept_id", concept_ids, columns="concept_id", language_code=language_code, status="active")}

    def list_by_saved_ids(self, user_id: UUID, saved_ids: list[UUID], *, language_code: str) -> list[dict]:
        rows = self._subset(user_id, "id", saved_ids, columns=TARGET_COLUMNS, language_code=language_code)
        return sorted(rows, key=lambda row: (row["created_at"], row["id"]), reverse=True)

    def rungs_for(self, user_id: UUID, concept_ids: list[UUID], *, language_code: str) -> list[dict]:
        return self._subset(user_id, "concept_id", concept_ids, columns="concept_id,rung", language_code=language_code)

    def _subset(self, user_id, field, values, *, columns, language_code=None, status=None) -> list[dict]:
        ids = list(dict.fromkeys(str(value) for value in values))
        rows = []
        for start in range(0, len(ids), IN_CHUNK):
            query = self.table().select(columns).eq("user_id", str(user_id))
            if language_code is not None:
                query = query.eq("language_code", language_code)
            if status is not None:
                query = query.eq("status", status)
            rows.extend(query.in_(field, ids[start:start + IN_CHUNK]).execute().data or [])
        return rows

    def count_for_language(self, user_id: UUID, language_code: str) -> int:
        response = (self.table().select("id", count="exact", head=True).eq("user_id", str(user_id))
                    .eq("language_code", language_code).execute())
        return int(response.count or 0)

    def matching_forms(self, user_id: UUID, language_code: str) -> Iterator[dict]:
        after = None
        while True:
            page = self.client.schema(self.schema).rpc("saved_word_matching_forms", {
                "p_user_id": str(user_id), "p_language_code": language_code, "p_after": after,
            }).execute().data
            if not page:
                return
            yield from page
            after = page[-1]["concept_id"]

    def save(self, user_id: UUID, *, concept_id: UUID, save_source: str,
             source_learning_object_id: UUID | None = None, language_code: str | None = None,
             level_label: str | None = None, priority: int = 100, explicit: bool = True) -> dict:
        """Save once. Repeated saves can only raise the priority or make the save intentional."""
        data = self.client.schema(self.schema).rpc("save_learner_concept", {
            "p_user_id": str(user_id),
            "p_concept_id": str(concept_id),
            "p_save_source": save_source,
            "p_source_learning_object_id": str(source_learning_object_id) if source_learning_object_id else None,
            "p_language_code": language_code,
            "p_level_label": level_label,
            "p_priority": priority,
            "p_explicit": explicit,
        }).execute().data
        if not isinstance(data, dict) or not data.get("id"):
            raise RuntimeError("Saved concept was not stored")
        return data

    def set_status(self, user_id: UUID, *, concept_id: UUID, status: str, now: datetime) -> dict | None:
        """Pause or resume an existing saved target."""
        changes: dict = {"status": status, "updated_at": now.isoformat()}
        if status == "active":
            changes["activated_at"] = now.isoformat()
        query = self.table().update(changes).eq("user_id", str(user_id)).eq("concept_id", str(concept_id))
        rows = query.execute().data or []
        return rows[0] if rows else None

    def set_rung(self, user_id: UUID, *, saved_id: UUID, rung: int, revision: int) -> bool:
        rows = (self.table().update({"rung": rung}).eq("user_id", str(user_id)).eq("id", str(saved_id))
                .eq("rung_revision", revision).execute().data)
        return bool(rows)

    def remove(self, user_id: UUID, *, concept_id: UUID) -> bool:
        result = self.table().delete().eq("user_id", str(user_id)).eq("concept_id", str(concept_id)).execute()
        return bool(result.data)

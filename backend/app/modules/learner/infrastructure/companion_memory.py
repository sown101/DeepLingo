"""Persistence for companion memory and consent (ADR-018). Service-role writes with explicit
learner filters on every query; RLS additionally limits direct reads to the owner."""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.modules.learner.domain.companion_memory import (
    MAX_NOTES_PER_LANGUAGE,
    RETENTION,
    CompanionMemoryNote,
    CompanionMemorySetting,
    MemoryKind,
)
from app.platform.persistence import V3Repository


def _now() -> datetime:
    return datetime.now(UTC)


class CompanionSettingsRepository(V3Repository):
    table_name = "learner_companion_settings"

    def get(self, user_id: UUID) -> CompanionMemorySetting | None:
        rows = self.table().select("*").eq("user_id", str(user_id)).limit(1).execute().data or []
        return CompanionMemorySetting(**rows[0]) if rows else None

    def set_enabled(self, user_id: UUID, enabled: bool) -> CompanionMemorySetting:
        now = _now().isoformat()
        result = self.table().upsert(
            {"user_id": str(user_id), "memory_enabled": enabled, "decided_at": now, "updated_at": now},
            on_conflict="user_id",
        ).execute()
        return CompanionMemorySetting(**result.data[0])


class CompanionMemoryRepository(V3Repository):
    table_name = "learner_companion_memory"

    def list_active(self, user_id: UUID, *, language_code: str, limit: int = 100) -> list[CompanionMemoryNote]:
        result = (
            self.table().select("*")
            .eq("user_id", str(user_id)).eq("language_code", language_code)
            .gt("expires_at", _now().isoformat())
            .order("updated_at", desc=True).limit(limit).execute()
        )
        return [CompanionMemoryNote(**row) for row in (result.data or [])]

    def list_all(self, user_id: UUID) -> list[CompanionMemoryNote]:
        result = (
            self.table().select("*").eq("user_id", str(user_id))
            .gt("expires_at", _now().isoformat())
            .order("updated_at", desc=True).limit(MAX_NOTES_PER_LANGUAGE * 4).execute()
        )
        return [CompanionMemoryNote(**row) for row in (result.data or [])]

    def add(self, notes: list[CompanionMemoryNote]) -> int:
        rows = []
        expires = (_now() + RETENTION).isoformat()
        for note in notes:
            if note.kind == MemoryKind.PRACTISED_ITEM:
                continue  # counted through record_practised_items
            rows.append({
                "user_id": str(note.user_id), "language_code": note.language_code, "kind": note.kind.value,
                "text": note.text, "example_quote": note.example_quote, "source_entry": note.source_entry,
                "model": note.model, "prompt_version": note.prompt_version, "expires_at": expires,
            })
        if rows:
            self.table().insert(rows).execute()
        return len(rows)

    def record_practised_items(self, user_id: UUID, *, language_code: str,
                               items: list[tuple[UUID, str]], source_entry: str | None) -> None:
        """Count items used in conversation; one row per learner, language and Concept."""
        if not items:
            return
        existing = {
            str(row["concept_id"]): row for row in (
                self.table().select("id,concept_id,usage_count")
                .eq("user_id", str(user_id)).eq("language_code", language_code)
                .eq("kind", MemoryKind.PRACTISED_ITEM.value)
                .in_("concept_id", [str(concept_id) for concept_id, _ in items]).execute().data or []
            )
        }
        now = _now()
        for concept_id, text in items:
            row = existing.get(str(concept_id))
            if row:
                self.table().update({
                    "usage_count": int(row["usage_count"]) + 1, "updated_at": now.isoformat(),
                    "expires_at": (now + RETENTION).isoformat(),
                }).eq("id", row["id"]).eq("user_id", str(user_id)).execute()
            else:
                self.table().insert({
                    "user_id": str(user_id), "language_code": language_code,
                    "kind": MemoryKind.PRACTISED_ITEM.value, "text": text[:300], "concept_id": str(concept_id),
                    "source_entry": source_entry, "expires_at": (now + RETENTION).isoformat(),
                }).execute()

    def prune(self, user_id: UUID, *, language_code: str) -> None:
        """Drop expired notes and keep the newest MAX_NOTES_PER_LANGUAGE (ADR-018 decision 11)."""
        self.table().delete().eq("user_id", str(user_id)).lte("expires_at", _now().isoformat()).execute()
        rows = (
            self.table().select("id").eq("user_id", str(user_id)).eq("language_code", language_code)
            .order("updated_at", desc=True).range(MAX_NOTES_PER_LANGUAGE, MAX_NOTES_PER_LANGUAGE + 500)
            .execute().data or []
        )
        if rows:
            self.table().delete().eq("user_id", str(user_id)).in_("id", [row["id"] for row in rows]).execute()

    def reinforce(self, user_id: UUID, note_ids: list[UUID]) -> None:
        """Count one more sighting of each of the learner's own notes and keep them longer."""
        if not note_ids:
            return
        rows = (
            self.table().select("id,usage_count").eq("user_id", str(user_id))
            .in_("id", [str(note_id) for note_id in note_ids]).execute().data or []
        )
        now = _now()
        for row in rows:
            self.table().update({
                "usage_count": int(row["usage_count"]) + 1, "updated_at": now.isoformat(),
                "expires_at": (now + RETENTION).isoformat(),
            }).eq("id", row["id"]).eq("user_id", str(user_id)).execute()

    def update_text(self, user_id: UUID, note_id: UUID, text: str) -> CompanionMemoryNote | None:
        result = (
            self.table().update({"text": text, "updated_at": _now().isoformat()})
            .eq("id", str(note_id)).eq("user_id", str(user_id)).execute()
        )
        rows = result.data or []
        return CompanionMemoryNote(**rows[0]) if rows else None

    def delete_one(self, user_id: UUID, note_id: UUID) -> bool:
        result = self.table().delete().eq("user_id", str(user_id)).eq("id", str(note_id)).execute()
        return bool(result.data)

    def delete_all(self, user_id: UUID) -> None:
        self.table().delete().eq("user_id", str(user_id)).execute()

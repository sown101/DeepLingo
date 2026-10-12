"""Learner-owned companion memory and consent (ADR-018 phase 2).

Writes happen only for a learner who allowed memory; turning memory off deletes every
note. Nothing here is read by grading, mastery, review or progression.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.learner.domain.companion_memory import (
    CompanionMemoryNote,
    MemoryKind,
    memory_status,
)


class CompanionMemoryNoteView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    language_code: str
    kind: MemoryKind
    text: str
    example_quote: str | None
    usage_count: int
    updated_at: str | None


class CompanionMemoryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str  # "ask" | "on" | "off"
    notes: list[CompanionMemoryNoteView]


class CompanionMemoryService:
    def __init__(self, *, settings, notes):
        self.settings = settings
        self.notes = notes

    def status(self, user_id: UUID) -> str:
        return memory_status(self.settings.get(user_id))

    def set_enabled(self, user_id: UUID, enabled: bool) -> CompanionMemoryView:
        self.settings.set_enabled(user_id, enabled)
        if not enabled:
            self.notes.delete_all(user_id)
        return self.view(user_id)

    def view(self, user_id: UUID) -> CompanionMemoryView:
        status = self.status(user_id)
        notes = self.notes.list_all(user_id) if status == "on" else []
        return CompanionMemoryView(status=status, notes=[
            CompanionMemoryNoteView(
                id=note.id, language_code=note.language_code, kind=note.kind, text=note.text,
                example_quote=note.example_quote, usage_count=note.usage_count,
                updated_at=note.updated_at.isoformat() if note.updated_at else None,
            ) for note in notes if note.id is not None
        ])

    def delete_one(self, user_id: UUID, note_id: UUID) -> bool:
        return self.notes.delete_one(user_id, note_id)

    def delete_all(self, user_id: UUID) -> None:
        self.notes.delete_all(user_id)

    # --- Used by the companion through the learning module's port -------------------

    def notes_for_session(self, user_id: UUID, *, language_code: str, limit: int = 8) -> list[CompanionMemoryNote]:
        """A few relevant notes for the next conversation, or none without consent."""
        if self.status(user_id) != "on":
            return []
        notes = self.notes.list_active(user_id, language_code=language_code)
        by_kind: dict[MemoryKind, list[CompanionMemoryNote]] = {}
        for note in notes:
            by_kind.setdefault(note.kind, []).append(note)
        practised = sorted(by_kind.get(MemoryKind.PRACTISED_ITEM, []), key=lambda note: -note.usage_count)
        chosen = [
            *by_kind.get(MemoryKind.PREFERENCE, [])[:2],
            *by_kind.get(MemoryKind.RECURRING_ERROR, [])[:2],
            *by_kind.get(MemoryKind.INTEREST, [])[:2],
            *by_kind.get(MemoryKind.SESSION_SUMMARY, [])[:1],
            *practised[:3],
        ]
        return chosen[:limit]

    def remember(self, user_id: UUID, *, language_code: str, notes: list[CompanionMemoryNote],
                 practised_items: list[tuple[UUID, str]], source_entry: str | None) -> bool:
        """Store validated notes; returns False (and stores nothing) without consent."""
        if self.status(user_id) != "on":
            return False
        self.notes.add([note for note in notes if note.user_id == user_id and note.language_code == language_code])
        self.notes.record_practised_items(user_id, language_code=language_code, items=practised_items,
                                          source_entry=source_entry)
        self.notes.prune(user_id, language_code=language_code)
        return True

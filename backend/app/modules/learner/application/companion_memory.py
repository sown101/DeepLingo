"""Learner-owned companion memory and consent (ADR-018 phase 2).

Writes happen only for a learner who allowed memory; turning memory off deletes every
note. Nothing here is read by grading, mastery, review or progression.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.learner.domain.companion_memory import (
    EDITABLE_KINDS,
    CompanionMemoryNote,
    MemoryKind,
    clean_learner_note,
    memory_status,
    note_key,
)


class MemoryEditError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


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


def _note_view(note: CompanionMemoryNote) -> CompanionMemoryNoteView:
    return CompanionMemoryNoteView(
        id=note.id, language_code=note.language_code, kind=note.kind, text=note.text,
        example_quote=note.example_quote, usage_count=note.usage_count,
        updated_at=note.updated_at.isoformat() if note.updated_at else None,
    )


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
        return CompanionMemoryView(status=status, notes=[_note_view(note) for note in notes if note.id is not None])

    def edit(self, user_id: UUID, note_id: UUID, text: str) -> CompanionMemoryNoteView:
        """The learner corrects what the companion remembered (ADR-021 G3)."""
        if self.status(user_id) != "on":
            raise MemoryEditError("Memory is off.", status_code=409, code="memory_off")
        cleaned = clean_learner_note(text)
        if cleaned is None:
            raise MemoryEditError("Write a short note (up to 200 characters).", status_code=422,
                                  code="memory_note_invalid")
        note = next((item for item in self.notes.list_all(user_id) if item.id == note_id), None)
        if note is None:
            raise MemoryEditError("Note not found.", status_code=404, code="memory_note_not_found")
        if note.kind not in EDITABLE_KINDS:
            raise MemoryEditError("Practised words are counted by the app and cannot be edited.",
                                  status_code=422, code="memory_note_not_editable")
        updated = self.notes.update_text(user_id, note_id, cleaned)
        if updated is None:
            raise MemoryEditError("Note not found.", status_code=404, code="memory_note_not_found")
        return _note_view(updated)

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
        # ADR-021 G3: within a kind, what the companion noticed most often first, then the newest.
        # Notes come newest first and the sort is stable, so equal counts keep that order.
        for kind in (MemoryKind.PREFERENCE, MemoryKind.RECURRING_ERROR, MemoryKind.INTEREST,
                     MemoryKind.PRACTISED_ITEM):
            by_kind[kind] = sorted(by_kind.get(kind, []), key=lambda note: -note.usage_count)
        chosen = [
            *by_kind[MemoryKind.PREFERENCE][:2],
            *by_kind[MemoryKind.RECURRING_ERROR][:2],
            *by_kind[MemoryKind.INTEREST][:2],
            *by_kind.get(MemoryKind.SESSION_SUMMARY, [])[:1],
            *by_kind[MemoryKind.PRACTISED_ITEM][:3],
        ]
        return chosen[:limit]

    def remember(self, user_id: UUID, *, language_code: str, notes: list[CompanionMemoryNote],
                 practised_items: list[tuple[UUID, str]], source_entry: str | None,
                 reinforced: list[UUID] | tuple[UUID, ...] = ()) -> bool:
        """Store validated notes; returns False (and stores nothing) without consent.

        ADR-021 G3: a note the companion saw again (``reinforced``, or a new note with the same kind and
        text as a stored one) raises that note's count instead of adding a copy.
        """
        if self.status(user_id) != "on":
            return False
        stored = {(note.kind, note_key(note.text)): note.id
                  for note in self.notes.list_active(user_id, language_code=language_code)
                  if note.kind != MemoryKind.PRACTISED_ITEM and note.id is not None}
        allowed = set(stored.values())
        again = [note_id for note_id in dict.fromkeys(reinforced) if note_id in allowed]
        new = []
        for note in notes:
            if note.user_id != user_id or note.language_code != language_code:
                continue
            existing = stored.get((note.kind, note_key(note.text)))
            if existing is None:
                new.append(note)
            elif existing not in again:
                again.append(existing)
        self.notes.add(new)
        self.notes.reinforce(user_id, again)
        self.notes.record_practised_items(user_id, language_code=language_code, items=practised_items,
                                          source_entry=source_entry)
        self.notes.prune(user_id, language_code=language_code)
        return True

"""Ports for the voice companion (ADR-018). Implementations are chosen in bootstrap."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.modules.learner.contracts import CompanionMemoryNote
from app.modules.learning.domain.companion import (
    CompanionEntry,
    CompanionItem,
    CompanionMessage,
    RegionLine,
    StudyRegionContext,
)


@dataclass(frozen=True)
class SynthesizedSpeech:
    audio: bytes
    mime_type: str
    characters: int


class SpeechSynthesisUnavailable(Exception):
    """Synthesis failed; the turn is still shown as text."""


class SpeechSynthesizer(Protocol):
    provider_name: str

    def supports(self, language_code: str) -> bool: ...

    def synthesize(self, text: str, *, language_code: str) -> SynthesizedSpeech: ...


@dataclass(frozen=True)
class DictionarySense:
    text: str
    part_of_speech: str | None = None
    sense_id: str | None = None  # M1 S7d: identifies the sense when the word is recorded


@dataclass(frozen=True)
class DictionaryWord:
    """A dictionary entry (ADR-017 source of truth) with its attribution."""

    headword: str
    senses: tuple[DictionarySense, ...]
    source_name: str | None = None
    source_license: str | None = None
    source_url: str | None = None
    entry_id: UUID | None = None


class LookupRecorder(Protocol):
    """M1 S7d: a word the companion looked up for the learner becomes a Quick review candidate when
    it has exactly one dictionary sense. Best effort."""

    def record(self, user_id: UUID, *, language_code: str, entry_id: UUID, sense_id: str) -> None: ...


class WordLookup(Protocol):
    """ADR-021 G2: read-only dictionary search for one word (content module data)."""

    def lookup(self, word: str, *, language_code: str) -> list[DictionaryWord]: ...


class ConversationFollowUps(Protocol):
    """ADR-021 G4: next steps added to the learner's plan for ``day`` when a conversation ends."""

    def after_conversation(self, user, day, *, library_item_id: UUID | None) -> list: ...


class CompanionMemory(Protocol):
    """Learner-owned memory (learner module), read and written only with consent."""

    def status(self, user_id: UUID) -> str: ...

    def notes_for_session(self, user_id: UUID, *, language_code: str) -> list[CompanionMemoryNote]: ...

    def remember(self, user_id: UUID, *, language_code: str, notes: list[CompanionMemoryNote],
                 practised_items: list[tuple[UUID, str]], source_entry: str | None,
                 reinforced: list[UUID] | tuple[UUID, ...] = ()) -> bool: ...


class StudyRegionReader(Protocol):
    """M1 S3: the learner's saved study region of an owned Library video (content module data).

    Returns None when there is no region or it no longer matches the current transcript.
    Each line carries its segment ID, used to offer the items that occur in the region.
    """

    def for_learner(self, user_id: UUID, library_item_id: UUID) -> StudyRegionContext | None: ...


class DueConceptReader(Protocol):
    """Read-only: Concept IDs currently due for review for this learner (review module data)."""

    def due_concept_ids(self, user_id: UUID, *, limit: int) -> list[str]: ...


@dataclass(frozen=True)
class CompanionTicket:
    """Signed session context round-tripped through the client instead of storage."""

    user_id: UUID
    language_code: str
    support_language_code: str
    entry: CompanionEntry
    library_item_id: UUID | None
    topic: str
    items: tuple[CompanionItem, ...]
    history: tuple[CompanionMessage, ...]
    turn: int
    ticket_id: str = ""
    memory_on: bool = False
    memory_notes: tuple[str, ...] = ()
    used_item_ids: tuple[str, ...] = ()
    # Server-built excerpt of the learner's own video, signed with the rest so a turn does
    # not re-read the transcript; ownership of the video is still rechecked every turn.
    excerpt: str | None = None
    # M1 S3: the study-region lines the excerpt shows, so a practice suggestion can be checked
    # against them (by ref) without re-reading the transcript.
    region_lines: tuple[RegionLine, ...] = ()


class InvalidCompanionTicket(Exception):
    pass


class CompanionTicketCodec(Protocol):
    def issue(self, ticket: CompanionTicket) -> tuple[str, datetime]: ...

    def read(self, token: str) -> CompanionTicket: ...

    def consume(self, ticket: CompanionTicket) -> bool:
        """Mark a ticket used; False when it was already used (replayed turn)."""
        ...

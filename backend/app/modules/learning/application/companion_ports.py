"""Ports for the voice companion (ADR-018). Implementations are chosen in bootstrap."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.modules.learning.domain.companion import CompanionEntry, CompanionItem, CompanionMessage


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


class InvalidCompanionTicket(Exception):
    pass


class CompanionTicketCodec(Protocol):
    def issue(self, ticket: CompanionTicket) -> tuple[str, datetime]: ...

    def read(self, token: str) -> CompanionTicket: ...

    def consume(self, ticket: CompanionTicket) -> bool:
        """Mark a ticket used; False when it was already used (replayed turn)."""
        ...

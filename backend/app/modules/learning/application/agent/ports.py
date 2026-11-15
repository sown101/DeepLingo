"""Ports of the agent: the outside world it reads and speaks through. Implementations are chosen in bootstrap."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from app.modules.learning.application.session_events import LearnerTurn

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
    """A dictionary entry (source of truth) with its attribution."""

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
    """Read-only dictionary search for one word (content module data)."""

    def lookup(self, word: str, *, language_code: str) -> list[DictionaryWord]: ...


class ConversationFollowUps(Protocol):
    """Next steps added to the learner's plan for ``day`` when a conversation ends."""

    def after_conversation(self, user, day, *, library_item_id: UUID | None) -> list: ...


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
    used_item_ids: tuple[str, ...] = ()
    # Server-built excerpt of the learner's own video, signed with the rest so a turn does
    # not re-read the transcript; ownership of the video is still rechecked every turn.
    excerpt: str | None = None
    # M1 S3: the study-region lines the excerpt shows, so a practice suggestion can be checked
    # against them (by ref) without re-reading the transcript.
    region_lines: tuple[RegionLine, ...] = ()
    session_id: UUID = field(default_factory=uuid4)
    observations: tuple[LearnerTurn, ...] = ()
    examples: tuple[str, ...] = ()
    weak_words: tuple[str, ...] = ()
    analysis_incomplete: bool = False
    speech_ms: int = 0
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    scenario_id: str | None = None
    swap_roles: bool = False
    # The study region in use (`<first segment>_<last segment>`), so the agent can read the learner's results in it.
    region_id: str | None = None
    # Proactive scaffolding on the text channel: the hint step reached for the current question (0-3).
    hesitation: int = 0
    # Grammar points already turned into study requests in this conversation (at most three).
    redo_points: tuple[str, ...] = ()


class InvalidCompanionTicket(Exception):
    pass


class CompanionTicketCodec(Protocol):
    def issue(self, ticket: CompanionTicket) -> tuple[str, datetime]: ...

    def read(self, token: str) -> CompanionTicket: ...

    def consume(self, ticket: CompanionTicket) -> bool:
        """Mark a ticket used; False when it was already used (replayed turn)."""
        ...


class AgentFacts(Protocol):
    """Everything the agent may read about the learner who is talking, and the study requests it may create.

    Every call names that learner and one language; every list is capped by the caller. Any failure is
    the app's, never the learner's: the core treats it as "nothing found".
    """

    def profile_brief(self, user_id: UUID, language_code: str) -> str:
        """Counts and closed codes only (declared level, words by usage rung, signals); empty when unknown."""
        ...

    def declared_level(self, user_id: UUID, language_code: str) -> str | None:
        """The level the learner declared for this language (CEFR or HSK label), or None."""
        ...

    def recent_activity(self, user_id: UUID, language_code: str, *, kind: str | None, since: datetime | None,
                        limit: int) -> list[dict]:
        """Newest first: {kind, outcome, score, item, when, source}; `item` names a word or grammar point."""
        ...

    def region_activity(self, user_id: UUID, region_id: str, *, limit: int) -> list[dict]:
        """The learner's own rows of one study region, newest first, in the same short form."""
        ...

    def due_counts(self, user_id: UUID) -> dict[str, int]:
        """Words due for review now, per language the learner studies."""
        ...

    def due_cards(self, user_id: UUID, language_code: str, *, limit: int) -> list[dict]:
        """A few due words of one language: {text, meaning}."""
        ...

    def study_requests(self, user_id: UUID, language_code: str, *, limit: int) -> list[dict]:
        """Open study requests: {kind, item, reason, created}."""
        ...

    def create_request(self, user_id: UUID, language_code: str, support_language_code: str | None, *, kind: str,
                       item_id: str, reason: str | None) -> Literal["created", "exists", "invalid"]:
        """Validates that the grammar point or word exists for this language before storing anything; the same open
        request from the last seven days is not created twice."""
        ...

    def grammar_menu(self, user_id: UUID, language_code: str, support_language_code: str):
        """The approved grammar lessons up to the learner's declared level (a LessonMenu), or None."""
        ...

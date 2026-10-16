"""Voice companion rules (ADR-018): level policy, offered items and output checks.

The companion is non-evidential practice. These rules only decide whether a model
turn may be shown to the learner; they never touch learner state.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.modules.learning.domain.speaking import primary_language, spoken_unit_count


class CompanionEntry(str, Enum):
    VIDEO = "video"
    REVIEW = "review"
    HOME = "home"


class CompanionNext(str, Enum):
    CONTINUE = "continue"
    RETRY = "retry"
    CLOSE = "close"


@dataclass(frozen=True)
class LevelPolicy:
    band: str
    # Guidance given to the model, and the hard bound a reply may not exceed. The hard
    # bound leaves a margin so a slightly long but correct reply is not discarded.
    reply_units_guidance: int
    reply_units_max: int
    max_corrections: int = 1


# ADR-018: first target learners are absolute beginners (A1 / HSK1).
BEGINNER = LevelPolicy(band="A1", reply_units_guidance=12, reply_units_max=18)
BEGINNER_ZH = LevelPolicy(band="HSK1", reply_units_guidance=20, reply_units_max=30)


def level_policy(language_code: str) -> LevelPolicy:
    return BEGINNER_ZH if primary_language(language_code) == "zh" else BEGINNER


@dataclass(frozen=True)
class CompanionItem:
    """A learning item the server offers to the companion for one session."""

    item_id: str
    text: str
    meaning: str | None
    forms: tuple[str, ...]
    practiced: bool


@dataclass(frozen=True)
class CompanionMessage:
    role: str  # "companion" | "learner"
    text: str


MAX_ITEMS = 12
MAX_TURNS = 30
# The whole session (opening + learner/companion pair per turn) so the companion never
# forgets what the learner already said; the ticket codec trims oldest-first only if too large.
MAX_HISTORY_MESSAGES = 2 * MAX_TURNS + 1
MAX_MESSAGE_CHARS = 300
MAX_EXCERPT_CHARS = 600
MAX_COMPANION_TICKET_CHARS = 32768


def reply_within_policy(reply: str, language_code: str) -> bool:
    text = " ".join(reply.split())
    return bool(text) and spoken_unit_count(text, language_code) <= level_policy(language_code).reply_units_max


def clip_message(text: str) -> str:
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= MAX_MESSAGE_CHARS else collapsed[: MAX_MESSAGE_CHARS - 1] + "…"

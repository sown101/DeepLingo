"""Learner targets: statuses, priorities and the daily gate that decides what is learned today.

A target is a Concept the learner means to learn. New targets wait in the backlog; the gate moves at
most the learner's daily limit of them to `active` per local day, highest priority first. Only active
targets get review cards. `known` is not a status here: it lives in `learner_known_concepts`, written
only by the server's known check.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_DAILY_NEW_LIMIT = 10
MIN_DAILY_NEW_LIMIT = 1
MAX_DAILY_NEW_LIMIT = 50

PRIORITY_EXPLICIT = 100  # the learner saved it
PRIORITY_LOOKUP = 50  # looked up, queued by the system
PRIORITY_IMPORT = 40  # imported in a list
PRIORITY_CONTENT = 10  # offered from a video
MAX_PRIORITY = 1000


class TargetStatus(str, Enum):
    BACKLOG = "backlog"
    ACTIVE = "active"
    SUSPENDED = "suspended"


@dataclass(frozen=True)
class BacklogCandidate:
    concept_id: UUID
    priority: int
    created_at: datetime | None = None


def validate_daily_new_limit(value: int) -> int:
    if not MIN_DAILY_NEW_LIMIT <= value <= MAX_DAILY_NEW_LIMIT:
        raise ValueError(f"daily_new_limit must be between {MIN_DAILY_NEW_LIMIT} and {MAX_DAILY_NEW_LIMIT}")
    return value


def resolve_timezone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_day_start(now: datetime, timezone_name: str | None) -> datetime:
    """Midnight of the learner's current local day, as an aware UTC instant."""
    tz = resolve_timezone(timezone_name)
    local = now.astimezone(tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def plan_activation(backlog: list[BacklogCandidate], *, activated_today: int, daily_limit: int) -> list[BacklogCandidate]:
    """The backlog targets to activate now: highest priority, then oldest, then a stable tie-break."""
    room = max(0, daily_limit - activated_today)
    if room == 0:
        return []
    farthest = datetime.max.replace(tzinfo=UTC)
    ordered = sorted(backlog, key=lambda item: (-item.priority, item.created_at or farthest, str(item.concept_id)))
    return ordered[:room]

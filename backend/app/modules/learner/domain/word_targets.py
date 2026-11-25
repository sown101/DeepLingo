"""Word target statuses, priority and timezone for the usage ladder."""
from __future__ import annotations

from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


PRIORITY_EXPLICIT = 100  # the learner saved it
PRIORITY_IMPORT = 40  # imported in a list


class TargetStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"



def resolve_timezone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")

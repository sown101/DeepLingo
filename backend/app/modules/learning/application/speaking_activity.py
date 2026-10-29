"""Recording that a speaking session happened (PRD FR-4.2): best effort, never breaks the practice."""
from __future__ import annotations

import logging
from uuid import UUID

logger = logging.getLogger(__name__)


def record_activity(activity, user_id: UUID, *, language_code: str, source: str, seconds: int) -> None:
    if activity is None:
        return
    try:
        activity.record(user_id, language_code=language_code, source=source, seconds=seconds)
    except Exception as exc:
        logger.warning("speaking activity not recorded error=%s", type(exc).__name__)

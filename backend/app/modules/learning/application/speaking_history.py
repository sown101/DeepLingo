"""Read-only, learner-owned speaking history. No raw text, model calls or projection writes."""
import base64
import json
import re
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field


class InvalidHistoryCursor(ValueError):
    pass


class HistoryVideoNotFound(ValueError):
    pass


class SpeakingHistoryReader(Protocol):
    def owns_video(self, user_id: UUID, library_item_id: UUID) -> bool: ...
    def history(self, user_id: UUID, *, language_code: str | None, library_item_id: UUID | None,
                before: tuple[datetime, UUID] | None, limit: int) -> list[dict]: ...


class HistoryWord(BaseModel):
    concept_id: UUID
    text: str = Field(min_length=1, max_length=120)


class HistoryUse(HistoryWord):
    kind: Literal["framed_use", "spontaneous_use"]


class SpeakingHistoryItem(BaseModel):
    session_id: UUID
    language_code: Literal["en", "zh"]
    library_item_id: UUID | None
    occurred_at: AwareDatetime
    status: Literal["queued", "processing", "projecting", "completed", "failed", "expired"]
    targets: list[HistoryWord] = Field(max_length=12)
    events: list[HistoryUse] = Field(max_length=12)


class SpeakingHistoryPage(BaseModel):
    sessions: list[SpeakingHistoryItem]
    next_cursor: str | None = None


def decode_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    if cursor is None:
        return None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,512}", cursor):
            raise ValueError()
        value = json.loads(base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True))
        if not isinstance(value, list) or len(value) != 2 or not all(isinstance(x, str) for x in value):
            raise ValueError()
        when = datetime.fromisoformat(value[0].replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError()
        return when.astimezone(UTC), UUID(value[1])
    except (ValueError, TypeError, UnicodeError) as exc:
        raise InvalidHistoryCursor("Invalid speaking history cursor") from exc


def encode_cursor(item: SpeakingHistoryItem) -> str:
    value = [item.occurred_at.astimezone(UTC).isoformat(), str(item.session_id)]
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


class SpeakingHistoryService:
    def __init__(self, reader: SpeakingHistoryReader, *, clock=lambda: datetime.now(UTC)):
        self.reader, self.clock = reader, clock

    def list(self, user_id: UUID, *, language_code: str | None = None, library_item_id: UUID | None = None,
             cursor: str | None = None, limit: int = 20) -> SpeakingHistoryPage:
        if not 1 <= limit <= 50:
            raise ValueError("Invalid speaking history limit")
        before = decode_cursor(cursor)
        if library_item_id is not None and not self.reader.owns_video(user_id, library_item_id):
            raise HistoryVideoNotFound()
        rows = self.reader.history(user_id, language_code=language_code, library_item_id=library_item_id,
                                   before=before, limit=limit + 1)
        sessions = []
        now = self.clock()
        for row in rows[:limit]:
            status = row["status"]
            if status in {"queued", "processing", "projecting"} and now >= datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")):
                status = "expired"
            sessions.append(SpeakingHistoryItem(
                session_id=row["id"], language_code=row["language_code"], library_item_id=row.get("library_item_id"),
                occurred_at=row["occurred_at"], status=status, targets=row["targets"],
                events=row.get("events", []) if status == "completed" else [],
            ))
        return SpeakingHistoryPage(sessions=sessions,
                                   next_cursor=encode_cursor(sessions[-1]) if len(rows) > limit else None)

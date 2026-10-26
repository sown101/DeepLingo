"""M1 S4 practice-log persistence. Service-role writes with explicit learner filters on every query;
RLS additionally limits direct reads to the owner. Expired rows are never read and are removed for the
learner on the next write (the same lazy purge as companion memory)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.modules.learning.application.practice_log import PracticeEventConflict
from app.modules.learning.domain.practice_log import (
    COMPANION_VISIBLE_KINDS,
    PracticeEvent,
    PracticeKind,
    PracticeOrigin,
)
from app.platform.persistence import V3Repository


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _uuid(value: Any) -> UUID | None:
    return UUID(str(value)) if value else None


def _event(row: dict[str, Any]) -> PracticeEvent:
    created = row.get("created_at")
    return PracticeEvent(
        id=UUID(str(row["id"])), user_id=UUID(str(row["user_id"])), library_item_id=UUID(str(row["library_item_id"])),
        kind=PracticeKind(row["kind"]), origin=PracticeOrigin(row["origin"]),
        transcript_id=_uuid(row.get("transcript_id")), segment_id=_uuid(row.get("segment_id")),
        payload=dict(row.get("payload") or {}),
        created_at=datetime.fromisoformat(str(created).replace("Z", "+00:00")) if created else None,
    )


def _duplicate(exc: Exception) -> bool:
    return str(getattr(exc, "code", "")) == "23505" or "duplicate key" in str(exc)


class PracticeEventRepository(V3Repository):
    table_name = "learner_practice_events"

    def record(self, event: PracticeEvent) -> tuple[PracticeEvent, bool]:
        self.table().delete().eq("user_id", str(event.user_id)).lte("expires_at", _now()).execute()
        try:
            result = self.table().insert({
                "id": str(event.id), "user_id": str(event.user_id), "library_item_id": str(event.library_item_id),
                "kind": event.kind.value, "origin": event.origin.value,
                "transcript_id": str(event.transcript_id) if event.transcript_id else None,
                "segment_id": str(event.segment_id) if event.segment_id else None, "payload": event.payload,
            }).execute()
        except Exception as exc:
            if not _duplicate(exc):
                raise
            existing = self._by_id(event.id)
            if (existing is None or existing.user_id != event.user_id or existing.kind != event.kind
                    or existing.library_item_id != event.library_item_id or existing.segment_id != event.segment_id):
                raise PracticeEventConflict("Practice event ID reused") from exc
            return existing, False
        return _event(result.data[0]), True

    def recent(self, *, user_id: UUID, library_item_id: UUID, limit: int) -> list[PracticeEvent]:
        """Recent practice for the companion: session boundaries and companion turns are left out."""
        rows = (
            self.table().select("*")
            .eq("user_id", str(user_id)).eq("library_item_id", str(library_item_id))
            .in_("kind", [kind.value for kind in COMPANION_VISIBLE_KINDS])
            .gt("expires_at", _now())
            .order("created_at", desc=True).limit(limit).execute().data or []
        )
        return [_event(row) for row in rows]

    def since(self, *, user_id: UUID, library_item_id: UUID, after: datetime, limit: int) -> list[PracticeEvent]:
        """M1 S7: the learner's events in this video after `after`, newest first (bounded)."""
        rows = (
            self.table().select("*")
            .eq("user_id", str(user_id)).eq("library_item_id", str(library_item_id))
            .gt("created_at", after.isoformat()).gt("expires_at", _now())
            .order("created_at", desc=True).limit(limit).execute().data or []
        )
        return [_event(row) for row in rows]

    def _by_id(self, event_id: UUID) -> PracticeEvent | None:
        rows = self.table().select("*").eq("id", str(event_id)).limit(1).execute().data or []
        return _event(rows[0]) if rows else None

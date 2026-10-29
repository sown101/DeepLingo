"""The fact that a speaking session happened (PRD FR-4.2): when, in which language, what kind and for how
many seconds. Never audio, text, scores or anything the learner said. Service-role writes with the learner
named on every query; RLS limits direct reads to the owner."""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.platform.persistence import V3Repository


class SpeakingActivityRepository(V3Repository):
    table_name = "learner_speaking_activity"

    def record(self, user_id: UUID, *, language_code: str, source: str, seconds: int,
               occurred_at: datetime | None = None) -> None:
        when = occurred_at or datetime.now(UTC)
        self.table().insert({
            "user_id": str(user_id), "language_code": language_code, "source": source,
            "seconds": max(0, int(seconds)), "occurred_at": when.isoformat(),
        }).execute()

    def list_submitted_at_since(self, *, user_id: UUID, since: datetime) -> list[datetime]:
        """When the learner's speaking sessions happened (the practice calendar counts them as practice days)."""
        rows = (self.table().select("occurred_at").eq("user_id", str(user_id))
                .gte("occurred_at", since.isoformat()).limit(2000).execute().data or [])
        return [datetime.fromisoformat(str(row["occurred_at"]).replace("Z", "+00:00")) for row in rows]

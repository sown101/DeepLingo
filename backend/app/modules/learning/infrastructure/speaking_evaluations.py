"""Stored evaluations of speaking sessions: scores and comments, never what the learner said. Backend-only table."""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.platform.persistence import V3Repository


class SpeakingEvaluationRepository(V3Repository):
    table_name = "speaking_evaluations"

    def create(self, session_id: UUID, user_id: UUID, *, language_code: str, channel: str) -> None:
        self.table().upsert({"session_id": str(session_id), "user_id": str(user_id), "language_code": language_code,
                             "channel": channel}, on_conflict="session_id", ignore_duplicates=True).execute()

    def complete(self, session_id: UUID, *, criteria: dict, summary: str, next_step: str, model: str) -> None:
        self.table().update({"status": "completed", "criteria": criteria, "summary": summary,
                             "next_step": next_step, "model": model,
                             "completed_at": datetime.now(UTC).isoformat()}) \
            .eq("session_id", str(session_id)).eq("status", "pending").execute()

    def fail(self, session_id: UUID, code: str) -> None:
        self.table().update({"status": "failed", "error_code": code}) \
            .eq("session_id", str(session_id)).eq("status", "pending").execute()

    def get(self, session_id: UUID, user_id: UUID) -> dict | None:
        rows = self.table().select("status,criteria,summary,next_step,occurred_at") \
            .eq("session_id", str(session_id)).eq("user_id", str(user_id)).limit(1).execute().data or []
        return rows[0] if rows else None

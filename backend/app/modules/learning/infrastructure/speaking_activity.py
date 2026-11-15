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
               occurred_at: datetime | None = None, turns: int = 0, reuse_words=()) -> None:
        when = occurred_at or datetime.now(UTC)
        row = {
            "user_id": str(user_id), "language_code": language_code, "source": source,
            "seconds": max(0, int(seconds)), "occurred_at": when.isoformat(),
        }
        if turns or reuse_words:
            row.update(turns=max(0, int(turns)), reuse_words=[str(word)[:60] for word in list(reuse_words)[:6]])
        self.table().insert(row).execute()

    def rows_between(self, user_id: UUID, start: datetime, end: datetime) -> list[dict]:
        """The learner's own sessions in a window, for the "yesterday" line (counts and word names only)."""
        return list(self.table().select("occurred_at,seconds,turns,reuse_words").eq("user_id", str(user_id))
                    .gte("occurred_at", start.isoformat()).lt("occurred_at", end.isoformat())
                    .limit(200).execute().data or [])


class PronunciationScoreRepository(V3Repository):
    """Average Azure scores and weak words per practice. Never audio or what was said; backend-only table."""
    table_name = "learner_pronunciation_scores"

    def record(self, user_id: UUID, *, language_code: str, source: str, pronunciation: float, accuracy: float,
               fluency: float, weak_words: list[str], completeness: float | None = None, prosody: float | None = None) -> None:
        self.table().insert({"user_id": str(user_id), "language_code": language_code, "source": source,
                             "pronunciation": pronunciation, "accuracy": accuracy, "fluency": fluency,
                             "completeness": completeness, "prosody": prosody,
                             "weak_words": [str(word)[:80] for word in weak_words[:10]]}).execute()

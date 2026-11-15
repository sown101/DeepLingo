"""Progress reads. Service-role access with the learner named on every query; bounded by a window and a row cap."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.modules.progress.domain.models import CardRow, LogRow, PronunciationRow
from app.platform.persistence import V3Repository

PAGE = 1000  # the most rows one request returns
MAX_LOG_ROWS = 20000
MAX_CARD_ROWS = 20000
_COLUMNS = ("language_code,kind,outcome,occurred_at,item_type,item_id,source_type,source_id,"
            "seconds:detail->>seconds")


def _time(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _seconds(value) -> int | None:
    try:
        return max(0, int(float(value))) if value is not None else None
    except (TypeError, ValueError):
        return None


def _score(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class ProgressRepository(V3Repository):
    table_name = "learner_activity_log"

    def _pages(self, build, limit: int) -> list[dict]:
        rows: list[dict] = []
        while len(rows) < limit:
            page = build().range(len(rows), len(rows) + PAGE - 1).execute().data or []
            rows += page
            if len(page) < PAGE:
                break
        return rows[:limit]

    def log_rows(self, *, user_id: UUID, language_code: str | None, since: datetime) -> list[LogRow]:
        def build():
            query = self.table().select(_COLUMNS).eq("user_id", str(user_id)).gte("occurred_at", since.isoformat())
            if language_code is not None:
                query = query.eq("language_code", language_code)
            return query.order("occurred_at", desc=True).order("id")
        return [LogRow(language_code=row["language_code"], kind=row["kind"], outcome=row["outcome"],
                       occurred_at=_time(row["occurred_at"]), item_type=row.get("item_type"),
                       item_id=row.get("item_id"), source_type=row.get("source_type"),
                       source_id=row.get("source_id"), seconds=_seconds(row.get("seconds")))
                for row in self._pages(build, MAX_LOG_ROWS)]

    def list_submitted_at_since(self, *, user_id: UUID, since: datetime) -> list[datetime]:
        """The moments the learner did anything, for the Flutter activity calendar."""
        def build():
            return (self.table().select("occurred_at").eq("user_id", str(user_id))
                    .gte("occurred_at", since.isoformat()).order("occurred_at", desc=True).order("id"))
        return [_time(row["occurred_at"]) for row in self._pages(build, MAX_LOG_ROWS)]

    def card_rows(self, *, user_id: UUID, language_code: str | None) -> list[CardRow]:
        def build():
            query = (self.client.schema(self.schema).table("review_states").select("language_code,fsrs_state,due_at")
                     .eq("user_id", str(user_id)).eq("review_mode", "concept_to_meaning"))
            if language_code is not None:
                query = query.eq("language_code", language_code)
            return query.order("id")
        return [CardRow(language_code=row["language_code"], state=row["fsrs_state"],
                        due_at=_time(row["due_at"]) if row.get("due_at") else None)
                for row in self._pages(build, MAX_CARD_ROWS)]

    def pronunciation_rows(self, *, user_id: UUID, language_code: str | None, since: datetime) -> list[PronunciationRow]:
        """Average scores and weak words per practice; never audio or what was said."""
        def build():
            query = (self.client.schema(self.schema).table("learner_pronunciation_scores")
                     .select("occurred_at,pronunciation,accuracy,fluency,completeness,prosody,weak_words")
                     .eq("user_id", str(user_id)).gte("occurred_at", since.isoformat()))
            if language_code is not None:
                query = query.eq("language_code", language_code)
            return query.order("occurred_at").order("id")
        return [PronunciationRow(occurred_at=_time(row["occurred_at"]), pronunciation=_score(row.get("pronunciation")),
                                 accuracy=_score(row.get("accuracy")), fluency=_score(row.get("fluency")),
                                 completeness=_score(row.get("completeness")), prosody=_score(row.get("prosody")),
                                 weak_words=tuple(str(word) for word in row.get("weak_words") or ()))
                for row in self._pages(build, MAX_LOG_ROWS)]

    def languages(self, *, user_id: UUID) -> list[str]:
        rows = (self.client.schema(self.schema).table("user_language_preferences").select("language_code")
                .eq("user_id", str(user_id)).order("is_primary", desc=True).limit(50).execute().data or [])
        return list(dict.fromkeys(row["language_code"] for row in rows))

"""What the agent remembers about a learner across conversations (PRD 8.12 point 3): short free-text rows.
Service-role only, with the learner named on every query; the table has no grant for anon or authenticated. Rows
are never logged. Where the table is not applied yet, reads give nothing and writes report failure, so a
conversation never fails because of memory."""
from __future__ import annotations

import logging
from uuid import UUID

from app.platform.persistence import V3Repository

logger = logging.getLogger(__name__)

MAX_ROWS = 40  # per learner: adding one more removes the oldest
LIST_COLUMNS = "id,kind,text,language_code,created_at"


class AgentMemoryRepository(V3Repository):
    table_name = "learner_agent_memory"

    def list_for_learner(self, user_id: UUID, *, limit: int = MAX_ROWS) -> list[dict]:
        """The learner's own rows, newest first; empty when they cannot be read."""
        try:
            rows = (self.table().select(LIST_COLUMNS).eq("user_id", str(user_id))
                    .order("created_at", desc=True).limit(max(1, min(limit, MAX_ROWS))).execute().data or [])
        except Exception as exc:
            logger.warning("agent memory unavailable op=list error=%s", type(exc).__name__)
            return []
        return [dict(row) for row in rows]

    def add(self, user_id: UUID, *, kind: str, text: str, language_code: str | None) -> bool:
        """Stores one row; at MAX_ROWS the oldest ones are removed first. False when it could not be stored."""
        try:
            kept = (self.table().select("id").eq("user_id", str(user_id)).order("created_at", desc=True)
                    .limit(1000).execute().data or [])
            surplus = [row["id"] for row in kept[MAX_ROWS - 1:]]
            if surplus:
                self.table().delete().eq("user_id", str(user_id)).in_("id", surplus).execute()
            stored = self.table().insert({"user_id": str(user_id), "kind": kind, "text": text,
                                          "language_code": language_code}).execute()
            return bool(stored.data)
        except Exception as exc:
            logger.warning("agent memory unavailable op=add error=%s", type(exc).__name__)
            return False

    def delete_one(self, user_id: UUID, memory_id: UUID) -> bool:
        """True when this learner's row existed and was removed; another learner's id removes nothing."""
        try:
            result = (self.table().delete().eq("user_id", str(user_id)).eq("id", str(memory_id)).execute())
        except Exception as exc:
            logger.warning("agent memory unavailable op=delete_one error=%s", type(exc).__name__)
            return False
        return bool(result.data)

    def delete_all(self, user_id: UUID) -> bool:
        """True when the learner's rows are gone (also when there were none); False when it failed."""
        try:
            self.table().delete().eq("user_id", str(user_id)).execute()
        except Exception as exc:
            logger.warning("agent memory unavailable op=delete_all error=%s", type(exc).__name__)
            return False
        return True

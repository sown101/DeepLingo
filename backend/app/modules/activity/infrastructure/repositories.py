"""Learning-log and study-request persistence. Service-role access with the learner named on every query;
both tables are backend-only (RLS on, no grants to learners)."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from httpx import TransportError

from app.modules.activity.domain.models import ActivityEntry, ActivityRecord, StudyRequest
from app.platform.persistence import V3Repository, fetch_pages

_LOG_COLUMNS = "id,language_code,kind,item_type,item_id,source_type,source_id,outcome,score,detail,occurred_at"


class ActivityLogRepository(V3Repository):
    table_name = "learner_activity_log"

    @staticmethod
    def _insert_row(entry: ActivityEntry) -> dict:
        row = {
            "user_id": str(entry.user_id), "language_code": entry.language_code,
            "client_event_id": entry.client_event_id, "kind": entry.kind, "outcome": entry.outcome,
            "item_type": entry.item_type, "item_id": entry.item_id, "source_type": entry.source_type,
            "source_id": entry.source_id, "score": round(entry.score, 1) if entry.score is not None else None,
            "detail": entry.detail,
        }
        if entry.occurred_at is not None:
            row["occurred_at"] = entry.occurred_at.isoformat()
        return row

    def insert_once(self, entry: ActivityEntry) -> bool:
        # ON CONFLICT DO NOTHING: only a newly inserted row comes back.
        result = self.table().upsert(self._insert_row(entry), on_conflict="user_id,client_event_id",
                                     ignore_duplicates=True).execute()
        return bool(result.data)

    def insert_and_close(self, entry: ActivityEntry, request_kind: str) -> bool:
        result = self.client.schema(self.schema).rpc("record_activity_with_closure", {
            "p_entry": self._insert_row(entry), "p_request_kind": request_kind,
        }).execute()
        return result.data is True

    def insert_consented(self, entry: ActivityEntry, request_kind: str | None) -> bool:
        result = self.client.schema(self.schema).rpc("record_consented_speech_activity", {
            "p_entry": self._insert_row(entry), "p_request_kind": request_kind,
        }).execute()
        return result.data is True

    def by_event(self, user_id: UUID, event_id: str) -> ActivityRecord | None:
        rows = (self.table().select(_LOG_COLUMNS).eq("user_id", str(user_id))
                .eq("client_event_id", event_id).limit(1).execute().data or [])
        return ActivityRecord(**rows[0]) if rows else None

    def region_totals(self, user_id: UUID, library_item_id: UUID, start_id: UUID, end_id: UUID) -> dict:
        return self.client.schema(self.schema).rpc("study_region_result", {
            "p_user_id": str(user_id), "p_library_item_id": str(library_item_id),
            "p_start_id": str(start_id), "p_end_id": str(end_id),
        }).execute().data

    def recent(self, *, user_id: UUID, language_code: str, since: datetime | None, kinds: list[str] | None,
               limit: int) -> list[ActivityRecord]:
        query = self.table().select(_LOG_COLUMNS).eq("user_id", str(user_id)).eq("language_code", language_code)
        if since is not None:
            query = query.gte("occurred_at", since.isoformat())
        if kinds:
            query = query.in_("kind", kinds)
        rows = query.order("occurred_at", desc=True).limit(limit).execute().data or []
        return [ActivityRecord(**row) for row in rows]

    def speaking_between(self, user_id: UUID, start: datetime, end: datetime, *, language_code: str):
        query = (self.table().select(_LOG_COLUMNS).eq("user_id", str(user_id)).eq("language_code", language_code)
                 .eq("kind", "speaking_session").gte("occurred_at", start.isoformat()).lt("occurred_at", end.isoformat())
                 .order("occurred_at", desc=True).order("id", desc=True))
        return [ActivityRecord(**row) for row in fetch_pages(query, 10_000)]

    def for_source(self, *, user_id: UUID, source_type: str, source_id: str, limit: int) -> list[ActivityRecord]:
        rows = (self.table().select(_LOG_COLUMNS).eq("user_id", str(user_id)).eq("source_type", source_type)
                .eq("source_id", source_id).order("occurred_at", desc=True).limit(limit).execute().data or [])
        return [ActivityRecord(**row) for row in rows]


class StudyRequestRepository(V3Repository):
    table_name = "learner_study_requests"

    def open_for_item(self, *, user_id: UUID, language_code: str, kind: str, item_type: str, item_id: str,
                      created_after: datetime) -> StudyRequest | None:
        rows = (self.table().select("*").eq("user_id", str(user_id)).eq("language_code", language_code)
                .eq("kind", kind).eq("item_type", item_type).eq("item_id", item_id).eq("status", "open")
                .gte("created_at", created_after.isoformat()).order("created_at", desc=True).limit(1)
                .execute().data or [])
        return StudyRequest(**rows[0]) if rows else None

    def create(self, *, user_id: UUID, language_code: str, kind: str, item_type: str, item_id: str,
               reason: str | None, created_by: str) -> StudyRequest:
        rows = self.table().insert({
            "user_id": str(user_id), "language_code": language_code, "kind": kind, "item_type": item_type,
            "item_id": item_id, "reason": reason, "created_by": created_by,
        }).execute().data or []
        if not rows:
            raise RuntimeError("study request was not stored")
        return StudyRequest(**rows[0])

    def create_deduped(self, *, user_id: UUID, language_code: str, kind: str, item_type: str, item_id: str,
                       reason: str | None, created_by: str, created_after: datetime,
                       deadline: datetime | None = None,
                       operation_id: UUID | None = None) -> tuple[StudyRequest, bool]:
        params = {
            "p_user_id": str(user_id), "p_language_code": language_code, "p_kind": kind, "p_item_type": item_type,
            "p_item_id": item_id, "p_reason": reason, "p_created_by": created_by,
            "p_created_after": created_after.isoformat(),
        }
        function = "create_deduped_study_request"
        if deadline is not None:
            function = "create_timed_study_request"
            params["p_deadline"] = deadline.isoformat()
        if operation_id is not None and deadline is not None:
            function = "create_received_study_request"
            params["p_operation_id"] = str(operation_id)
            del params["p_reason"], params["p_created_by"]
        try:
            result = self.client.schema(self.schema).rpc(function, params).execute().data
        except (TransportError, OSError):
            if function != "create_received_study_request":
                raise
            result = self.client.schema(self.schema).rpc(function, params).execute().data
        return StudyRequest(**result["request"]), result["created"]

    def list(self, *, user_id: UUID, language_code: str, status: str | None, limit: int) -> list[StudyRequest]:
        query = self.table().select("*").eq("user_id", str(user_id)).eq("language_code", language_code)
        if status is not None:
            query = query.eq("status", status)
        return [StudyRequest(**row) for row in query.order("created_at", desc=True).limit(limit).execute().data or []]

    def list_redo(self, user_id: UUID, language_code: str, *, limit: int = 100) -> list[StudyRequest]:
        rows = (self.table().select("*").eq("user_id", str(user_id)).eq("language_code", language_code)
                .eq("status", "open").eq("kind", "grammar_redo").order("created_at", desc=True)
                .order("id", desc=True).limit(limit).execute().data or [])
        return [StudyRequest(**row) for row in rows]

    def close_open_for_item(self, *, user_id: UUID, language_code: str, item_type: str, item_id: str,
                            closed_at: datetime, kind: str | None = None) -> int:
        query = (self.table().update({"status": "done", "closed_at": closed_at.isoformat()})
                 .eq("user_id", str(user_id)).eq("language_code", language_code).eq("item_type", item_type)
                 .eq("item_id", item_id).eq("status", "open"))
        if kind is not None:
            query = query.eq("kind", kind)
        return len(query.execute().data or [])

    def dismiss(self, *, user_id: UUID, request_id: UUID, closed_at: datetime) -> StudyRequest | None:
        rows = (self.table().update({"status": "dismissed", "closed_at": closed_at.isoformat()})
                .eq("id", str(request_id)).eq("user_id", str(user_id)).eq("status", "open").execute().data or [])
        if rows:
            return StudyRequest(**rows[0])
        rows = (self.table().select("*").eq("id", str(request_id)).eq("user_id", str(user_id)).limit(1)
                .execute().data or [])
        return StudyRequest(**rows[0]) if rows else None

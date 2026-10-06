from uuid import UUID

from app.modules.learning.domain.session import SessionActivity
from app.platform.persistence import V3Repository


class SessionActivityRepository(V3Repository):
    table_name = "session_activities"

    def get_by_id(self, activity_id: UUID) -> SessionActivity | None:
        result = self.table().select("*").eq("id", str(activity_id)).limit(1).execute()
        rows = result.data or []
        return SessionActivity(**rows[0]) if rows else None

    def create_many(self, rows: list[dict]) -> list[SessionActivity]:
        if not rows:
            return []
        result = self.table().insert(rows).execute()
        return [SessionActivity(**row) for row in result.data or []]

    def list_for_session(self, session_id: UUID) -> list[SessionActivity]:
        result = self.table().select("*").eq("session_id", str(session_id)).order("position").execute()
        return [SessionActivity(**row) for row in (result.data or [])]

    def update_status(self, *, activity_id: UUID, status: str) -> SessionActivity | None:
        result = self.table().update({"status": status}).eq("id", str(activity_id)).execute()
        rows = result.data or []
        return SessionActivity(**rows[0]) if rows else None

    def materialize_if_absent(
        self,
        *,
        user_id: UUID,
        activity_id: UUID,
        prompt_payload: dict,
        expected_response_payload: dict | None,
    ) -> tuple[SessionActivity | None, bool]:
        result = self.client.schema(self.schema).rpc("materialize_session_activity_if_absent", {
            "p_user_id": str(user_id),
            "p_session_activity_id": str(activity_id),
            "p_prompt_payload": prompt_payload,
            "p_expected_response_payload": expected_response_payload,
        }).execute()
        data = result.data
        if isinstance(data, list):
            data = data[0] if len(data) == 1 else None
        if not isinstance(data, dict) or not isinstance(data.get("installed"), bool):
            raise ValueError("Malformed materialization receipt")
        return SessionActivity.model_validate(data["activity"]), data["installed"]

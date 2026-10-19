from datetime import datetime
from uuid import UUID

from app.modules.assessment.application.ports import (
    AttemptActivityClosed,
    AttemptOwnershipError,
    AttemptReconciliationConflict,
)
from app.modules.assessment.domain.models import Attempt
from app.platform.persistence import V3Repository


class AttemptRepository(V3Repository):
    table_name = "attempts"

    def list_submitted_at_since(self, *, user_id: UUID, since: datetime) -> list[datetime]:
        """Owner-scoped read of submission timestamps only (no responses)."""
        result = (
            self.table()
            .select("submitted_at")
            .eq("user_id", str(user_id))
            .eq("status", "submitted")
            .gte("submitted_at", since.isoformat())
            .order("submitted_at")
            .limit(20000)
            .execute()
        )
        return [
            datetime.fromisoformat(row["submitted_at"])
            for row in (result.data or [])
            if row.get("submitted_at")
        ]

    def get_for_user(self, *, attempt_id: UUID, user_id: UUID) -> Attempt | None:
        result = (
            self.table()
            .select("*")
            .eq("id", str(attempt_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Attempt(**rows[0]) if rows else None

    def get_by_activity_number_for_user(
        self,
        *,
        activity_id: UUID,
        user_id: UUID,
        attempt_number: int,
    ) -> Attempt | None:
        result = (
            self.table()
            .select("*")
            .eq("activity_id", str(activity_id))
            .eq("user_id", str(user_id))
            .eq("attempt_number", attempt_number)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Attempt(**rows[0]) if rows else None

    def get_latest_for_activity_user(self, *, activity_id: UUID, user_id: UUID) -> Attempt | None:
        result = (
            self.table()
            .select("*")
            .eq("activity_id", str(activity_id))
            .eq("user_id", str(user_id))
            .order("attempt_number", desc=True)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Attempt(**rows[0]) if rows else None

    def list_for_activity_user(self, *, activity_id: UUID, user_id: UUID) -> list[Attempt]:
        result = (
            self.table()
            .select("*")
            .eq("activity_id", str(activity_id))
            .eq("user_id", str(user_id))
            .order("attempt_number")
            .execute()
        )
        return [Attempt(**row) for row in (result.data or [])]

    def get_by_submission_for_user(self, *, user_id: UUID, submission_id: UUID) -> Attempt | None:
        """Owner-scoped, read-only lookup of one transport key (A25 reconcile on a closed question)."""
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("submission_id", str(submission_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Attempt(**rows[0]) if rows else None

    def create_or_reconcile_attempt(self, data: dict) -> tuple[Attempt, bool]:
        """One short DB transaction; never SELECT/INSERT or mutable upsert here."""
        params = {
            "p_user_id": data["user_id"],
            "p_activity_id": data["activity_id"],
            "p_submission_id": data["submission_id"],
            "p_response_payload": data["response_payload"],
            "p_started_at": data.get("started_at"),
            "p_submitted_at": data.get("submitted_at"),
            "p_duration_ms": data.get("duration_ms"),
            "p_client_metadata": data.get("client_metadata", {}),
        }
        try:
            result = self.client.schema(self.schema).rpc("create_or_reconcile_attempt", params).execute()
        except Exception as exc:
            # Only classified SQL failures become public domain errors; never log bodies.
            message = getattr(exc, "message", "")
            if message == "submission_conflict":
                raise AttemptReconciliationConflict("submission_conflict") from exc
            if message == "activity_not_found":
                raise AttemptOwnershipError("activity_not_found") from exc
            if message == "activity_closed":
                raise AttemptActivityClosed("activity_closed") from exc
            raise
        payload = result.data
        if not isinstance(payload, dict) or not isinstance(payload.get("created"), bool):
            raise ValueError("invalid_attempt_receipt")
        return Attempt(**payload["attempt"]), payload["created"]

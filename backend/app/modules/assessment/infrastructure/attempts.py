from datetime import datetime
from uuid import UUID

from app.modules.assessment.application.ports import (
    ActivityAlreadyAnswered,
    AttemptActivityClosed,
    AttemptOwnershipError,
    AttemptReconciliationConflict,
    GradedAttemptConflict,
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

    def applied_activity_ids(self, *, user_id: UUID, activity_ids: list[UUID]) -> set[UUID]:
        """The activities among these with a graded answer of this learner: one read for a whole session."""
        if not activity_ids:
            return set()
        rows = (
            self.table().select("activity_id")
            .eq("user_id", str(user_id)).in_("activity_id", [str(item) for item in activity_ids])
            .not_.is_("graded_at", "null")
            .execute().data or []
        )
        return {UUID(str(row["activity_id"])) for row in rows}

    def submit_graded(self, payload: dict) -> dict:
        """One short DB transaction (`submit_graded_attempt`); never SELECT/INSERT or mutable upsert here."""
        try:
            result = self.client.schema(self.schema).rpc("submit_graded_attempt", {"p_payload": payload}).execute()
        except Exception as exc:
            # Only classified SQL failures become domain errors; never log bodies.
            message = getattr(exc, "message", "") or ""
            if message == "submission_conflict":
                raise AttemptReconciliationConflict("submission_conflict") from exc
            if message == "activity_answered":
                raise ActivityAlreadyAnswered("activity_answered") from exc
            if message == "activity_not_found":
                raise AttemptOwnershipError("activity_not_found") from exc
            if message == "activity_closed":
                raise AttemptActivityClosed("activity_closed") from exc
            if message.startswith("graded_attempt_conflict"):
                raise GradedAttemptConflict(message) from exc
            raise
        data = result.data
        if isinstance(data, list):
            data = data[0] if data else None
        if not isinstance(data, dict) or data.get("status") not in {"created", "reused"}:
            raise ValueError("invalid_graded_attempt_receipt")
        return data

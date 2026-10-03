from __future__ import annotations

from typing import Any
from uuid import UUID

from app.domain.models.review import ReviewMode
from app.domain.models.review_materialization import ReviewMaterializationReservation


class ReviewMaterializationRepository:
    def __init__(self, client: Any):
        self.client = client

    def reserve(self, payload: dict[str, Any]) -> ReviewMaterializationReservation:
        result = self.client.rpc("reserve_review_materialization", {"p_payload": payload}).execute()
        row = _single_row(result.data)
        return ReviewMaterializationReservation(**row)

    def mark_active(
        self,
        *,
        materialization_id: UUID,
        user_id: UUID,
        session_activity_id: UUID,
    ) -> ReviewMaterializationReservation:
        result = (
            self.client.rpc(
                "mark_review_materialization_active",
                {
                    "p_materialization_id": str(materialization_id),
                    "p_user_id": str(user_id),
                    "p_session_activity_id": str(session_activity_id),
                },
            )
            .execute()
        )
        row = _single_row(result.data)
        return ReviewMaterializationReservation(**row)

    def mark_failed(
        self,
        *,
        materialization_id: UUID,
        user_id: UUID,
        session_activity_id: UUID,
        reason: str,
    ) -> ReviewMaterializationReservation:
        result = (
            self.client.rpc(
                "mark_review_materialization_failed",
                {
                    "p_materialization_id": str(materialization_id),
                    "p_user_id": str(user_id),
                    "p_session_activity_id": str(session_activity_id),
                    "p_reason": reason[:500],
                },
            )
            .execute()
        )
        row = _single_row(result.data)
        return ReviewMaterializationReservation(**row)

    def get_for_session_activity(
        self,
        *,
        user_id: UUID,
        session_activity_id: UUID,
    ) -> ReviewMaterializationReservation | None:
        table = self.client.schema("v3").table("review_materializations") if hasattr(self.client, "schema") else self.client.table("v3.review_materializations")
        result = (
            table.select("*")
            .eq("user_id", str(user_id))
            .eq("session_activity_id", str(session_activity_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        if not rows:
            return None
        return ReviewMaterializationReservation(**_result_row(rows[0], created=False))

    def list_for_session(
        self,
        *,
        user_id: UUID,
        learning_session_id: UUID,
    ) -> list[ReviewMaterializationReservation]:
        table = self.client.schema("v3").table("review_materializations") if hasattr(self.client, "schema") else self.client.table("v3.review_materializations")
        result = (
            table.select("*")
            .eq("user_id", str(user_id))
            .eq("learning_session_id", str(learning_session_id))
            .execute()
        )
        return [ReviewMaterializationReservation(**_result_row(row, created=False)) for row in (result.data or [])]


def reserve_review_materialization_payload(
    *,
    user_id: UUID,
    language_code: str,
    concept_id: UUID,
    review_mode: ReviewMode,
    review_state_id: UUID,
    source_review_state_version: int,
    activity_type: str,
    learning_object_id: UUID,
    transcript_segment_id: UUID,
    goal: dict[str, Any],
    learning_session_id: UUID | None = None,
    position: int | None = None,
) -> dict[str, Any]:
    payload = {
        "user_id": str(user_id),
        "language_code": language_code,
        "concept_id": str(concept_id),
        "review_mode": review_mode.value,
        "review_state_id": str(review_state_id),
        "source_review_state_version": source_review_state_version,
        "activity_type": activity_type,
        "learning_object_id": str(learning_object_id),
        "transcript_segment_id": str(transcript_segment_id),
        "goal": goal,
    }
    if learning_session_id is not None:
        payload["learning_session_id"] = str(learning_session_id)
    if position is not None:
        payload["position"] = position
    return payload


def _single_row(data: Any) -> dict[str, Any]:
    if isinstance(data, list):
        data = data[0] if data else None
    if not isinstance(data, dict):
        raise ValueError("Review materialization RPC returned no row")
    return data


def _result_row(row: dict[str, Any], *, created: bool) -> dict[str, Any]:
    return {
        "materialization_id": row["id"],
        "user_id": row["user_id"],
        "concept_id": row["concept_id"],
        "review_mode": row["review_mode"],
        "review_state_id": row["review_state_id"],
        "source_review_state_version": row["source_review_state_version"],
        "learning_session_id": row["learning_session_id"],
        "session_activity_id": row["session_activity_id"],
        "activity_type": row["activity_type"],
        "status": row["status"],
        "created": created,
        "metadata": row.get("metadata") or {},
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.modules.assessment.application.ports import AssessmentApplicationConflict
from app.modules.assessment.domain.application_commit import (
    AssessmentApplicationCommit,
    AssessmentApplicationResult,
    AssessmentApplicationStatus,
)


class AssessmentApplicationRepository:
    def __init__(self, client: Any):
        self.client = client

    def apply(self, commit: AssessmentApplicationCommit) -> AssessmentApplicationResult:
        payload = commit.model_dump(mode="json")
        # An effect the commit does not carry is left out of the payload: the RPC tests
        # `p_payload->'mastery' is not null`, and a JSON null is not SQL NULL (M1 S5).
        for key in ("mastery", "review_transition"):
            if payload.get(key) is None:
                payload.pop(key, None)
        rpc_name = (
            "apply_first_video_learning_assessment"
            if commit.review_transition and commit.review_transition.get("initial_review_state")
            else "apply_assessment_application"
        )
        try:
            result = self.client.rpc(rpc_name, {"p_payload": payload}).execute()
        except Exception as exc:
            if "assessment_application_conflict" in str(exc):
                raise AssessmentApplicationConflict(str(exc)) from exc
            raise
        rows = result.data or {}
        if isinstance(rows, list):
            rows = rows[0] if rows else {}
        status = rows.get("status")
        if status == AssessmentApplicationStatus.CONFLICT.value:
            raise AssessmentApplicationConflict(rows.get("reason") or "assessment_application_conflict")
        return AssessmentApplicationResult(
            status=AssessmentApplicationStatus(status),
            assessment_id=UUID(str(rows["assessment_id"])),
            application_id=UUID(str(rows["application_id"])) if rows.get("application_id") else None,
            metadata=rows.get("metadata") or {},
        )

    def get_for_assessment(self, *, assessment_id: UUID, user_id: UUID) -> AssessmentApplicationResult | None:
        table = self.client.schema("v3").table("assessment_applications") if hasattr(self.client, "schema") else self.client.table("v3.assessment_applications")
        result = (
            table.select("*")
            .eq("assessment_id", str(assessment_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        if not rows:
            return None
        row = rows[0]
        return AssessmentApplicationResult(
            status=AssessmentApplicationStatus.REUSED,
            assessment_id=UUID(str(row["assessment_id"])),
            application_id=UUID(str(row["id"])),
            metadata=row.get("metadata") or {},
        )

    def applied_activity_ids(self, *, user_id: UUID, activity_ids: list[UUID]) -> set[UUID]:
        """The activities among these with an applied Assessment of this learner's answer: two reads
        for a whole session instead of three per activity."""
        if not activity_ids:
            return set()
        v3 = self.client.schema("v3")
        attempts = (
            v3.table("attempts").select("id,activity_id")
            .eq("user_id", str(user_id)).in_("activity_id", [str(item) for item in activity_ids])
            .execute().data or []
        )
        if not attempts:
            return set()
        activity_by_attempt = {str(row["id"]): UUID(str(row["activity_id"])) for row in attempts}
        applied = (
            v3.table("assessment_applications").select("attempt_id")
            .eq("user_id", str(user_id)).in_("attempt_id", list(activity_by_attempt))
            .execute().data or []
        )
        return {activity_by_attempt[str(row["attempt_id"])] for row in applied
                if str(row["attempt_id"]) in activity_by_attempt}

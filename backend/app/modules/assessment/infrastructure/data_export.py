"""Assessment-module rows for the learner data export: the learner's own answers and the
feedback they received. Raw AI diagnostics are not exported."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows


class AssessmentDataSection:
    name = "assessment"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> dict[str, list[dict]]:
        attempts = select_rows(self.client, "attempts",
                               "id,activity_id,attempt_number,status,response_payload,submitted_at,duration_ms,outcome,score,graded_at",
                               filters={"user_id": str(user_id)})
        assessments = select_rows(
            self.client, "assessments",
            "attempt_id,meaning_score,grammar_score,naturalness_score,pronunciation_score,fluency_score,"
            "overall_score,feedback,assessed_at",
            filters={}, in_filter=("attempt_id", [attempt["id"] for attempt in attempts]))
        return {"attempts": attempts, "assessments": assessments}

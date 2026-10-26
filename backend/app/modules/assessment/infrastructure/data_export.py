"""Assessment-module rows for the learner data export: the learner's own answers, with their grade (outcome,
score, graded_at). Feedback text and raw AI diagnostics are not stored and not exported (B4.3)."""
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
        return {"attempts": attempts}

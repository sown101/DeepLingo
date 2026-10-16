"""Learning-module rows for the learner data export: sessions and their activities, and daily
study plans with their proposals. Activity prompts and hidden expected answers are not exported."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows


class LearningDataSection:
    name = "learning"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> dict[str, list[dict]]:
        sessions = select_rows(self.client, "learning_sessions",
                               "id,language_code,type,status,started_at,completed_at,created_at",
                               filters={"user_id": str(user_id)})
        activities = select_rows(self.client, "session_activities",
                                 "id,session_id,concept_id,activity_type,position,status,review_origin,created_at",
                                 filters={}, in_filter=("session_id", [session["id"] for session in sessions]))
        plans = select_rows(self.client, "companion_plans", "id,language_code,plan_day,intro,created_at",
                            filters={"user_id": str(user_id)})
        proposals = select_rows(self.client, "companion_proposals",
                                "id,plan_id,position,kind,library_item_id,video_title,companion_entry,item_count,"
                                "minutes,reason,status,decided_at,created_at",
                                filters={"user_id": str(user_id)})
        return {"sessions": sessions, "activities": activities, "study_plans": plans,
                "study_plan_proposals": proposals}

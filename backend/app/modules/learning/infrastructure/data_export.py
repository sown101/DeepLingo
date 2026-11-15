"""Learning-module rows for the learner data export: speaking sessions, daily study plans with their
proposals, the M1 practice log and what the agent remembers."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows, unexpired


class LearningDataSection:
    name = "learning"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> dict[str, list[dict]]:
        plans = select_rows(self.client, "companion_plans", "id,language_code,plan_day,intro,created_at",
                            filters={"user_id": str(user_id)})
        proposals = select_rows(self.client, "companion_proposals",
                                "id,plan_id,position,kind,library_item_id,video_title,companion_entry,item_count,"
                                "minutes,reason,status,decided_at,created_at",
                                filters={"user_id": str(user_id)})
        practice = select_rows(self.client, "learner_practice_events",
                               "id,library_item_id,kind,origin,segment_id,payload,created_at",
                               filters={"user_id": str(user_id)})
        # M1 S7d: the words the learner looked up (while kept).
        looked_up = unexpired(select_rows(self.client, "learner_looked_up_concepts",
                                          "concept_id,source,lookup_count,first_looked_up_at,last_looked_up_at,expires_at",
                                          filters={"user_id": str(user_id)}))
        speaking = select_rows(self.client, "speaking_sessions",
                               "id,language_code,library_item_id,status,targets,events,occurred_at,created_at",
                               filters={"user_id": str(user_id)})
        try:
            activity = select_rows(self.client, "learner_speaking_activity", "language_code,source,seconds,occurred_at",
                                   filters={"user_id": str(user_id)})
        except Exception:
            activity = []  # the table may not exist yet in this environment
        try:
            memory = select_rows(self.client, "learner_agent_memory", "id,language_code,kind,text,created_at",
                                 filters={"user_id": str(user_id)})
        except Exception:
            memory = []  # the table may not exist yet in this environment
        return {"speaking_sessions": speaking, "agent_memory": memory, "speaking_activity": activity, "study_plans": plans,
                "study_plan_proposals": proposals, "practice_events": practice,
                "looked_up_words": looked_up}

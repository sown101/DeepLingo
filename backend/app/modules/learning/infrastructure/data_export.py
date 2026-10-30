"""Learning-module rows for the learner data export: sessions and their activities, daily study
plans with their proposals, and the M1 practice log. Activity prompts and hidden expected answers
are not exported."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows, unexpired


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
        practice = unexpired(select_rows(self.client, "learner_practice_events",
                                         "id,library_item_id,kind,origin,segment_id,payload,created_at,expires_at",
                                         filters={"user_id": str(user_id)}))
        # M1 S7d: Quick review candidates from lookups (while kept) and words removed from Quick review.
        looked_up = unexpired(select_rows(self.client, "learner_looked_up_concepts",
                                          "concept_id,source,lookup_count,first_looked_up_at,last_looked_up_at,expires_at",
                                          filters={"user_id": str(user_id)}))
        skips = select_rows(self.client, "learner_quick_review_skips", "concept_id,created_at",
                            filters={"user_id": str(user_id)})
        speaking = select_rows(self.client, "speaking_sessions",
                               "id,language_code,library_item_id,status,targets,events,occurred_at,created_at",
                               filters={"user_id": str(user_id)})
        grammar = select_rows(self.client, "learner_grammar_review_results",
                              "attempt_id,bank_hash,bank_version,question_id,grammar_key,language_code,"
                              "selected_option_id,is_correct,created_at", filters={"user_id": str(user_id)})
        try:
            activity = select_rows(self.client, "learner_speaking_activity", "language_code,source,seconds,occurred_at",
                                   filters={"user_id": str(user_id)})
        except Exception:
            activity = []  # the table may not exist yet in this environment
        return {"grammar_review_results": grammar, "speaking_sessions": speaking, "speaking_activity": activity, "sessions": sessions, "activities": activities, "study_plans": plans,
                "study_plan_proposals": proposals, "practice_events": practice,
                "looked_up_words": looked_up, "quick_review_skips": skips}

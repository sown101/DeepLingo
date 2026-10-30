"""Learner-module rows for the learner data export (profile, languages, progress, organisation, voice consent, personalization signals)."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows


class LearnerOwnDataSection:
    name = "learner"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> dict[str, Any]:
        uid = str(user_id)

        def rows(table: str, columns: str, column: str = "user_id") -> list[dict]:
            return select_rows(self.client, table, columns, filters={column: uid})

        groups = rows("word_groups", "id,language_code,name,color,description,created_at")
        group_items = select_rows(self.client, "word_group_items", "group_id,saved_concept_id,added_at", filters={},
                                  in_filter=("group_id", [group["id"] for group in groups]))
        profile = rows("profiles", "display_name,timezone,created_at", column="id")
        return {
            "profile": profile[0] if profile else None,
            "language_preferences": rows(
                "user_language_preferences",
                "language_code,support_language_code,target_level,declared_level,daily_new_limit,learning_goal,is_primary,"
                "created_at,updated_at"),
            "saved_concepts": rows(
                "saved_concepts",
                "id,concept_id,note,save_source,created_at,status,explicit,priority,level_label,rung,activated_at,"
                "language_code"),
            "target_events": rows("target_events", "concept_id,kind,outcome,context_key,quote,error_type,occurred_at"),
            "known_concepts": rows("learner_known_concepts", "concept_id,language_code,created_at"),
            "video_words": rows("learner_video_words", "library_item_id,concept_id,created_at"),
            "word_groups": [{**group, "items": [item for item in group_items if item["group_id"] == group["id"]]}
                            for group in groups],
            "voice_consent": (rows("learner_agent_consent", "voice_consent,decided_at,updated_at") or [None])[0],
            "personalization_signals": rows(
                "learner_personalization_signals", "language_code,kind,code,usage_count,created_at,updated_at"),
        }

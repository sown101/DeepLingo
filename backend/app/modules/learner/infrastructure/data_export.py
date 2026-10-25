"""Learner-module rows for the learner data export (profile, languages, progress, organisation, memory)."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows, unexpired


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
            "skill_states": rows("learner_skill_states", "language_code,skill,score,confidence,sample_count,updated_at"),
            "concept_mastery": rows(
                "concept_mastery",
                "concept_id,recognition,comprehension,listening,recall,production,speaking,overall,confidence,"
                "state,sample_count,last_seen_at,last_assessed_at"),
            "saved_concepts": rows(
                "saved_concepts",
                "id,concept_id,note,save_source,created_at,status,explicit,priority,level_label,rung,activated_at,"
                "language_code"),
            "target_events": rows("target_events", "concept_id,kind,outcome,context_key,quote,error_type,occurred_at"),
            "known_concepts": rows("learner_known_concepts", "concept_id,language_code,created_at"),
            "word_groups": [{**group, "items": [item for item in group_items if item["group_id"] == group["id"]]}
                            for group in groups],
            "companion_memory_settings": (rows("learner_companion_settings", "memory_enabled,decided_at") or [None])[0],
            "companion_memory": unexpired(rows(
                "learner_companion_memory",
                "kind,language_code,text,example_quote,concept_id,usage_count,source_entry,created_at,expires_at")),
        }

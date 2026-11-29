"""Learner-module rows for the learner data export (profile, languages, progress, organisation, voice consent,
personalization signals and, FR-3.11, the transcript consent and kept spoken turns)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from postgrest.exceptions import APIError

from app.modules.learner.application.data_export import LearnerDataExportService
from app.modules.learner.domain.speech_transcripts import retention_cutoff

from app.platform.persistence import ExportSnapshot, SelectTooLarge, select_optional_rows, select_rows

TRANSCRIPT_COLUMNS = ("session_id,turn_index,language_code,library_item_id,topic,assistance_level,agent_text,"
                      "learner_text,recognized_text,word_scores,grammar_errors,occurred_at,created_at")


class ConsistentLearnerExport:
    def __init__(self, client, *, sections, concept_labels):
        self.client = client
        self.sections = sections
        self.concept_labels = concept_labels

    def export(self, user_id: UUID) -> dict:
        try:
            snapshot = self.client.schema("v3").rpc(
                "read_learner_export_snapshot", {"p_user_id": str(user_id)},
            ).execute().data
        except APIError as exc:
            if exc.code == "54000":
                raise SelectTooLarge("learner export") from exc
            raise
        if not isinstance(snapshot, dict):
            raise RuntimeError("Invalid learner export snapshot")
        reader = ExportSnapshot(snapshot)
        return LearnerDataExportService(
            sections=[section(reader) for section in self.sections],
            concept_labels=self.concept_labels(reader),
        ).export(user_id)


class LearnerOwnDataSection:
    name = "learner"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> dict[str, Any]:
        uid = str(user_id)

        def rows(table: str, columns: str, column: str = "user_id", *, optional: bool = False,
                 order_by: tuple[str, ...] = ("id",)) -> list[dict]:
            read = select_optional_rows if optional else select_rows
            return read(self.client, table, columns, filters={column: uid}, order_by=order_by)

        groups = rows("word_groups", "id,language_code,name,color,description,created_at")
        group_items = select_rows(self.client, "word_group_items", "group_id,saved_concept_id,added_at", filters={},
                                  in_filter=("group_id", [group["id"] for group in groups]),
                                  order_by=("group_id", "saved_concept_id"))
        imports = rows("word_group_import_rows", "id,group_id,position,raw_text,user_gloss,resolution,created_at")
        items_by_group: dict[str, list[dict]] = {}
        imports_by_group: dict[str, list[dict]] = {}
        for item in group_items:
            items_by_group.setdefault(item["group_id"], []).append(item)
        for item in imports:
            imports_by_group.setdefault(item["group_id"], []).append(item)
        profile = rows("profiles", "display_name,timezone,created_at", column="id")
        transcript_consent = (rows("learner_agent_consent", "transcript_consent,transcript_decided_at",
                                   optional=True, order_by=("user_id",)) or [None])[0]
        cutoff = retention_cutoff(datetime.now(UTC))
        transcripts = [row for row in rows("learner_speech_transcripts", TRANSCRIPT_COLUMNS, optional=True)
                       if datetime.fromisoformat(str(row["occurred_at"]).replace("Z", "+00:00")) > cutoff]
        return {
            "profile": profile[0] if profile else None,
            "language_preferences": rows(
                "user_language_preferences",
                "language_code,support_language_code,target_level,declared_level,learning_goal,is_primary,"
                "created_at,updated_at"),
            "saved_concepts": rows(
                "saved_concepts",
                "id,concept_id,note,save_source,created_at,status,explicit,priority,level_label,rung,activated_at,"
                "language_code,favorite"),
            "target_events": rows("target_events", "concept_id,kind,outcome,context_key,quote,error_type,occurred_at"),
            "video_words": rows("learner_video_words", "library_item_id,concept_id,created_at",
                                order_by=("library_item_id", "concept_id")),
            "word_groups": [{**group, "items": items_by_group.get(group["id"], []),
                             "pending_imports": imports_by_group.get(group["id"], [])} for group in groups],
            "voice_consent": (rows("learner_agent_consent", "voice_consent,decided_at,updated_at",
                                   order_by=("user_id",)) or [None])[0],
            "personalization_signals": rows(
                "learner_personalization_signals", "language_code,kind,code,usage_count,created_at,updated_at"),
            "transcript_consent": transcript_consent,
            "pronunciation_scores": rows("learner_pronunciation_scores",
                                         "occurred_at,language_code,source,pronunciation,accuracy,fluency,weak_words",
                                         optional=True),
            "speech_transcripts": sorted(transcripts, key=lambda row: (str(row["occurred_at"]), row["turn_index"])),
        }

"""Content-module rows for the learner data export: the learner's Library, and labels for
Concepts referenced elsewhere in the export (shared content, not learner-owned)."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from app.platform.persistence import select_rows


class LibraryDataSection:
    name = "library"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> list[dict]:
        items = select_rows(self.client, "learner_videos", "id,video_id,created_at",
                            filters={"user_id": str(user_id)}, order_by=("id",))
        videos = {
            row["id"]: row for row in select_rows(
                self.client, "videos", "id,source,external_video_id,title,original_language_code", filters={},
                in_filter=("id", [item["video_id"] for item in items]), order_by=("id",))
        }
        workspaces = {
            row["library_item_id"]: row for row in select_rows(
                self.client, "learner_video_workspaces",
                "library_item_id,position_ms,region_transcript_id,region_start_segment_id,region_end_segment_id",
                filters={"user_id": str(user_id)}, order_by=("library_item_id",))
        }
        exported = []
        for item in items:
            workspace = workspaces.get(item["id"], {})
            exported.append({
                "added_at": item["created_at"], "video": videos.get(item["video_id"]),
                "watch_position_ms": workspace.get("position_ms"),
                "study_region": ({
                    "transcript_id": workspace["region_transcript_id"],
                    "start_segment_id": workspace["region_start_segment_id"],
                    "end_segment_id": workspace["region_end_segment_id"],
                } if workspace.get("region_transcript_id") else None),
            })
        return exported


class WordImageDataSection:
    name = "word_images"

    def __init__(self, client: Any):
        self.client = client

    def export(self, user_id: UUID) -> list[dict]:
        return select_rows(self.client, "learner_concept_images",
                           "concept_id,image_url,thumbnail_url,title,creator,license,source_url",
                           filters={"user_id": str(user_id)}, order_by=("concept_id",))


class ConceptLabels:
    def __init__(self, client: Any):
        self.client = client

    def labels(self, concept_ids: list[str]) -> dict[str, str]:
        rows = select_rows(self.client, "concepts", "id,canonical_text", filters={},
                           in_filter=("id", concept_ids), order_by=("id",))
        return {row["id"]: row["canonical_text"] for row in rows}

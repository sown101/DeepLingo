from typing import Any
from uuid import UUID

from app.modules.content.domain.region_preparation import RegionAdmission, RegionPreparation
from app.modules.content.domain.work_claims import StaleContentClaim
from app.platform.persistence import IN_CHUNK, V3Repository


def _row(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


class VideoLanguagePreparationRepository(V3Repository):
    table_name = "video_language_preparations"

    def __init__(self, client, *, version, batch_size, limit, window_seconds, base_support):
        super().__init__(client)
        self.version, self.batch_size = version, batch_size
        self.limit, self.window_seconds, self.base_support = limit, window_seconds, base_support

    def admit(self, user_id, library_item_id, *, retry=False):
        return self.client.schema(self.schema).rpc("admit_video_language_preparation", {
            "p_user": str(user_id), "p_library_item": str(library_item_id), "p_version": self.version,
            "p_batch_size": self.batch_size, "p_limit": self.limit, "p_window_seconds": self.window_seconds,
            "p_base_support": self.base_support, "p_retry": retry,
        }).execute().data

    def for_videos(self, user_id, video_ids):
        results = {}
        for start in range(0, len(video_ids), IN_CHUNK):
            rows = self.client.schema(self.schema).rpc("read_video_language_preparations", {
                "p_user": str(user_id), "p_videos": [str(key) for key in video_ids[start:start + IN_CHUNK]],
                "p_version": self.version,
            }).execute().data
            results.update({UUID(row["video_id"]): row for row in rows or []})
        return results


class VideoRegionPreparationRepository(V3Repository):
    """M1 S2 region readiness. Writes happen only in the admission RPC and fenced worker RPCs."""

    table_name = "video_region_preparations"

    def admit(
        self, *, user_id: UUID, library_item_id: UUID, transcript_id: UUID,
        start_segment_id: UUID, end_segment_id: UUID, support_language_code: str,
        preparation_version: str, max_segments: int, limit: int, window_seconds: int,
    ) -> RegionAdmission:
        result = self.client.rpc("admit_region_preparation", {
            "p_user_id": str(user_id),
            "p_library_item_id": str(library_item_id),
            "p_transcript_id": str(transcript_id),
            "p_start_segment_id": str(start_segment_id),
            "p_end_segment_id": str(end_segment_id),
            "p_support_language_code": support_language_code,
            "p_preparation_version": preparation_version,
            "p_max_segments": max_segments,
            "p_limit": limit,
            "p_window_seconds": window_seconds,
        }).execute()
        row = _row(result.data)
        if row is None:
            raise RuntimeError("Region preparation admission returned no row")
        return RegionAdmission.from_row(row)

    def find(
        self, *, transcript_id: UUID, start_segment_id: UUID, end_segment_id: UUID,
        support_language_code: str, preparation_version: str,
    ) -> RegionPreparation | None:
        result = (
            self.table().select("*")
            .eq("transcript_id", str(transcript_id))
            .eq("start_segment_id", str(start_segment_id))
            .eq("end_segment_id", str(end_segment_id))
            .eq("support_language_code", support_language_code)
            .eq("preparation_version", preparation_version)
            .limit(1).execute()
        )
        row = _row(result.data)
        return RegionPreparation(**row) if row else None

    def get_by_id(self, region_preparation_id: UUID) -> RegionPreparation | None:
        result = self.table().select("*").eq("id", str(region_preparation_id)).limit(1).execute()
        row = _row(result.data)
        return RegionPreparation(**row) if row else None

    def list_for_transcript(
        self, *, transcript_id: UUID, support_language_code: str, preparation_version: str,
    ) -> list[RegionPreparation]:
        result = (
            self.table().select("*")
            .eq("transcript_id", str(transcript_id))
            .eq("support_language_code", support_language_code)
            .eq("preparation_version", preparation_version)
            .execute()
        )
        return [RegionPreparation(**row) for row in result.data or []]

    def claim_question_retry(self) -> tuple[RegionPreparation, UUID] | None:
        row = _row(self.client.schema(self.schema).rpc("claim_region_questions_retry", {}).execute().data)
        if row is None:
            return None
        return RegionPreparation(**row), UUID(row["questions_retry_token"])


class RetriedRegionQuestions:
    def __init__(self, client, region_id: UUID, token: UUID):
        self.client = client
        self.region_id = region_id
        self.token = token

    def write(self, *, status: str, questions: list[dict]) -> int:
        self._finish(status, questions, retryable=False)
        return len(questions)

    def defer(self) -> None:
        self._finish("failed", [], retryable=True)

    def _finish(self, status: str, questions: list[dict], *, retryable: bool) -> None:
        saved = self.client.schema("v3").rpc("finish_region_questions_retry", {
            "p_region_id": str(self.region_id), "p_token": str(self.token), "p_status": status,
            "p_questions": questions, "p_retryable": retryable,
        }).execute().data
        if saved is not True:
            raise StaleContentClaim("Region question retry ownership lost")

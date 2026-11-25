from uuid import UUID

from app.modules.content.domain.catalog import VideoTranscript
from app.platform.persistence import IN_CHUNK, MAX_SELECT_ROWS, SelectTooLarge, V3Repository, cached_read, fetch_pages


class VideoTranscriptRepository(V3Repository):
    table_name = "video_transcripts"

    def upsert_track(self, data: dict) -> VideoTranscript:
        result = (
            self.table()
            .upsert(data, on_conflict="video_id,language_code,source,source_generation")
            .execute()
        )
        return VideoTranscript(**result.data[0])

    @cached_read
    def list_for_video(self, video_id: UUID) -> list[VideoTranscript]:
        result = self.table().select("*").eq("video_id", str(video_id)).eq("is_current", True).execute()
        return [VideoTranscript(**row) for row in (result.data or [])]

    def list_for_videos(self, video_ids: list[UUID]) -> list[VideoTranscript]:
        ids = list(dict.fromkeys(map(str, video_ids)))
        rows = []
        for start in range(0, len(ids), IN_CHUNK):
            query = (self.table().select("*").in_("video_id", ids[start:start + IN_CHUNK])
                     .eq("is_current", True).order("id"))
            rows.extend(fetch_pages(query, MAX_SELECT_ROWS + 1 - len(rows)))
            if len(rows) > MAX_SELECT_ROWS:
                raise SelectTooLarge(self.table_name)
        return [VideoTranscript(**row) for row in rows]

    @cached_read
    def get_by_id(self, transcript_id: UUID) -> VideoTranscript | None:
        result = self.table().select("*").eq("id", str(transcript_id)).limit(1).execute()
        rows = result.data or []
        return VideoTranscript(**rows[0]) if rows else None

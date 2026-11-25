from uuid import UUID

from app.modules.content.domain.catalog import MAX_TRANSCRIPT_SEGMENTS, TranscriptSegment
from app.platform.persistence import IN_CHUNK, V3Repository, cached_read, fetch_pages


class TranscriptSegmentRepository(V3Repository):
    table_name = "transcript_segments"

    def upsert_many(self, segments: list[dict]) -> list[TranscriptSegment]:
        if not segments:
            return []
        result = (
            self.table()
            .upsert(segments, on_conflict="transcript_id,sequence_number")
            .execute()
        )
        rows = result.data or []
        return sorted(
            [TranscriptSegment(**row) for row in rows],
            key=lambda item: item.sequence_number,
        )

    @cached_read
    def list_for_transcript(self, transcript_id: UUID) -> list[TranscriptSegment]:
        query = self.table().select("*").eq("transcript_id", str(transcript_id)).order("sequence_number")
        rows = fetch_pages(query, MAX_TRANSCRIPT_SEGMENTS + 1)
        if len(rows) > MAX_TRANSCRIPT_SEGMENTS:
            raise ValueError("Transcript exceeds supported size")
        return [TranscriptSegment(**row) for row in rows]

    def in_sequence_range(self, transcript_id: UUID, first: int, last: int) -> list[TranscriptSegment]:
        rows = (self.table().select("*").eq("transcript_id", str(transcript_id))
                .gte("sequence_number", first).lte("sequence_number", last).order("sequence_number")
                .execute().data or [])
        return [TranscriptSegment(**row) for row in rows]

    @cached_read
    def list_head_for_transcript(self, transcript_id: UUID, *, limit: int) -> list[TranscriptSegment]:
        """The first ``limit`` segments in order, without reading the whole transcript."""
        result = (
            self.table()
            .select("*")
            .eq("transcript_id", str(transcript_id))
            .order("sequence_number")
            .limit(limit)
            .execute()
        )
        return [TranscriptSegment(**row) for row in (result.data or [])]

    def list_by_ids(self, segment_ids: list[UUID]) -> list[TranscriptSegment]:
        ids = list(dict.fromkeys(map(str, segment_ids)))
        rows = []
        for start in range(0, len(ids), IN_CHUNK):
            result = self.table().select("*").in_("id", ids[start:start + IN_CHUNK]).execute()
            rows.extend(TranscriptSegment(**row) for row in result.data or [])
        return rows

    @cached_read
    def get_by_id(self, segment_id: UUID) -> TranscriptSegment | None:
        result = self.table().select("*").eq("id", str(segment_id)).limit(1).execute()
        rows = result.data or []
        return TranscriptSegment(**rows[0]) if rows else None

    @cached_read
    def get_neighbor(
        self,
        *,
        transcript_id: UUID,
        sequence_number: int,
        offset: int,
    ) -> TranscriptSegment | None:
        target_sequence = sequence_number + offset
        if target_sequence < 1:
            return None
        result = (
            self.table()
            .select("*")
            .eq("transcript_id", str(transcript_id))
            .eq("sequence_number", target_sequence)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return TranscriptSegment(**rows[0]) if rows else None

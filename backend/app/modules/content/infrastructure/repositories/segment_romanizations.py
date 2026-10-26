from app.modules.content.domain.catalog import SegmentRomanization
from app.platform.persistence import V3Repository, cached_read


class SegmentRomanizationRepository(V3Repository):
    table_name = "segment_romanizations"

    @cached_read
    def list_for_segment(self, transcript_segment_id) -> list[SegmentRomanization]:
        result = self.table().select("*").eq("transcript_segment_id", str(transcript_segment_id)).execute()
        return [SegmentRomanization(**row) for row in (result.data or [])]

    def upsert_many(self, romanizations: list[dict]) -> list[SegmentRomanization]:
        if not romanizations:
            return []
        result = (
            self.table()
            .upsert(romanizations, on_conflict="transcript_segment_id,romanization_system_id")
            .execute()
        )
        return [SegmentRomanization(**row) for row in (result.data or [])]

from uuid import UUID

from app.modules.content.domain.catalog import SegmentTranslation
from app.platform.persistence import V3Repository, cached_read


class SegmentTranslationRepository(V3Repository):
    table_name = "segment_translations"

    def claim(self, transcript_id: UUID, language_code: str) -> str | None:
        return self.client.schema(self.schema).rpc("claim_segment_translation", {
            "p_transcript_id": str(transcript_id), "p_language_code": language_code,
        }).execute().data

    def release(self, transcript_id: UUID, language_code: str, token: str) -> None:
        self.client.schema(self.schema).rpc("release_segment_translation", {
            "p_transcript_id": str(transcript_id), "p_language_code": language_code, "p_token": token,
        }).execute()

    def store_claimed(self, transcript_id: UUID, language_code: str, token: str, rows: list[dict]) -> int:
        if not rows:
            return 0
        return int(self.client.schema(self.schema).rpc("store_claimed_segment_translations", {
            "p_transcript_id": str(transcript_id), "p_language_code": language_code, "p_token": token, "p_rows": rows,
        }).execute().data or 0)

    @cached_read
    def get_by_segment_language(self, transcript_segment_id, language_code: str) -> SegmentTranslation | None:
        result = (
            self.table()
            .select("*")
            .eq("transcript_segment_id", str(transcript_segment_id))
            .eq("language_code", language_code)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return SegmentTranslation(**rows[0]) if rows else None

    def translated_segment_ids(self, segment_ids: list, language_code: str) -> set:
        """The given segments that already have a translation in this language."""
        found: set = set()
        for start in range(0, len(segment_ids), 100):
            chunk = [str(item) for item in segment_ids[start:start + 100]]
            rows = (self.table().select("transcript_segment_id").eq("language_code", language_code)
                    .in_("transcript_segment_id", chunk).execute().data or [])
            found.update(UUID(row["transcript_segment_id"]) for row in rows)
        return found

    def upsert_many(self, translations: list[dict]) -> list[SegmentTranslation]:
        if not translations:
            return []
        result = (
            self.table()
            .upsert(translations, on_conflict="transcript_segment_id,language_code")
            .execute()
        )
        return [SegmentTranslation(**row) for row in (result.data or [])]

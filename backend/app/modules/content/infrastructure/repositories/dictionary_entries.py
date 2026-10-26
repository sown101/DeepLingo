from postgrest.types import ReturnMethod

from app.modules.content.domain.knowledge import DictionaryEntry
from app.platform.persistence import V3Repository


class DictionaryEntryRepository(V3Repository):
    table_name = "dictionary_entries"

    def get_by_id(self, dictionary_entry_id) -> DictionaryEntry | None:
        result = self.table().select("*").eq("id", str(dictionary_entry_id)).limit(1).execute()
        rows = result.data or []
        return DictionaryEntry(**rows[0]) if rows else None

    def get_by_normalized(
        self,
        *,
        language_code: str,
        normalized_headword: str,
        part_of_speech: str = "",
    ) -> DictionaryEntry | None:
        result = (
            self.table()
            .select("*")
            .eq("language_code", language_code)
            .eq("normalized_headword", normalized_headword)
            .eq("part_of_speech", part_of_speech)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return DictionaryEntry(**rows[0]) if rows else None

    def list_by_headwords(self, *, language_code: str, normalized_headwords: list[str]) -> list[DictionaryEntry]:
        """One round trip for every candidate unit of a word lookup."""
        return [DictionaryEntry(**row) for row in self.list_rows_by_headwords(
            language_code=language_code, normalized_headwords=normalized_headwords)]

    def list_rows_by_headwords(self, *, language_code: str, normalized_headwords: list[str]) -> list[dict]:
        """Full rows for re-upserting enriched metadata (word-level imports, ADR-019)."""
        if not normalized_headwords:
            return []
        result = (
            self.table()
            .select("*")
            .eq("language_code", language_code)
            .eq("part_of_speech", "")
            .in_("normalized_headword", normalized_headwords)
            .limit(len(normalized_headwords))
            .execute()
        )
        return list(result.data or [])

    def upsert_many(self, rows: list[dict]) -> int:
        """Bulk upsert on the reference key; used by dictionary imports (ADR-017)."""
        if not rows:
            return 0
        result = (
            self.table()
            .upsert(rows, on_conflict="language_code,normalized_headword,part_of_speech",
                    returning=ReturnMethod.minimal)
            .execute()
        )
        _ = result
        return len(rows)

    def upsert_by_lookup(self, data: dict) -> DictionaryEntry:
        result = (
            self.table()
            .upsert(data, on_conflict="language_code,normalized_headword,part_of_speech")
            .execute()
        )
        return DictionaryEntry(**result.data[0])

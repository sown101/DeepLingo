"""M1 S7d: dictionary senses in a support language (`dictionary_sense_translations`, global content).

The first stored meaning of a sense and language is kept. Writes come from lookups, dictionary search
and claimed enrichment; the review deck reads them while building a batch.
"""
from __future__ import annotations

from uuid import UUID

from app.platform.persistence import IN_CHUNK, V3Repository, fetch_pages

MAX_MEANING_CHARS = 160


class SenseTranslationRepository(V3Repository):
    table_name = "dictionary_sense_translations"

    def save(self, rows: list[dict]) -> None:
        """Insert-if-missing; never overwrites a stored meaning."""
        clean = [row for row in rows if row.get("meaning") and 0 < len(row["meaning"].strip()) <= MAX_MEANING_CHARS]
        if not clean:
            return
        self.table().upsert(
            [{**row, "dictionary_entry_id": str(row["dictionary_entry_id"]), "meaning": row["meaning"].strip()}
             for row in clean],
            on_conflict="dictionary_entry_id,sense_id,support_language_code", ignore_duplicates=True,
        ).execute()

    def for_senses(self, senses: list[tuple[UUID, str]], *, support_language_code: str) -> dict[tuple[UUID, str], dict]:
        if not senses:
            return {}
        entries = list(dict.fromkeys(str(entry) for entry, _ in senses))
        rows = []
        for start in range(0, len(entries), IN_CHUNK):
            query = (self.table().select("dictionary_entry_id,sense_id,headword,meaning,part_of_speech")
                     .eq("support_language_code", support_language_code)
                     .in_("dictionary_entry_id", entries[start:start + IN_CHUNK])
                     .order("dictionary_entry_id").order("sense_id"))
            rows.extend(fetch_pages(query, 100_000))
        wanted = set(senses)
        return {(UUID(row["dictionary_entry_id"]), row["sense_id"]): row for row in rows
                if (UUID(row["dictionary_entry_id"]), row["sense_id"]) in wanted}

    def sample(self, *, language_code: str, support_language_code: str, limit: int) -> list[dict]:
        return (self.table().select("headword,meaning,part_of_speech")
                .eq("language_code", language_code).eq("support_language_code", support_language_code)
                .order("created_at", desc=True).limit(limit).execute().data or [])

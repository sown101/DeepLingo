from app.modules.content.domain.knowledge import Concept
from app.platform.persistence import IN_CHUNK, V3Repository, cached_read


class ConceptRepository(V3Repository):
    table_name = "concepts"

    @cached_read
    def list_by_ids(self, concept_ids: list) -> list[Concept]:
        ids = list(dict.fromkeys(str(item) for item in concept_ids))
        concepts: list[Concept] = []
        for start in range(0, len(ids), IN_CHUNK):
            rows = self.table().select("*").in_("id", ids[start:start + IN_CHUNK]).execute().data or []
            concepts.extend(Concept(**row) for row in rows)
        return concepts

    @cached_read
    def get_by_id(self, concept_id) -> Concept | None:
        result = self.table().select("*").eq("id", str(concept_id)).limit(1).execute()
        rows = result.data or []
        return Concept(**rows[0]) if rows else None

    def find_by_identity(
        self,
        *,
        language_code: str,
        concept_type: str,
        normalized_text: str,
        sense_key: str,
    ) -> Concept | None:
        result = (
            self.table()
            .select("*")
            .eq("language_code", language_code)
            .eq("type", concept_type)
            .eq("normalized_text", normalized_text)
            .eq("sense_key", sense_key)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Concept(**rows[0]) if rows else None

    def upsert_by_identity(self, data: dict) -> Concept:
        result = (
            self.table()
            .upsert(data, on_conflict="language_code,type,normalized_text,sense_key")
            .execute()
        )
        return Concept(**result.data[0])

    def find_verified_legacy(self, language: str, normalized: str, entry_id, sense_id: str) -> Concept | None:
        rows = (self.table().select("*").eq("language_code", language).eq("normalized_text", normalized)
                .eq("metadata->>dictionary_entry_id", str(entry_id)).eq("metadata->>dictionary_sense_id", sense_id)
                .eq("metadata->>dictionary_sense_verified_from", "legacy_occurrences").limit(2).execute().data or [])
        return Concept(**rows[0]) if len(rows) == 1 else None

    def sample_sense_glosses(self, *, language_code: str, limit: int = 200) -> list[tuple[str, str]]:
        """(normalized_text, sense gloss) of dictionary-sense Concepts, for wrong answer options."""
        rows = (
            self.table().select("normalized_text,metadata").eq("language_code", language_code)
            .in_("type", ["vocabulary", "expression"]).limit(limit).execute().data or []
        )
        return [
            (row["normalized_text"], row["metadata"]["sense_gloss"]) for row in rows
            if isinstance(row.get("metadata"), dict) and isinstance(row["metadata"].get("sense_gloss"), str)
        ]

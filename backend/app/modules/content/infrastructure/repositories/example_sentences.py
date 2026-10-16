"""Example sentences (`example_sentences`, ADR-020): shared content, service-role access only."""
from __future__ import annotations

from uuid import UUID

from app.modules.content.domain.example_sentences import ExampleSentence
from app.platform.persistence import V3Repository

MAX_LISTED = 12


class ExampleSentenceRepository(V3Repository):
    table_name = "example_sentences"

    def list_for_concept(self, concept_id: UUID) -> list[ExampleSentence]:
        rows = (
            self.table().select("*").eq("concept_id", str(concept_id))
            .order("created_at").limit(MAX_LISTED).execute().data or []
        )
        return [ExampleSentence(**row) for row in rows]

    def add(self, sentence: ExampleSentence) -> ExampleSentence:
        """Idempotent: the same sentence of the same kind for a Concept is stored once."""
        data = sentence.model_dump(mode="json", exclude_none=True, exclude={"id", "created_at"})
        self.table().upsert(data, on_conflict="concept_id,source_kind,text_key", ignore_duplicates=True).execute()
        rows = (
            self.table().select("*").eq("concept_id", str(sentence.concept_id))
            .eq("source_kind", sentence.source_kind.value).eq("text_key", sentence.text_key)
            .limit(1).execute().data or []
        )
        return ExampleSentence(**rows[0])

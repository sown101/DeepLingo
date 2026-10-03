from datetime import UTC, datetime
from uuid import UUID

from app.domain.models.knowledge import (
    Concept,
    DictionaryEntry,
    EnrichmentDifficulty,
    LearningObject,
    LearningObjectEnrichmentResult,
)
from app.domain.models.v3 import SegmentTranslation, TranscriptSegment, VideoTranscript
from app.repositories.v3.concept_dictionary_links import ConceptDictionaryLinkRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.dictionary_entries import DictionaryEntryRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.learning_object_enrichment import LearningObjectEnrichmentProvider
from app.services.ai.prompts import LEARNING_OBJECT_ENRICHMENT_PROMPT_VERSION, build_learning_object_enrichment_prompt
from app.services.ai.providers import LLMProviderError


class LearningObjectEnrichmentError(ValueError):
    pass


SUPPORTED_DIFFICULTY_LEVELS = {
    "CEFR": {
        "languages": {"en", "fr", "de", "es", "it", "pt"},
        "levels": {"A1", "A2", "B1", "B2", "C1", "C2"},
    },
    "HSK": {
        "languages": {"zh"},
        "levels": {"HSK1", "HSK2", "HSK3", "HSK4", "HSK5", "HSK6"},
    },
    "JLPT": {
        "languages": {"ja"},
        "levels": {"N5", "N4", "N3", "N2", "N1"},
    },
    "TOPIK": {
        "languages": {"ko"},
        "levels": {"TOPIK1", "TOPIK2", "TOPIK3", "TOPIK4", "TOPIK5", "TOPIK6"},
    },
}


class LearningObjectEnrichmentService:
    def __init__(
        self,
        *,
        learning_objects: LearningObjectRepository,
        concepts: ConceptRepository,
        segments: TranscriptSegmentRepository,
        transcripts: VideoTranscriptRepository,
        translations: SegmentTranslationRepository,
        concept_dictionary_links: ConceptDictionaryLinkRepository,
        dictionary_entries: DictionaryEntryRepository,
        provider: LearningObjectEnrichmentProvider,
    ):
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.segments = segments
        self.transcripts = transcripts
        self.translations = translations
        self.concept_dictionary_links = concept_dictionary_links
        self.dictionary_entries = dictionary_entries
        self.provider = provider

    def enrich(
        self,
        learning_object_id: UUID,
        *,
        target_language_code: str,
        force: bool = False,
    ) -> LearningObjectEnrichmentResult | None:
        target_language_code = target_language_code.strip().casefold()
        learning_object = self.learning_objects.get_by_id(learning_object_id)
        if learning_object is None:
            return None

        concept = self.concepts.get_by_id(learning_object.concept_id)
        if concept is None:
            raise LearningObjectEnrichmentError("Concept not found for LearningObject")
        existing = _existing_enrichment(learning_object, target_language_code, concept)
        if existing and not force:
            return _result_from_existing(learning_object, existing, "reused")

        segment = self.segments.get_by_id(learning_object.transcript_segment_id)
        if segment is None:
            raise LearningObjectEnrichmentError("TranscriptSegment not found for LearningObject")

        transcript = self.transcripts.get_by_id(segment.transcript_id)
        if transcript is None:
            raise LearningObjectEnrichmentError("VideoTranscript not found for LearningObject")

        previous_segment = self.segments.get_neighbor(
            transcript_id=segment.transcript_id,
            sequence_number=segment.sequence_number,
            offset=-1,
        )
        next_segment = self.segments.get_neighbor(
            transcript_id=segment.transcript_id,
            sequence_number=segment.sequence_number,
            offset=1,
        )
        translation = self.translations.get_by_segment_language(
            learning_object.transcript_segment_id,
            target_language_code,
        )
        dictionary_entries = self._dictionary_entries_for_concept(concept.id)

        prompt = build_learning_object_enrichment_prompt(
            source_language=transcript.language_code,
            target_language=target_language_code,
            concept_type=concept.type.value if hasattr(concept.type, "value") else str(concept.type),
            concept_canonical_text=concept.canonical_text,
            concept_sense_key=concept.sense_key,
            evidence_text=learning_object.evidence_text,
            source_segment=segment.text,
            previous_segment=previous_segment.text if previous_segment else None,
            next_segment=next_segment.text if next_segment else None,
            translation=translation.text if translation else None,
            dictionary_reference=_format_dictionary_reference(dictionary_entries),
        )

        try:
            ai_output = self.provider.enrich(prompt)
        except LLMProviderError as exc:
            raise LearningObjectEnrichmentError(str(exc)) from exc

        difficulty = _difficulty_with_authoritative_priority(ai_output.difficulty, concept, transcript.language_code)
        _validate_difficulty(difficulty, transcript.language_code)

        translation_text = translation.text if translation else None
        translation_source = translation.source if translation else None
        enrichment = {
            "concept_id": str(concept.id),
            "concept_sense_key": concept.sense_key,
            "source_language_code": transcript.language_code,
            "target_language_code": target_language_code,
            "contextual_meaning": ai_output.contextual_meaning,
            "explanation": ai_output.explanation,
            "translation": translation_text,
            "translation_source": translation_source,
            "difficulty": difficulty.model_dump(),
            "learning_value": ai_output.learning_value.model_dump(),
            "confidence": ai_output.confidence,
            "provider": self.provider.provider_name,
            "model": self.provider.model_name,
            "prompt_version": LEARNING_OBJECT_ENRICHMENT_PROMPT_VERSION,
            "generated_at": datetime.now(UTC).isoformat(),
            "dictionary_entry_ids": [str(entry.id) for entry in dictionary_entries if entry.id],
        }
        raw_ai_diagnostics = dict(learning_object.raw_ai_diagnostics or {})
        per_language = dict(raw_ai_diagnostics.get("enrichments") or {})
        legacy = raw_ai_diagnostics.get("enrichment")
        if isinstance(legacy, dict) and isinstance(legacy.get("target_language_code"), str):
            per_language.setdefault(legacy["target_language_code"], legacy)
        per_language[target_language_code] = enrichment
        raw_ai_diagnostics["enrichments"] = per_language
        # Retain the last-written legacy field for older internal consumers.
        raw_ai_diagnostics["enrichment"] = enrichment

        updated = self.learning_objects.update_enrichment(
            learning_object.id,
            {
                "difficulty_score": difficulty.score,
                "learning_value_score": ai_output.learning_value.score,
                "ai_confidence": ai_output.confidence,
                "raw_ai_diagnostics": raw_ai_diagnostics,
            },
        )
        if updated is None:
            raise LearningObjectEnrichmentError("LearningObject enrichment update returned no row")
        return _result_from_existing(updated, enrichment, "updated" if force else "created")

    def _dictionary_entries_for_concept(self, concept_id: UUID | None) -> list[DictionaryEntry]:
        if concept_id is None:
            return []
        entries: list[DictionaryEntry] = []
        for link in self.concept_dictionary_links.list_for_concept(concept_id):
            entry = self.dictionary_entries.get_by_id(link.dictionary_entry_id)
            if entry:
                entries.append(entry)
        return entries[:3]


def _existing_enrichment(
    learning_object: LearningObject, target_language_code: str, concept: Concept,
) -> dict | None:
    diagnostics = learning_object.raw_ai_diagnostics or {}
    per_language = diagnostics.get("enrichments")
    enrichment = per_language.get(target_language_code) if isinstance(per_language, dict) else None
    if enrichment is None:
        enrichment = diagnostics.get("enrichment")
    if not isinstance(enrichment, dict):
        return None
    if enrichment.get("target_language_code") != target_language_code:
        return None
    if enrichment.get("concept_id") != str(concept.id) or enrichment.get("concept_sense_key") != concept.sense_key:
        return None
    return enrichment


def _result_from_existing(
    learning_object: LearningObject,
    enrichment: dict,
    status: str,
) -> LearningObjectEnrichmentResult:
    return LearningObjectEnrichmentResult(
        learning_object_id=_require_uuid(learning_object.id, "LearningObject id is missing"),
        concept_id=learning_object.concept_id,
        transcript_segment_id=learning_object.transcript_segment_id,
        source_language_code=enrichment.get("source_language_code") or "",
        target_language_code=enrichment["target_language_code"],
        contextual_meaning=enrichment["contextual_meaning"],
        explanation=enrichment["explanation"],
        translation=enrichment.get("translation"),
        translation_source=enrichment.get("translation_source"),
        difficulty=EnrichmentDifficulty.model_validate(enrichment["difficulty"]),
        learning_value=enrichment["learning_value"],
        confidence=enrichment["confidence"],
        provider=enrichment["provider"],
        model=enrichment["model"],
        prompt_version=enrichment["prompt_version"],
        status=status,
        diagnostics={
            "dictionary_entry_ids": enrichment.get("dictionary_entry_ids", []),
            "generated_at": enrichment.get("generated_at"),
        },
    )


def _require_uuid(value: UUID | None, message: str) -> UUID:
    if value is None:
        raise LearningObjectEnrichmentError(message)
    return value


def _difficulty_with_authoritative_priority(
    ai_difficulty: EnrichmentDifficulty,
    concept: Concept,
    source_language_code: str,
) -> EnrichmentDifficulty:
    if concept.difficulty_score is None and not concept.difficulty_level:
        return ai_difficulty
    framework = _default_framework_for_language(source_language_code)
    if framework is None:
        return ai_difficulty
    level = concept.difficulty_level or ai_difficulty.level
    return EnrichmentDifficulty(
        framework=framework,
        level=level,
        score=concept.difficulty_score if concept.difficulty_score is not None else ai_difficulty.score,
        confidence=1.0 if concept.difficulty_score is not None else ai_difficulty.confidence,
        provenance="concept",
    )


def _default_framework_for_language(language_code: str) -> str | None:
    code = language_code.casefold()
    for framework, config in SUPPORTED_DIFFICULTY_LEVELS.items():
        if code in config["languages"]:
            return framework
    return None


def _validate_difficulty(difficulty: EnrichmentDifficulty, source_language_code: str) -> None:
    framework = difficulty.framework.upper()
    config = SUPPORTED_DIFFICULTY_LEVELS.get(framework)
    if config is None:
        raise LearningObjectEnrichmentError(f"Unsupported difficulty framework: {difficulty.framework}")
    if source_language_code.casefold() not in config["languages"]:
        raise LearningObjectEnrichmentError(
            f"Difficulty framework {framework} is not supported for language {source_language_code}"
        )
    if difficulty.level and difficulty.level.upper() not in config["levels"]:
        raise LearningObjectEnrichmentError(f"Unsupported difficulty level: {difficulty.level}")
    difficulty.framework = framework
    if difficulty.level:
        difficulty.level = difficulty.level.upper()


def _format_dictionary_reference(entries: list[DictionaryEntry]) -> str | None:
    if not entries:
        return None
    lines = []
    for entry in entries:
        definitions = [
            item.get("text") or item.get("definition")
            for item in entry.definitions
            if isinstance(item, dict)
        ]
        lines.append(
            f"- {entry.headword}"
            f"{' (' + entry.part_of_speech + ')' if entry.part_of_speech else ''}: "
            f"{'; '.join(item for item in definitions if item)[:300]}"
        )
    return "\n".join(lines)

import logging
import unicodedata
from uuid import UUID

from pydantic import ValidationError

from app.core.config import settings
from app.domain.models.extraction import (
    Candidate,
    CandidateExtractionResult,
    LLMCandidate,
    LLMCandidateResponse,
)
from app.domain.models.v3 import TranscriptSegment, VideoTranscript
from app.domain.services.occurrence_spans import OccurrenceSpanError, resolve_occurrence_span
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.prompts import CANDIDATE_EXTRACTION_PROMPT_VERSION, build_candidate_extraction_prompt
from app.services.ai.providers import LLMProvider, LLMProviderError

logger = logging.getLogger(__name__)


class CandidateValidationError(ValueError):
    pass


class CandidateExtractionService:
    def __init__(
        self,
        *,
        provider: LLMProvider,
        max_candidates_per_segment: int | None = None,
        max_retries: int | None = None,
        propagate_failures: bool = False,
    ):
        self.provider = provider
        self.max_candidates_per_segment = max_candidates_per_segment or settings.AI_EXTRACTION_MAX_CANDIDATES_PER_SEGMENT
        self.max_retries = max_retries if max_retries is not None else settings.AI_EXTRACTION_MAX_RETRIES
        self.propagate_failures = propagate_failures

    def extract_segment(
        self,
        *,
        segment: TranscriptSegment,
        source_language: str,
        previous_context: str | None = None,
        next_context: str | None = None,
    ) -> CandidateExtractionResult:
        original_text = segment.text
        prompt = build_candidate_extraction_prompt(
            source_language=source_language,
            transcript_text=original_text,
            max_candidates=self.max_candidates_per_segment,
            previous_context=previous_context,
            next_context=next_context,
        )
        errors: list[str] = []
        response = None
        attempts = max(self.max_retries, 0) + 1

        for attempt in range(1, attempts + 1):
            try:
                response = self.provider.generate_structured(prompt)
                break
            except (LLMProviderError, ValidationError) as exc:
                if self.propagate_failures:
                    raise
                errors.append(type(exc).__name__)
                logger.warning(
                    "candidate extraction provider attempt failed segment_id=%s provider=%s attempt=%s",
                    segment.id,
                    self.provider.provider_name,
                    attempt,
                )

        if response is None:
            return self._failure_result(segment.id, errors, attempts)

        try:
            candidates = self._validate_and_normalize(
                response=response,
                source_text=original_text,
                source_segment_id=segment.id,
            )
        except CandidateValidationError as exc:
            if self.propagate_failures:
                raise
            return self._failure_result(segment.id, [*errors, str(exc)], attempts)

        return CandidateExtractionResult(
            source_segment_id=segment.id,
            candidates=candidates,
            model_metadata={
                "provider": self.provider.provider_name,
                "model": self.provider.model_name,
                "prompt_version": CANDIDATE_EXTRACTION_PROMPT_VERSION,
            },
            extraction_metadata={
                "attempts": attempts if errors else 1,
                "max_candidates_per_segment": self.max_candidates_per_segment,
                "candidate_count": len(candidates),
            },
            errors=errors,
        )

    def extract_segments(
        self,
        *,
        segments: list[TranscriptSegment],
        source_language: str,
    ) -> list[CandidateExtractionResult]:
        return [
            self.extract_segment(segment=segment, source_language=source_language)
            for segment in segments
        ]

    def _validate_and_normalize(
        self,
        *,
        response: LLMCandidateResponse,
        source_text: str,
        source_segment_id: UUID,
    ) -> list[Candidate]:
        if len(response.candidates) > self.max_candidates_per_segment:
            raise CandidateValidationError("Candidate count exceeded limit")

        candidates: list[Candidate] = []
        seen: set[tuple[str, str, str, int, int]] = set()
        for item in response.candidates:
            candidate = self._candidate_from_llm(item, source_text, source_segment_id)
            key = (
                candidate.normalized_form.casefold(),
                candidate.candidate_type.value,
                _normalize_sense_gloss(candidate.sense_gloss),
                candidate.evidence_start,
                candidate.evidence_end,
            )
            if key in seen:
                continue
            seen.add(key)
            candidates.append(candidate)
        return candidates

    def _candidate_from_llm(
        self,
        item: LLMCandidate,
        source_text: str,
        source_segment_id: UUID,
    ) -> Candidate:
        surface_form = item.surface_form
        normalized_form = _mechanical_normalize(item.normalized_form)
        sense_gloss = _mechanical_normalize(item.sense_gloss)
        sense_evidence = _mechanical_normalize(item.sense_evidence)
        context = _mechanical_normalize(item.context) if item.context else None

        try:
            evidence_start, evidence_end = resolve_occurrence_span(
                source_text,
                surface_form,
                occurrence_ordinal=item.surface_occurrence_index,
            )
        except OccurrenceSpanError as exc:
            raise CandidateValidationError("Candidate surface form is not uniquely grounded in source segment") from exc
        if not _is_grounded(sense_evidence, source_text) or not _is_grounded(surface_form, sense_evidence):
            raise CandidateValidationError("Candidate sense evidence is not grounded in source segment")

        return Candidate(
            surface_form=surface_form,
            normalized_form=normalized_form,
            sense_gloss=sense_gloss,
            sense_evidence=sense_evidence,
            candidate_type=item.candidate_type,
            evidence_start=evidence_start,
            evidence_end=evidence_end,
            surface_occurrence_index=item.surface_occurrence_index,
            source_segment_id=source_segment_id,
            confidence=item.confidence,
            rationale=_mechanical_normalize(item.rationale) if item.rationale else None,
            context=context,
        )

    def _failure_result(
        self,
        source_segment_id: UUID,
        errors: list[str],
        attempts: int,
    ) -> CandidateExtractionResult:
        return CandidateExtractionResult(
            source_segment_id=source_segment_id,
            candidates=[],
            model_metadata={
                "provider": self.provider.provider_name,
                "model": self.provider.model_name,
                "prompt_version": CANDIDATE_EXTRACTION_PROMPT_VERSION,
            },
            extraction_metadata={
                "attempts": attempts,
                "max_candidates_per_segment": self.max_candidates_per_segment,
                "candidate_count": 0,
                "failed_closed": True,
            },
            errors=errors or ["candidate extraction failed"],
        )


class V3CandidateExtractionService:
    def __init__(
        self,
        *,
        segments: TranscriptSegmentRepository,
        transcripts: VideoTranscriptRepository,
        extraction: CandidateExtractionService,
    ):
        self.segments = segments
        self.transcripts = transcripts
        self.extraction = extraction

    def extract_by_segment_id(
        self,
        transcript_segment_id: UUID,
        previous_context: str | None = None,
        next_context: str | None = None,
    ) -> CandidateExtractionResult | None:
        segment = self.segments.get_by_id(transcript_segment_id)
        if segment is None:
            return None
        transcript = self.transcripts.get_by_id(segment.transcript_id)
        source_language = transcript.language_code if transcript else "en"
        return self.extraction.extract_segment(
            segment=segment,
            source_language=source_language,
            previous_context=previous_context,
            next_context=next_context,
        )


def _mechanical_normalize(value: str) -> str:
    text = unicodedata.normalize("NFC", value or "")
    text = " ".join(text.strip().strip("\"'“”‘’").split())
    if not text:
        raise CandidateValidationError("Candidate text is empty after normalization")
    return text


def _normalize_for_grounding(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value or "").casefold().split())


def _normalize_sense_gloss(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value or "").strip().casefold().split())


def _is_grounded(surface_form: str, source_text: str) -> bool:
    return _normalize_for_grounding(surface_form) in _normalize_for_grounding(source_text)

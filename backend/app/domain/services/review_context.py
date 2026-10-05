from datetime import UTC, datetime
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.domain.models.knowledge import Concept, LearningObject
from app.domain.models.review import (
    ReviewContext,
    ReviewContextResolutionReason,
    ReviewContextResolutionResult,
    ReviewContextResolutionStatus,
    ReviewMode,
    ReviewSelectionRequest,
    SelectedReviewCandidate,
)
from app.domain.models.v3 import SegmentRomanization, SegmentTranslation, TranscriptSegment, VideoTranscript
from app.domain.services.audio_context import resolve_source_audio_context
from app.domain.services.review_selection import REVIEW_SELECTION_POLICY_VERSION, ReviewSelectionError, ReviewSelectionService
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.segment_romanizations import SegmentRomanizationRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.videos import VideoRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository


REVIEW_CONTEXT_RESOLUTION_VERSION = "review-context-resolution-v1"
RESOLVABLE_REVIEW_MODES = {
    ReviewMode.CONCEPT_TO_MEANING,
    ReviewMode.MEANING_TO_CONCEPT,
    ReviewMode.TEXT_TO_MEANING,
    ReviewMode.PRODUCTION_PROMPT,
}
VALID_LEARNING_OBJECT_STATUSES = {"candidate", "verified", "needs_review"}
LEARNING_OBJECT_STATUS_RANK = {
    "verified": 0,
    "candidate": 1,
    "needs_review": 2,
}


class ReviewContextResolutionError(ValueError):
    pass


class ReviewContextResolver:
    def __init__(
        self,
        *,
        selection: ReviewSelectionService,
        concepts: ConceptRepository,
        learning_objects: LearningObjectRepository,
        transcript_segments: TranscriptSegmentRepository,
        transcripts: VideoTranscriptRepository,
        videos: VideoRepository | None = None,
        translations: SegmentTranslationRepository | None = None,
        romanizations: SegmentRomanizationRepository | None = None,
        now: datetime | None = None,
    ):
        self.selection = selection
        self.concepts = concepts
        self.learning_objects = learning_objects
        self.transcript_segments = transcript_segments
        self.transcripts = transcripts
        self.videos = videos
        self.translations = translations
        self.romanizations = romanizations
        self.now = now

    def resolve_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
        now: datetime | None = None,
    ) -> ReviewContextResolutionResult:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        try:
            selection = self.selection.select_for_user(
                current_user,
                ReviewSelectionRequest(),
                now=trusted_now,
            )
        except ReviewSelectionError as exc:
            raise ReviewContextResolutionError(str(exc)) from exc
        selected = next(
            (
                item
                for item in selection.selected
                if item.concept_id == concept_id and item.review_mode == review_mode
            ),
            None,
        )
        if selected is None:
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_SELECTED_CANDIDATE,
                generated_at=trusted_now,
                metadata={
                    "selection_policy_version": selection.selection_policy_version,
                    "selected_count": selection.count,
                },
            )
        return self.resolve_selected(current_user, selected, generated_at=trusted_now)

    def resolve_selected(
        self,
        current_user: CurrentUser,
        selected: SelectedReviewCandidate,
        *,
        generated_at: datetime | None = None,
    ) -> ReviewContextResolutionResult:
        trusted_now = _aware_utc(generated_at or self.now or datetime.now(UTC), field_name="generated_at")
        if not _candidate_belongs_to_user(current_user, selected):
            raise ReviewContextResolutionError("SelectedReviewCandidate not found for current user")
        if not isinstance(selected.review_mode, ReviewMode):
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.UNSUPPORTED_REVIEW_MODE,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if selected.review_mode not in RESOLVABLE_REVIEW_MODES and selected.review_mode != ReviewMode.AUDIO_TO_TEXT:
            return _unresolved(
                ReviewContextResolutionStatus.UNSUPPORTED,
                ReviewContextResolutionReason.UNSUPPORTED_REVIEW_MODE,
                selected_candidate=selected,
                generated_at=trusted_now,
            )

        concept = self.concepts.get_by_id(selected.concept_id)
        if concept is None:
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_CONCEPT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if concept.id is None or concept.id != selected.concept_id or not _clean_text(concept.language_code):
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.INVALID_LANGUAGE,
                selected_candidate=selected,
                generated_at=trusted_now,
            )

        learning_object_rows = self.learning_objects.list_for_concept(selected.concept_id)
        if not learning_object_rows:
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_LEARNING_OBJECT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        learning_object = self._choose_learning_object(concept, selected, learning_object_rows)
        if learning_object is None:
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.INCOMPATIBLE_LEARNING_OBJECT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if not _learning_object_matches(learning_object, selected):
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.INCOMPATIBLE_LEARNING_OBJECT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )

        segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
        if segment is None:
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_SOURCE_SEGMENT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if not _clean_text(segment.text):
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_SOURCE_TEXT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        transcript = self.transcripts.get_by_id(segment.transcript_id)
        if transcript is None:
            return _unresolved(
                ReviewContextResolutionStatus.UNAVAILABLE,
                ReviewContextResolutionReason.MISSING_TRANSCRIPT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if not _language_matches(concept=concept, transcript=transcript):
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.INVALID_LANGUAGE,
                selected_candidate=selected,
                generated_at=trusted_now,
            )
        if not _source_matches(learning_object=learning_object, segment=segment, transcript=transcript):
            return _unresolved(
                ReviewContextResolutionStatus.INVALID,
                ReviewContextResolutionReason.INCOMPATIBLE_LEARNING_OBJECT,
                selected_candidate=selected,
                generated_at=trusted_now,
            )

        video = self.videos.get_by_id(learning_object.video_id) if self.videos is not None else None
        audio_context = resolve_source_audio_context(
            learning_object=learning_object,
            segment=segment,
            transcript=transcript,
            video=video,
        )
        if selected.review_mode == ReviewMode.AUDIO_TO_TEXT and (audio_context is None or not audio_context.is_available):
            return _unresolved(
                ReviewContextResolutionStatus.UNSUPPORTED,
                ReviewContextResolutionReason.MISSING_REQUIRED_AUDIO,
                selected_candidate=selected,
                generated_at=trusted_now,
                metadata={
                    "audio": "trusted_audio_context_unavailable",
                    "audio_reason": audio_context.reason if audio_context else "missing_audio_context",
                },
            )

        translation = self._translation(segment.id, concept.language_code)
        romanizations = self._romanizations(segment.id)
        context = ReviewContext(
            concept_id=concept.id,
            review_mode=selected.review_mode,
            learning_object_id=learning_object.id,
            transcript_segment_id=segment.id,
            source_text=segment.text,
            language_code=_normalize_language(concept.language_code),
            translation=translation.text if translation is not None else None,
            translation_language_code=translation.language_code if translation is not None else None,
            romanizations=[
                {
                    "romanization_system_id": str(item.romanization_system_id),
                    "text": item.text,
                    "source": item.source,
                    "confidence": item.confidence,
                }
                for item in romanizations
            ],
            evidence_text=learning_object.evidence_text,
            previous_context=learning_object.previous_context,
            next_context=learning_object.next_context,
            start_ms=learning_object.start_ms,
            end_ms=learning_object.end_ms,
            audio_context=audio_context,
            metadata={
                "resolution_version": REVIEW_CONTEXT_RESOLUTION_VERSION,
                "selection_policy_version": REVIEW_SELECTION_POLICY_VERSION,
                "learning_object_resolution_policy": "status_learning_value_ai_confidence_difficulty_occurrence_segment_id_object_id",
                "translation": "trusted_optional" if translation is not None else "unavailable_optional",
                "romanization": "trusted_optional" if romanizations else "unavailable_optional",
                "audio_context": audio_context.availability.value if audio_context else "unavailable",
                "activity_generation": "not_performed",
                "session_materialization": "not_performed",
            },
        )
        return ReviewContextResolutionResult(
            status=ReviewContextResolutionStatus.RESOLVED,
            context=context,
            selected_candidate=selected,
            generated_at=trusted_now,
            metadata={
                "round": "5G-10E-1",
                "resolution_version": REVIEW_CONTEXT_RESOLUTION_VERSION,
                "persistence": "not_applied",
                "reviewed": False,
            },
        )

    def _choose_learning_object(
        self,
        concept: Concept,
        selected: SelectedReviewCandidate,
        learning_object_rows: list[LearningObject],
    ) -> LearningObject | None:
        rows = [
            row
            for row in learning_object_rows
            if _candidate_learning_object(row, concept, selected)
        ]
        if not rows:
            return None
        return sorted(rows, key=_learning_object_sort_key)[0]

    def _translation(self, segment_id: UUID, language_code: str) -> SegmentTranslation | None:
        if self.translations is None:
            return None
        return self.translations.get_by_segment_language(segment_id, _normalize_language(language_code))

    def _romanizations(self, segment_id: UUID) -> list[SegmentRomanization]:
        if self.romanizations is None:
            return []
        return sorted(
            self.romanizations.list_for_segment(segment_id),
            key=lambda item: (str(item.romanization_system_id), item.text),
        )


def _candidate_learning_object(
    learning_object: LearningObject,
    concept: Concept,
    selected: SelectedReviewCandidate,
) -> bool:
    if not _learning_object_matches(learning_object, selected):
        return False
    if learning_object.extraction_status not in VALID_LEARNING_OBJECT_STATUSES:
        return False
    if not _clean_text(learning_object.evidence_text):
        return False
    if learning_object.start_ms is None or learning_object.end_ms is None:
        return False
    if learning_object.start_ms < 0 or learning_object.end_ms <= learning_object.start_ms:
        return False
    if not _clean_text(concept.language_code):
        return False
    return True


def _learning_object_matches(learning_object: LearningObject, selected: SelectedReviewCandidate) -> bool:
    return learning_object.id is not None and learning_object.concept_id == selected.concept_id


def _learning_object_sort_key(learning_object: LearningObject) -> tuple:
    return (
        LEARNING_OBJECT_STATUS_RANK.get(learning_object.extraction_status, 99),
        _descending_optional(learning_object.learning_value_score),
        _descending_optional(learning_object.ai_confidence),
        _descending_optional(learning_object.difficulty_score),
        learning_object.occurrence_index,
        str(learning_object.transcript_segment_id),
        str(learning_object.id),
    )


def _source_matches(
    *,
    learning_object: LearningObject,
    segment: TranscriptSegment,
    transcript: VideoTranscript,
) -> bool:
    return (
        segment.id == learning_object.transcript_segment_id
        and transcript.id == segment.transcript_id
        and transcript.video_id == learning_object.video_id
    )


def _language_matches(*, concept: Concept, transcript: VideoTranscript) -> bool:
    return _normalize_language(concept.language_code) == _normalize_language(transcript.language_code)


def _candidate_belongs_to_user(current_user: CurrentUser, selected: SelectedReviewCandidate) -> bool:
    return selected.candidate_id.startswith(f"{current_user.id}:")


def _unresolved(
    status: ReviewContextResolutionStatus,
    reason: ReviewContextResolutionReason,
    *,
    selected_candidate: SelectedReviewCandidate | None = None,
    generated_at: datetime,
    metadata: dict | None = None,
) -> ReviewContextResolutionResult:
    return ReviewContextResolutionResult(
        status=status,
        context=None,
        selected_candidate=selected_candidate,
        reason=reason,
        generated_at=generated_at,
        metadata={
            "round": "5G-10E-1",
            "resolution_version": REVIEW_CONTEXT_RESOLUTION_VERSION,
            "persistence": "not_applied",
            "activity_generation": "not_performed",
            **(metadata or {}),
        },
    )


def _descending_optional(value: float | None) -> float:
    return -float(value) if value is not None else 1


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ReviewContextResolutionError(f"{field_name} must be a datetime")
    if value.tzinfo is None:
        raise ReviewContextResolutionError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _clean_text(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.strip().split())
    return text or None


def _normalize_language(value: str) -> str:
    return (value or "").strip().casefold()

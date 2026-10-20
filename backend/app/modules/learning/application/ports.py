"""Ports the learning module consumes (ADR-015).

Each Protocol lists only the methods learning calls. bootstrap wiring passes the
concrete repositories, which satisfy them structurally. Speaking-specific ports
live in speaking_ports.py.
"""
from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.modules.content.contracts import (
    Concept,
    DictionaryEntry,
    ExampleSentence,
    Language,
    LearningObject,
    SegmentRomanization,
    SegmentTranslation,
    TranscriptSegment,
    Video,
    VideoTranscript,
)
from app.modules.learner.contracts import ConceptMastery, LearnerSkillState, UserLanguagePreference
from app.modules.learning.domain.session import LearningSession, SessionActivity


# --- Learning-owned persistence ------------------------------------------------

class ActivityMaterializationPort(Protocol):
    """Persistence capability consumed by synchronous activity materialization."""

    def materialize_if_absent(
        self, *, user_id: UUID, activity_id: UUID,
        prompt_payload: dict, expected_response_payload: dict | None,
    ) -> tuple[SessionActivity | None, bool]:
        """Return the durable winner and whether this call installed it."""
        ...


class LearningSessionReader(Protocol):
    def get_for_user(self, *, session_id: UUID, user_id: UUID) -> LearningSession | None: ...


class SessionActivityReader(Protocol):
    def get_by_id(self, activity_id: UUID) -> SessionActivity | None: ...


# --- Content reads ------------------------------------------------------------

class ConceptReader(Protocol):
    def get_by_id(self, concept_id) -> Concept | None: ...

    def list_by_ids(self, concept_ids: list) -> list[Concept]: ...


class LearningObjectReader(Protocol):
    def get_by_id(self, learning_object_id: UUID) -> LearningObject | None: ...


class TranscriptSegmentReader(Protocol):
    def get_by_id(self, segment_id: UUID) -> TranscriptSegment | None: ...


class VideoTranscriptReader(Protocol):
    def get_by_id(self, transcript_id: UUID) -> VideoTranscript | None: ...


class VideoReader(Protocol):
    def get_by_id(self, video_id: UUID) -> Video | None: ...


class SegmentTranslationReader(Protocol):
    def get_by_segment_language(self, transcript_segment_id, language_code: str) -> SegmentTranslation | None: ...


class SegmentRomanizationReader(Protocol):
    def list_for_segment(self, transcript_segment_id) -> list[SegmentRomanization]: ...


class LanguageReader(Protocol):
    def get_active(self, code: str) -> Language | None: ...


# --- Learner reads ------------------------------------------------------------

class LanguagePreferenceReader(Protocol):
    def list_for_user(self, user_id: UUID) -> list[UserLanguagePreference]: ...

    def get_by_language_for_user(self, *, user_id: UUID, language_code: str) -> UserLanguagePreference | None: ...


class ConceptMasteryReader(Protocol):
    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None: ...

    def list_for_user_concepts(self, *, user_id: UUID, concept_ids: list[UUID]) -> list[ConceptMastery]: ...


class SkillStateReader(Protocol):
    def list_for_user(self, user_id: UUID, language_code: str | None = None) -> list[LearnerSkillState]: ...


class ConceptMarksReader(Protocol):
    """ADR-020: the learner's saved or known Concepts among the given ones."""

    def concept_ids_for(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]: ...


class SavedConceptLister(ConceptMarksReader, Protocol):
    """ADR-020: the learner's saved Concepts, newest first (rows carry `concept_id`)."""

    def list_for_user(self, user_id: UUID) -> list[dict]: ...


class ExampleSentenceReader(Protocol):
    def list_for_concept(self, concept_id: UUID) -> list[ExampleSentence]: ...


class DictionaryEntryReader(Protocol):
    def get_by_id(self, dictionary_entry_id: UUID) -> DictionaryEntry | None: ...


class SenseGlossSource(Protocol):
    """Meanings of other words in the language, used only as wrong answer options."""

    def sample_sense_glosses(self, *, language_code: str, limit: int = 200) -> list[tuple[str, str]]: ...


# --- Assessment-owned data ---------------------------------------------------

class AppliedAnswerReader(Protocol):
    """Which of these activities already hold an applied Assessment of the learner's answer."""

    def applied_activity_ids(self, *, user_id: UUID, activity_ids: list[UUID]) -> set[UUID]: ...

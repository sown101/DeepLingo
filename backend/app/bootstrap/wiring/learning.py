"""Learning module object graph and FastAPI dependency providers.

Routers import these factories; they must not construct object graphs or import
factories from another router. Tests override these exact function objects via
``app.dependency_overrides``, so routers must reference them, never wrap them.
"""
from fastapi import Depends, HTTPException, status

from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.modules.learning.application.generation import (
    AIActivityGenerator,
    ActivityGenerationService,
)
from app.modules.learning.domain.activity_builders import (
    CompositeActivityGenerator,
    DeterministicActivityGenerator,
)
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.application.persistence import ActivityPersistenceService
from app.modules.learning.application.validation import ActivityValidationService
from app.modules.learning.application.planner import PlannerService
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.languages import LanguageRepository
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository
from app.modules.content.infrastructure.repositories.learning_objects import (
    LearningObjectRepository,
)
from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
from app.modules.content.infrastructure.repositories.segment_romanizations import (
    SegmentRomanizationRepository,
)
from app.modules.content.infrastructure.repositories.segment_translations import (
    SegmentTranslationRepository,
)
from app.modules.content.infrastructure.repositories.transcript_segments import (
    TranscriptSegmentRepository,
)
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.modules.content.infrastructure.repositories.videos import VideoRepository
from app.modules.content.infrastructure.repositories.video_transcripts import (
    VideoTranscriptRepository,
)
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.modules.assessment.infrastructure.assessment_applications import AssessmentApplicationRepository
from app.modules.assessment.infrastructure.assessments import AssessmentRepository
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.learning.application.video_learning import VideoLearningSessionService
from app.modules.content.infrastructure.repositories.saved_concepts import SavedConceptRepository
from app.modules.learner.infrastructure.known_concepts import KnownConceptRepository
from app.modules.content.infrastructure.repositories.learner_videos import LearnerVideoRepository



def get_planner_service() -> PlannerService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return PlannerService(
        languages=LanguageRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        concept_mastery=ConceptMasteryRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
    )


def get_activity_generation_service() -> ActivityGenerationService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ActivityGenerationService(
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        videos=VideoRepository(supabase_service),
        translations=SegmentTranslationRepository(supabase_service),
        romanizations=SegmentRomanizationRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        generator=CompositeActivityGenerator(
            deterministic=DeterministicActivityGenerator(),
            ai=AIActivityGenerator(
                provider=OpenAICompatibleLLMProvider(
                    model_name=settings.AI_ACTIVITY_GENERATION_MODEL or None,
                ),
                max_retries=settings.AI_ACTIVITY_GENERATION_MAX_RETRIES,
            ),
        ),
    )


def get_activity_validation_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ActivityValidationService:
    return ActivityValidationService(generation_service=generation_service)


def get_activity_persistence_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ActivityPersistenceService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return ActivityPersistenceService(
        generation_service=generation_service,
        activities=SessionActivityRepository(supabase_service),
    )


def get_activity_execution_service(
    generation_service: ActivityGenerationService = Depends(get_activity_generation_service),
) -> ExecutionDeliveryService:
    return ExecutionDeliveryService(generation_service=generation_service)


def get_video_learning_service(
    planner: PlannerService = Depends(get_planner_service),
    generation: ActivityGenerationService = Depends(get_activity_generation_service),
    validation: ActivityValidationService = Depends(get_activity_validation_service),
    persistence: ActivityPersistenceService = Depends(get_activity_persistence_service),
    execution: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> VideoLearningSessionService:
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Practice service is unavailable")
    return VideoLearningSessionService(
        library=LearnerVideoRepository(supabase_service), videos=VideoRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        segments=TranscriptSegmentRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        preferences=UserLanguagePreferenceRepository(supabase_service),
        planner=planner, sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        generation=generation, validation=validation, persistence=persistence,
        execution=execution, attempts=AttemptRepository(supabase_service),
        assessments=AssessmentRepository(supabase_service),
        assessment_applications=AssessmentApplicationRepository(supabase_service),
        saved_concepts=SavedConceptRepository(supabase_service),
        known_concepts=KnownConceptRepository(supabase_service),
    )


class _OwnedOccurrences:
    """M1 S7b: one trusted occurrence per word in the learner's own Library videos (Quick review).

    Only videos in this learner's Library, only the current original transcript, and only an
    occurrence whose exact span still matches its sentence. Earliest occurrence in the video first.
    """

    def __init__(self, *, library, videos, transcripts, objects, segments):
        self.library = library
        self.videos = videos
        self.transcripts = transcripts
        self.objects = objects
        self.segments = segments

    def sentences_for(self, user_id, concept_ids, *, support_language_code=None):
        from app.modules.content.application.preparation import is_trusted_occurrence
        from app.modules.learning.application.quick_review import OccurrenceSentence
        wanted = set(concept_ids)
        if not wanted:
            return {}
        items = {}
        for association in self.library.list_for_user(user_id, limit=100):
            items.setdefault(association.video_id, association.id)
        video_ids = list(items)
        rows = sorted((row for row in self.objects.list_for_videos(video_ids) if row.concept_id in wanted),
                      key=lambda row: (str(row.video_id), row.start_ms or 0, row.start_codepoint or 0))
        tracks: dict = {}
        found: dict = {}
        for row in rows:
            if row.concept_id in found:
                continue
            if row.video_id not in tracks:
                video = self.videos.get_by_id(row.video_id)
                tracks[row.video_id] = next(
                    (track.id for track in self.transcripts.list_for_video(row.video_id)
                     if video is not None and track.is_original
                     and track.language_code == video.original_language_code), None)
            track_id = tracks[row.video_id]
            if track_id is None or not is_trusted_occurrence(row, video_id=row.video_id, transcript_id=track_id,
                                                              segments=self.segments):
                continue
            segment = self.segments.get_by_id(row.transcript_segment_id)
            meaning, pos = _sense_meaning(row.raw_ai_diagnostics, support_language_code)
            found[row.concept_id] = OccurrenceSentence(
                learning_object_id=row.id, transcript_segment_id=segment.id, sentence=segment.text,
                target_form=row.evidence_text, library_item_id=items.get(row.video_id),
                start_ms=segment.start_ms, meaning=meaning, part_of_speech=pos,
            )
        return found


def _sense_meaning(diagnostics, support_language_code):
    """M1 S7d: the occurrence's meaning in the support language, only when it was translated from a
    dictionary sense (never an unverified model meaning)."""
    enrichment = ((diagnostics or {}).get("enrichments") or {}).get(support_language_code or "")
    if not isinstance(enrichment, dict) or enrichment.get("meaning_provenance") != "translated_from_sense":
        return None, None
    meaning = " ".join(str(enrichment.get("contextual_meaning") or "").split())
    sense = enrichment.get("dictionary_sense") if isinstance(enrichment.get("dictionary_sense"), dict) else {}
    return (meaning or None), sense.get("pos")


class _SupportMeanings:
    """M1 S7d: stored dictionary-sense translations for Quick review (content data, read only)."""

    def __init__(self, translations):
        self.translations = translations

    def for_senses(self, senses, *, support_language_code):
        from app.modules.learning.application.quick_review import SupportMeaning
        return {key: SupportMeaning(headword=row["headword"], meaning=row["meaning"],
                                    part_of_speech=row.get("part_of_speech"))
                for key, row in self.translations.for_senses(senses, support_language_code=support_language_code).items()}

    def sample(self, *, language_code, support_language_code, limit):
        from app.modules.learning.application.quick_review import SupportMeaning
        return [SupportMeaning(headword=row["headword"], meaning=row["meaning"], part_of_speech=row.get("part_of_speech"))
                for row in self.translations.sample(language_code=language_code,
                                                    support_language_code=support_language_code, limit=limit)]


class _RecognitionSchedule:
    """M1 S5: read-only concept_to_meaning ReviewStates for Quick review (review module data)."""

    def __init__(self, states):
        self.states = states

    def due_cards(self, user_id, *, now, limit):
        from app.modules.learning.application.quick_review import DueReviewCard
        from app.modules.review.domain.models import ReviewMode
        rows = self.states.list_due_for_user(user_id=user_id, due_at=now, limit=limit)
        return [DueReviewCard(review_state_id=row.id, concept_id=row.concept_id, version=row.version)
                for row in rows if row.review_mode == ReviewMode.CONCEPT_TO_MEANING and row.id is not None]

    def scheduled_concept_ids(self, user_id, concept_ids):
        return {row.concept_id for row in self.states.list_for_user_concepts(user_id=user_id, concept_ids=concept_ids)}


def get_quick_review_service():
    """M1 S5: a ready-made batch of deterministic meaning questions (policy quick_review_v1)."""
    from app.modules.content.infrastructure.repositories.example_sentences import ExampleSentenceRepository
    from app.modules.content.infrastructure.repositories.looked_up_concepts import LookedUpConceptRepository
    from app.modules.content.infrastructure.repositories.sense_translations import SenseTranslationRepository
    from app.modules.learning.application.quick_review import QuickReviewService
    from app.modules.learning.infrastructure.quick_review_skips import QuickReviewSkipRepository
    from app.modules.review.infrastructure.review_states import ReviewStateRepository
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Practice service is unavailable")
    concepts = ConceptRepository(supabase_service)
    return QuickReviewService(
        profiles=UserLanguagePreferenceRepository(supabase_service),
        schedule=_RecognitionSchedule(ReviewStateRepository(supabase_service)),
        saved=SavedConceptRepository(supabase_service), known=KnownConceptRepository(supabase_service),
        concepts=concepts, examples=ExampleSentenceRepository(supabase_service), glosses=concepts,
        sessions=LearningSessionRepository(supabase_service), activities=SessionActivityRepository(supabase_service),
        occurrences=_OwnedOccurrences(
            library=LearnerVideoRepository(supabase_service), videos=VideoRepository(supabase_service),
            transcripts=VideoTranscriptRepository(supabase_service),
            objects=LearningObjectRepository(supabase_service), segments=TranscriptSegmentRepository(supabase_service),
        ),
        meanings=_SupportMeanings(SenseTranslationRepository(supabase_service)),
        looked_up=LookedUpConceptRepository(supabase_service),
        skips=QuickReviewSkipRepository(supabase_service),
    )


def get_example_practice_service():
    """ADR-020 section 7: practise a saved word from an example sentence."""
    from app.modules.content.infrastructure.repositories.dictionary_entries import DictionaryEntryRepository
    from app.modules.content.infrastructure.repositories.example_sentences import ExampleSentenceRepository
    from app.modules.learning.application.example_practice import ExamplePracticeService
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Practice service is unavailable")
    concepts = ConceptRepository(supabase_service)
    return ExamplePracticeService(
        saved=SavedConceptRepository(supabase_service), known=KnownConceptRepository(supabase_service),
        concepts=concepts, examples=ExampleSentenceRepository(supabase_service),
        dictionary=DictionaryEntryRepository(supabase_service), glosses=concepts,
        preferences=UserLanguagePreferenceRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service), activities=SessionActivityRepository(supabase_service),
    )

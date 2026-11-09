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
from app.modules.learning.application.activity_context import ActivityContextService
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.application.persistence import ActivityPersistenceService
from app.modules.learning.application.validation import ActivityValidationService
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.languages import LanguageRepository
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
from app.platform.llm.lazy import LazyLLMProvider
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.learning.application.video_learning import VideoLearningSessionService
from app.modules.content.infrastructure.repositories.learner_videos import LearnerVideoRepository
from app.modules.content.infrastructure.repositories.saved_concepts import SavedConceptRepository
from app.modules.learner.infrastructure.known_concepts import KnownConceptRepository



def _context_readers() -> dict:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return dict(
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        videos=VideoRepository(supabase_service),
        translations=SegmentTranslationRepository(supabase_service),
        romanizations=SegmentRomanizationRepository(supabase_service),
    )


def get_activity_generation_service() -> ActivityGenerationService:
    """Practice generation; the model provider is built only when an activity needs the model."""
    return ActivityGenerationService(
        **_context_readers(),
        generator=CompositeActivityGenerator(
            deterministic=DeterministicActivityGenerator(),
            ai=AIActivityGenerator(
                provider=LazyLLMProvider(lambda: OpenAICompatibleLLMProvider(
                    model_name=settings.AI_ACTIVITY_GENERATION_MODEL or None,
                ), provider_name=OpenAICompatibleLLMProvider.provider_name),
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


def get_activity_execution_service() -> ExecutionDeliveryService:
    """Delivers stored activities only: no generator and no model provider."""
    return ExecutionDeliveryService(context=ActivityContextService(**_context_readers()))


def get_video_learning_service(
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
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        generation=generation, validation=validation, persistence=persistence,
        execution=execution, answered=AttemptRepository(supabase_service),
    )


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
    """Read-only states in one mode; defaults to concept_to_meaning for existing callers."""

    def __init__(self, states, *, review_mode=None):
        from app.modules.review.domain.models import ReviewMode
        self.states = states
        self.review_mode = review_mode or ReviewMode.CONCEPT_TO_MEANING

    def due_cards(self, user_id, *, now, limit, concept_ids=None):
        from app.modules.learning.application.quick_review import DueReviewCard
        rows = self.states.list_due_for_user(user_id=user_id, due_at=now, limit=limit,
                                             review_mode=self.review_mode,
                                             **({"concept_ids": concept_ids} if concept_ids is not None else {}))
        return [DueReviewCard(review_state_id=row.id, concept_id=row.concept_id, version=row.version)
                for row in rows if row.id is not None]

    def scheduled_concept_ids(self, user_id, concept_ids):
        return {row.concept_id for row in self.states.list_for_user_concepts(
            user_id=user_id, concept_ids=concept_ids, review_mode=self.review_mode)}


class _ClozeExamples:
    """Built only when a sentence must be written, so an ordinary batch creates no AI client."""

    def write(self, user, concept_id):
        from app.bootstrap.wiring.content import get_example_sentence_service
        get_example_sentence_service().ensure_fill_in_sentence(user, concept_id)


class _ActiveTargets:
    """Intentional saves, including legacy backlog rows, newest first."""

    def __init__(self, targets):
        self.targets = targets

    def list_for_user(self, user_id):
        rows = self.targets.list_for_user(user_id)
        return sorted((row for row in rows if row.get("explicit") is True and row.get("status") != "suspended"),
                      key=lambda row: str(row.get("created_at") or ""), reverse=True)


class _ReviewNotebooks:
    """Resolve membership only after checking the notebook's owner and learning language."""

    def __init__(self, groups, items, targets):
        self.groups, self.items, self.targets = groups, items, targets

    def concept_ids_for(self, user_id, group_id, *, language_code):
        from uuid import UUID
        group = self.groups.get(user_id, group_id)
        if group is None or group["language_code"] != language_code:
            return None
        saved_ids = {str(value) for value in self.items.saved_ids(group_id)}
        if not saved_ids:
            return set()
        return {UUID(str(row["concept_id"])) for row in self.targets.list_for_user(user_id)
                if str(row.get("id")) in saved_ids}


def get_quick_review_service():
    """M1 S5: a ready-made batch of deterministic meaning questions (policy quick_review_v1), served
    without generation or a model."""
    from app.modules.content.application.library_occurrences import LibraryOccurrenceService
    from app.modules.content.infrastructure.repositories.example_sentences import ExampleSentenceRepository
    from app.modules.content.infrastructure.repositories.sense_translations import SenseTranslationRepository
    from app.modules.learning.application.quick_review import QuickReviewService
    from app.modules.learning.infrastructure.quick_review_skips import QuickReviewSkipRepository
    from app.modules.learner.infrastructure.word_groups import WordGroupItemRepository, WordGroupRepository
    from app.modules.review.infrastructure.review_states import ReviewStateRepository
    from app.modules.review.domain.models import ReviewMode
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Practice service is unavailable")
    concepts = ConceptRepository(supabase_service)
    return QuickReviewService(
        profiles=UserLanguagePreferenceRepository(supabase_service),
        schedule=_RecognitionSchedule(ReviewStateRepository(supabase_service)),
        recall_schedule=_RecognitionSchedule(ReviewStateRepository(supabase_service),
                                             review_mode=ReviewMode.MEANING_TO_CONCEPT),
        saved=_ActiveTargets(SavedConceptRepository(supabase_service)), known=KnownConceptRepository(supabase_service),
        concepts=concepts, examples=ExampleSentenceRepository(supabase_service), glosses=concepts,
        sessions=LearningSessionRepository(supabase_service), activities=SessionActivityRepository(supabase_service),
        occurrences=LibraryOccurrenceService(
            library=LearnerVideoRepository(supabase_service), videos=VideoRepository(supabase_service),
            transcripts=VideoTranscriptRepository(supabase_service),
            objects=LearningObjectRepository(supabase_service), segments=TranscriptSegmentRepository(supabase_service),
        ),
        meanings=_SupportMeanings(SenseTranslationRepository(supabase_service)),
        skips=QuickReviewSkipRepository(supabase_service),
        execution=get_activity_execution_service(),
        notebooks=_ReviewNotebooks(WordGroupRepository(supabase_service), WordGroupItemRepository(supabase_service),
                                   SavedConceptRepository(supabase_service)),
        cloze_examples=_ClozeExamples(),
    )


def get_example_practice_service():
    """Practise a saved word from an example sentence."""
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


def get_pronunciation_scores():
    from app.bootstrap.wiring.clients import service_client
    from app.modules.learning.infrastructure.speaking_activity import PronunciationScoreRepository
    return PronunciationScoreRepository(service_client())

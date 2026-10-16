"""Learner module object graph and FastAPI dependency providers."""
from app.bootstrap.wiring.clients import service_client
from app.modules.learner.application.learner_model import LearnerModelService
from app.modules.learner.application.profile_queries import LearnerProfileQueryService
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository
from app.modules.learner.infrastructure.profiles import ProfileRepository
from app.modules.learner.infrastructure.user_language_preferences import UserLanguagePreferenceRepository
from app.platform.supabase import supabase
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.languages import LanguageRepository


def get_learner_profile_query_service() -> LearnerProfileQueryService:
    # Caller-scoped (anon key) client, unchanged from the former foundation routes.
    return LearnerProfileQueryService(
        profiles=ProfileRepository(supabase),
        language_preferences=UserLanguagePreferenceRepository(supabase),
    )


def get_learner_model_service() -> LearnerModelService:
    supabase_service = service_client()
    return LearnerModelService(
        profiles=ProfileRepository(supabase_service),
        languages=LanguageRepository(supabase_service),
        language_preferences=UserLanguagePreferenceRepository(supabase_service),
        learner_skill_states=LearnerSkillStateRepository(supabase_service),
        concept_mastery=ConceptMasteryRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
    )


def get_companion_memory_service():
    """ADR-018 phase 2: learner-owned companion memory and consent (service-role writes)."""
    from app.modules.learner.application.companion_memory import CompanionMemoryService
    from app.modules.learner.infrastructure.companion_memory import (
        CompanionMemoryRepository,
        CompanionSettingsRepository,
    )
    supabase_service = service_client()
    return CompanionMemoryService(
        settings=CompanionSettingsRepository(supabase_service),
        notes=CompanionMemoryRepository(supabase_service),
    )


def get_my_words_service():
    """ADR-020: the learner's saved and known words."""
    from app.bootstrap.wiring.content import get_word_concept_service
    from app.modules.learner.application.my_words import MyWordsService
    from app.modules.content.infrastructure.repositories.saved_concepts import SavedConceptRepository
    from app.modules.learner.infrastructure.known_concepts import KnownConceptRepository
    from app.modules.review.infrastructure.review_states import ReviewStateRepository
    client = service_client()
    return MyWordsService(
        saved=SavedConceptRepository(client), known=KnownConceptRepository(client),
        resolver=get_word_concept_service(),
        concepts=ConceptRepository(client), mastery=ConceptMasteryRepository(client),
        reviews=ReviewStateRepository(client), preferences=UserLanguagePreferenceRepository(client),
    )


def get_learner_data_export_service():
    """The learner's own data from every module as one document (privacy: right to access)."""
    from app.modules.assessment.infrastructure.data_export import AssessmentDataSection
    from app.modules.content.infrastructure.data_export import ConceptLabels, LibraryDataSection
    from app.modules.learner.application.data_export import LearnerDataExportService
    from app.modules.learner.infrastructure.data_export import LearnerOwnDataSection
    from app.modules.learning.infrastructure.data_export import LearningDataSection
    from app.modules.review.infrastructure.data_export import ReviewDataSection
    client = service_client()
    return LearnerDataExportService(
        sections=[LearnerOwnDataSection(client), LibraryDataSection(client), LearningDataSection(client),
                  AssessmentDataSection(client), ReviewDataSection(client)],
        concept_labels=ConceptLabels(client),
    )


def get_mastery_summary_service():
    """Read-only distribution of the learner's own ConceptMastery states."""
    from app.modules.learner.application.mastery_summary import MasterySummaryService
    client = service_client()
    return MasterySummaryService(
        concept_mastery=ConceptMasteryRepository(client),
        concepts=ConceptRepository(client),
    )

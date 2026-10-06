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

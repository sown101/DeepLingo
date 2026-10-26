"""Composition of the daily study plan (ADR-021 G1).

The plan reads review readiness (review module), saved words (learner module) and companion
memory (learner module) through learning-owned ports; adapters below bridge the services.
"""
from __future__ import annotations

from fastapi import Depends

from app.bootstrap.wiring.clients import service_client
from app.bootstrap.wiring.learner import get_companion_memory_service, get_my_words_service
from app.bootstrap.wiring.review import get_review_session_orchestration_service
from app.bootstrap.wiring.speaking import _language_model
from app.modules.content.infrastructure.repositories.learner_videos import LearnerVideoRepository
from app.modules.content.infrastructure.repositories.videos import VideoRepository
from app.modules.learner.domain.concept_lists import ConceptList
from app.modules.learner.infrastructure.user_language_preferences import UserLanguagePreferenceRepository
from app.modules.learning.application.study_plan import StudyPlanService
from app.modules.learning.infrastructure.study_plans import StudyPlanRepository
from app.modules.review.application.views import ReviewSessionStartRequest
from app.platform.config import settings

# Enough to size a review proposal; the review session itself recomputes its selection.
REVIEW_COUNT_CAP = 20


class _ReviewReadiness:
    def __init__(self, orchestration):
        self.orchestration = orchestration

    def ready_count(self, user, *, language_code: str) -> int:
        preview = self.orchestration.preview_queue(
            user, ReviewSessionStartRequest(max_items=REVIEW_COUNT_CAP, target_language_code=language_code))
        return preview.available_count


class _SavedWordCount:
    def __init__(self, my_words):
        self.my_words = my_words

    def saved_to_practise(self, user, *, language_code: str) -> int:
        words = self.my_words.list(user, language_code).words
        return sum(1 for word in words if word.list == ConceptList.SAVED)


def get_study_plan_service(orchestration=Depends(get_review_session_orchestration_service)) -> StudyPlanService:
    client = service_client()
    return StudyPlanService(
        preferences=UserLanguagePreferenceRepository(client),
        library=LearnerVideoRepository(client),
        videos=VideoRepository(client),
        reviews=_ReviewReadiness(orchestration),
        saved_words=_SavedWordCount(get_my_words_service()),
        memory=get_companion_memory_service(),
        model=_language_model(settings.COMPANION_MODEL or settings.SPEAKING_COACH_MODEL),
        store=StudyPlanRepository(client),
    )

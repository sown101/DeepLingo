from fastapi import HTTPException

from app.bootstrap.wiring.activity import build_activity_service

from app.modules.content.infrastructure.grammar_banks import GrammarBanks
from app.modules.learner.infrastructure.user_language_preferences import UserLanguagePreferenceRepository
from app.modules.learning.application.grammar_review import GrammarReviewService
from app.modules.learning.infrastructure.grammar_review import GrammarReviewResults
from app.platform.supabase import supabase_service


def get_grammar_review_service() -> GrammarReviewService:
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Grammar review is unavailable")
    return GrammarReviewService(profiles=UserLanguagePreferenceRepository(supabase_service),
                                banks=GrammarBanks(), results=GrammarReviewResults(supabase_service),
                                learning_log=build_activity_service(supabase_service))

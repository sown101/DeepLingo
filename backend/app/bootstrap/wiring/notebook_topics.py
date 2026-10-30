from fastapi import HTTPException

from app.modules.learner.infrastructure.notebook_topics import NotebookTopicWords
from app.modules.learner.infrastructure.user_language_preferences import UserLanguagePreferenceRepository
from app.modules.learning.application.notebook_topics import NotebookTopicsService
from app.platform.llm.lazy import LazyLLMProvider
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.platform.supabase import supabase_service


def get_notebook_topics_service():
    if supabase_service is None:
        raise HTTPException(status_code=503, detail="Notebook suggestions unavailable")
    return NotebookTopicsService(profiles=UserLanguagePreferenceRepository(supabase_service),
        words=NotebookTopicWords(supabase_service),
        provider=LazyLLMProvider(lambda: OpenAICompatibleLLMProvider(), provider_name=OpenAICompatibleLLMProvider.provider_name))

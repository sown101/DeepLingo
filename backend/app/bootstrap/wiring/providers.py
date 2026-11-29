"""Shared factories for the agent's language model and speech providers."""
import logging
from functools import lru_cache

import httpx

from app.modules.learning.infrastructure.speech.azure_pronunciation import AzurePronunciationAssessor
from app.modules.learning.infrastructure.speech.azure_tts import AzureSpeechSynthesizer
from app.platform.config import settings
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider

logger = logging.getLogger(__name__)


def language_model(model_name: str) -> OpenAICompatibleLLMProvider | None:
    try:
        return OpenAICompatibleLLMProvider(model_name=model_name or settings.AI_MODEL_NAME)
    except Exception as exc:
        logger.warning("speaking language model unavailable error=%s", type(exc).__name__)
        return None


@lru_cache(maxsize=1)
def pronunciation_assessor() -> AzurePronunciationAssessor | None:
    if not settings.AZURE_SPEECH_KEY or not settings.AZURE_SPEECH_REGION:
        return None
    return AzurePronunciationAssessor(
        key=settings.AZURE_SPEECH_KEY, region=settings.AZURE_SPEECH_REGION,
        client=httpx.Client(timeout=20.0),
    )


@lru_cache(maxsize=1)
def speech_synthesizer() -> AzureSpeechSynthesizer | None:
    if settings.COMPANION_TTS_PROVIDER != "azure" or not settings.AZURE_SPEECH_KEY or not settings.AZURE_SPEECH_REGION:
        return None
    return AzureSpeechSynthesizer(
        key=settings.AZURE_SPEECH_KEY, region=settings.AZURE_SPEECH_REGION,
        client=httpx.Client(timeout=15.0), rate=settings.COMPANION_TTS_RATE,
    )

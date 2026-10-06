"""Composition of speaking-practice services (ADR-014).

Routers reference these factories; tests override the same function objects.
Provider construction failures leave the capability unavailable (fail closed)
instead of failing unrelated API startup.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from functools import lru_cache

import httpx
from fastapi import HTTPException, status

from app.platform.rate_limit import SlidingWindowLimiter
from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.modules.learning.application.jam import JamPracticeService
from app.modules.learning.application.learned_items import LearnedItemCatalog
from app.modules.learning.application.shadowing import ShadowingPracticeService
from app.modules.learning.application.speech_transcription import SpeechTranscriber
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.learner_videos import LearnerVideoRepository
from app.modules.content.infrastructure.repositories.learning_objects import (
    LearningObjectRepository,
)
from app.modules.content.infrastructure.repositories.transcript_segments import (
    TranscriptSegmentRepository,
)
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.modules.content.infrastructure.repositories.video_transcripts import (
    VideoTranscriptRepository,
)
from app.modules.content.infrastructure.repositories.videos import VideoRepository
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.modules.learning.infrastructure.speech.azure_pronunciation import (
    AzurePronunciationAssessor,
)
from app.modules.learning.infrastructure.speech.jam_tickets import SignedJamTicketCodec

logger = logging.getLogger(__name__)

SPEAKING_LIMITS = {
    "shadowing": (30, 300.0),
    "jam_start": (12, 3600.0),
    "jam_live": (150, 600.0),
    "jam_report": (12, 3600.0),
}


def _require_database():
    if supabase_service is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "speech_service_unavailable",
                                    "message": "Speech practice is temporarily unavailable."})
    return supabase_service


@lru_cache(maxsize=1)
def _pronunciation_assessor() -> AzurePronunciationAssessor | None:
    if not settings.AZURE_SPEECH_KEY or not settings.AZURE_SPEECH_REGION:
        return None
    return AzurePronunciationAssessor(
        key=settings.AZURE_SPEECH_KEY, region=settings.AZURE_SPEECH_REGION,
        client=httpx.Client(timeout=20.0),
    )


def _language_model(model_name: str) -> OpenAICompatibleLLMProvider | None:
    try:
        return OpenAICompatibleLLMProvider(model_name=model_name or settings.AI_MODEL_NAME)
    except Exception as exc:
        logger.warning("speaking language model unavailable error=%s", type(exc).__name__)
        return None


def jam_ticket_secret() -> bytes | None:
    if settings.SPEAKING_TICKET_SECRET:
        return settings.SPEAKING_TICKET_SECRET.encode("utf-8")
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        # Domain-separated derivation; the service key itself never signs tickets.
        return hmac.new(settings.SUPABASE_SERVICE_ROLE_KEY.encode("utf-8"),
                        b"deeplingo/speaking-jam-ticket/v1", hashlib.sha256).digest()
    return None


@lru_cache(maxsize=1)
def _ticket_codec() -> SignedJamTicketCodec | None:
    secret = jam_ticket_secret()
    return SignedJamTicketCodec(secret) if secret else None


@lru_cache(maxsize=1)
def get_speaking_rate_limiter() -> SlidingWindowLimiter:
    return SlidingWindowLimiter(SPEAKING_LIMITS)


def get_shadowing_practice_service() -> ShadowingPracticeService:
    client = _require_database()
    return ShadowingPracticeService(
        library=LearnerVideoRepository(client),
        videos=VideoRepository(client),
        transcripts=VideoTranscriptRepository(client),
        segments=TranscriptSegmentRepository(client),
        assessor=_pronunciation_assessor(),
    )


def get_jam_practice_service() -> JamPracticeService:
    client = _require_database()
    audio_model = _language_model(settings.SPEAKING_TRANSCRIPTION_MODEL)
    return JamPracticeService(
        preferences=UserLanguagePreferenceRepository(client),
        catalog=LearnedItemCatalog(
            library=LearnerVideoRepository(client),
            videos=VideoRepository(client),
            learning_objects=LearningObjectRepository(client),
            concepts=ConceptRepository(client),
            mastery=ConceptMasteryRepository(client),
        ),
        coach=_language_model(settings.SPEAKING_COACH_MODEL),
        transcriber=SpeechTranscriber(audio_model) if audio_model is not None else None,
        assessor=_pronunciation_assessor(),
        tickets=_ticket_codec(),
    )

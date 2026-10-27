"""Composition of the realtime voice companion.

Off unless COMPANION_REALTIME_ENABLED is set in development or test; then only the listed learner IDs
may start a session. The provider adapter authenticates with Application Default Credentials.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from uuid import UUID

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.speaking import get_companion_service
from app.modules.learning.application.realtime import (
    RealtimeCompanionService,
    RealtimeGate,
    RealtimePolicy,
)
from app.modules.learning.domain.realtime import RealtimeLimits
from app.modules.learning.infrastructure.speech.gemini_live import GeminiLiveVoice
from app.platform.config import settings

logger = logging.getLogger(__name__)

_ALLOWED_ENVIRONMENTS = {"development", "test"}


def realtime_limits() -> RealtimeLimits:
    return RealtimeLimits(
        max_session_seconds=settings.COMPANION_REALTIME_MAX_SESSION_SECONDS,
        daily_seconds_per_learner=settings.COMPANION_REALTIME_DAILY_SECONDS,
        max_concurrent_sessions=settings.COMPANION_REALTIME_MAX_CONCURRENT,
        end_of_turn_silence_ms=settings.COMPANION_REALTIME_SILENCE_MS,
    )


def realtime_policy() -> RealtimePolicy:
    allowed = set()
    for value in settings.COMPANION_REALTIME_ALLOWED_USERS.split(","):
        try:
            allowed.add(UUID(value.strip()))
        except ValueError:
            continue
    enabled = settings.COMPANION_REALTIME_ENABLED and settings.ENVIRONMENT in _ALLOWED_ENVIRONMENTS
    return RealtimePolicy(enabled=enabled, allowed_user_ids=frozenset(allowed), limits=realtime_limits())


@lru_cache(maxsize=1)
def _realtime_gate() -> RealtimeGate:
    return RealtimeGate(realtime_limits())


@lru_cache(maxsize=1)
def _realtime_voice() -> GeminiLiveVoice | None:
    project = settings.COMPANION_REALTIME_PROJECT or settings.VERTEX_PROJECT_ID
    if not realtime_policy().enabled or not project:
        return None
    return GeminiLiveVoice(project=project, region=settings.COMPANION_REALTIME_REGION,
                           model=settings.COMPANION_REALTIME_MODEL)


def get_realtime_companion_service() -> RealtimeCompanionService:
    from app.bootstrap.wiring.session_events import get_session_events_service
    return RealtimeCompanionService(
        session_events=get_session_events_service(),
        companion=get_companion_service(), voice=_realtime_voice(), gate=_realtime_gate(),
        verifier=get_jwt_verifier(), policy=realtime_policy(),
    )

"""Composition of the realtime voice companion.

Off unless COMPANION_REALTIME_ENABLED is set in development or test; then only the listed learner IDs
may start a session. The provider adapter authenticates with Application Default Credentials.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from uuid import UUID

from app.bootstrap.wiring.activity import agent_activity_tools, build_activity_service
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


class VoiceConsent:
    """The learner's stored voice consent (learner module), read for every voice session."""

    def __init__(self, signals):
        self.signals = signals

    def has_consent(self, user_id) -> bool:
        return self.signals.has_consent(user_id)


class PersonalizationSignals:
    """Bridges the conversation to the learner's stored signals. Nothing is read or stored unless the voice
    consent is granted, and only closed codes pass (the signals service drops anything else)."""

    MIN_SIGHTINGS = 2  # an error kind seen in at least two sessions is one the agent pays extra attention to

    def __init__(self, signals):
        self.signals = signals

    def record(self, user_id, *, language_code: str, signals) -> None:
        from app.modules.learner.domain.agent_signals import SignalKind
        for kind, code in signals:
            try:
                self.signals.record(user_id, language_code=language_code, kind=SignalKind(kind), code=code)
            except ValueError:
                continue

    def recurring(self, user_id, *, language_code: str) -> list[str]:
        if not self.signals.has_consent(user_id):
            return []
        rows = [row for row in self.signals.signals(user_id).signals
                if row.kind.value == "error_type" and row.language_code == language_code
                and row.usage_count >= self.MIN_SIGHTINGS]
        return [row.code for row in sorted(rows, key=lambda row: -row.usage_count)][:3]


def _grammar_lessons():
    """(user_id, language_code, support_language_code) -> the approved grammar lessons the agent may name,
    up to the learner's declared level (a LessonMenu, or None)."""
    from app.bootstrap.wiring.clients import service_client
    from app.modules.content.infrastructure.grammar_banks import GrammarBanks
    from app.modules.learner.infrastructure.user_language_preferences import UserLanguagePreferenceRepository
    from app.modules.learning.domain.lesson_menu import build_lesson_menu

    preferences, banks = UserLanguagePreferenceRepository(service_client()), GrammarBanks()

    def menu(user_id, language_code, support_language_code):
        preference = preferences.get_by_language_for_user(user_id=user_id, language_code=language_code)
        return build_lesson_menu(banks.for_language(language_code, support_language_code or "vi"),
                                 preference.declared_level if preference else None)

    return menu


class SpeechTranscripts:
    """FR-3.11: hands a conversation's kept turns to the learner module, which stores them only while the learner's
    voice consent and transcript consent are both granted, and reads the learner's recent turns back as the agent's
    memory under the same two consents. Text and Azure word scores; never audio, never logged."""

    def __init__(self, transcripts):
        self.transcripts = transcripts

    def may_keep(self, user_id) -> bool:
        return self.transcripts.may_keep(user_id)

    def recent(self, user_id, *, language_code) -> list[dict]:
        """The learner's own recent turns for the agent's memory: what they said and the first correction."""
        return [{"said": row.learner_text,
                 "correction": ({"quote": row.grammar_errors[0].quote, "suggestion": row.grammar_errors[0].suggestion}
                                if row.grammar_errors else None)}
                for row in self.transcripts.recent_for_agent(user_id, language_code=language_code)]

    def keep(self, user_id, *, session_id, language_code, library_item_id, topic, turns) -> int:
        from app.modules.learner.domain.speech_transcripts import MAX_WORD_SCORES, TranscriptTurn
        rows = []
        for turn in turns:
            result = turn.pronunciation
            rows.append(TranscriptTurn(
                session_id=session_id, turn_index=turn.turn_index, language_code=language_code,
                library_item_id=library_item_id, topic=topic, assistance_level=turn.assistance_level,
                agent_text=turn.agent_text or None, learner_text=turn.learner_text,
                recognized_text=(result.recognized_text or None) if result is not None else None,
                word_scores=[{"word": word.word[:80], "accuracy": word.accuracy, "error_type": word.error_type.value}
                             for word in (result.words if result is not None else ())
                             if word.word.strip()][:MAX_WORD_SCORES],
                grammar_errors=turn.grammar_errors, occurred_at=turn.occurred_at))
        return self.transcripts.keep(user_id, rows)


def _today_tasks():
    """(user, day) -> what the learner could do today, for the agent's show_tasks."""
    from datetime import UTC, datetime
    from app.bootstrap.wiring.review import get_review_forecast_service
    from app.bootstrap.wiring.study_plan import get_study_plan_service

    service = get_study_plan_service(get_review_forecast_service())

    def tasks(user, day):
        plan = service.today(user, day or datetime.now(UTC).date())
        return [item.model_dump(mode="json") for item in plan.items
                if item.status == "open" and item.kind != "conversation"][:3]

    return tasks


def get_realtime_companion_service() -> RealtimeCompanionService:
    from app.bootstrap.wiring.session_events import get_session_events_service
    from app.bootstrap.wiring.clients import service_client
    from app.bootstrap.wiring.learner import get_agent_signals_service, get_speech_transcripts_service
    from app.modules.learning.infrastructure.speaking_activity import PronunciationScoreRepository, SpeakingActivityRepository
    from app.bootstrap.wiring.speaking import _pronunciation_assessor
    return RealtimeCompanionService(
        session_events=get_session_events_service(), pronunciation=_pronunciation_assessor(),
        signals=PersonalizationSignals(get_agent_signals_service()),
        consent=VoiceConsent(get_agent_signals_service()),
        transcripts=SpeechTranscripts(get_speech_transcripts_service()),
        activity=SpeakingActivityRepository(service_client()),
        companion=get_companion_service(), voice=_realtime_voice(), gate=_realtime_gate(),
        verifier=get_jwt_verifier(), policy=realtime_policy(),
        lessons=_grammar_lessons() if settings.COMPANION_GRAMMAR_LESSONS else None,
        tasks=_today_tasks(), scores=PronunciationScoreRepository(service_client()),
        learning_log=build_activity_service(service_client()), activity_tools=agent_activity_tools(service_client()),
    )

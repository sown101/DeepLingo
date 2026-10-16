"""Realtime voice companion relay (ADR-022): learner <-> server <-> Gemini Live.

The learner's client opens a WebSocket to the backend and authenticates with its first message. The
server checks the owner-only switch and the limits, builds the conversation context exactly like the
turn-based mode, opens the provider session and relays audio both ways. After each companion turn the
transcript is checked and a breach ends the session. When the session ends, memory and follow-ups run
as in the turn-based mode. Nothing here creates Attempts or Evidence or changes learner state; no
audio or transcript is logged.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from app.modules.learning.application.companion import CompanionService, PreparedConversation
from app.modules.learning.application.realtime_prompts import REALTIME_PROMPT_VERSION, build_realtime_instruction
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import CompanionEntry, CompanionMessage, clip_message
from app.modules.learning.domain.realtime import (
    INPUT_SAMPLE_RATE,
    RealtimeLimits,
    transcript_breach,
    valid_audio_frame,
)

logger = logging.getLogger(__name__)

AUTH_TIMEOUT_S = 10
MAX_HISTORY_MESSAGES = 80


# --- Provider port -------------------------------------------------------------------------

@dataclass(frozen=True)
class AudioOut:
    pcm: bytes
    sample_rate: int


@dataclass(frozen=True)
class TranscriptPiece:
    role: Literal["learner", "companion"]
    text: str


@dataclass(frozen=True)
class TurnComplete:
    pass


@dataclass(frozen=True)
class Interrupted:
    pass


RealtimeEvent = AudioOut | TranscriptPiece | TurnComplete | Interrupted


class RealtimeUnavailable(Exception):
    """The provider session could not be opened or broke; never learner failure."""


class RealtimeConnection(Protocol):
    async def send_audio(self, pcm: bytes) -> None: ...

    def events(self) -> AsyncIterator[RealtimeEvent]: ...

    async def close(self) -> None: ...


class RealtimeVoice(Protocol):
    model_name: str

    async def open(self, *, language_code: str, instruction: str, silence_ms: int) -> RealtimeConnection: ...


class ClientChannel(Protocol):
    """The learner's WebSocket, as seen by the relay."""

    async def receive(self) -> tuple[str, bytes | str | None]:
        """("bytes", data) | ("text", data) | ("closed", None)."""
        ...

    async def send_json(self, message: dict) -> None: ...

    async def send_bytes(self, data: bytes) -> None: ...

    async def close(self, code: int) -> None: ...


class TokenVerifier(Protocol):
    def verify(self, token: str): ...


# --- Limits (process-local, like the speaking rate limiter) ---------------------------------

class RealtimeGate:
    """Concurrent sessions and seconds per learner per UTC day. Process-local: one API process."""

    def __init__(self, limits: RealtimeLimits, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.limits = limits
        self.clock = clock
        self._active = 0
        self._used: dict[tuple[UUID, date], float] = {}
        self._lock = threading.Lock()

    def acquire(self, user_id: UUID) -> int | None:
        """Seconds this session may last, or None when a limit is reached."""
        with self._lock:
            used = self._used.get((user_id, self.clock().date()), 0.0)
            left = self.limits.daily_seconds_per_learner - used
            if self._active >= self.limits.max_concurrent_sessions or left < 30:
                return None
            self._active += 1
            return int(min(self.limits.max_session_seconds, left))

    def release(self, user_id: UUID, seconds: float) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
            key = (user_id, self.clock().date())
            self._used[key] = self._used.get(key, 0.0) + max(0.0, seconds)


# --- Messages from the learner's client ------------------------------------------------------

class _Auth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["auth"]
    token: str


class _Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["start"]
    entry: CompanionEntry
    library_item_id: UUID | None = None
    day: date | None = None


@dataclass
class _Session:
    user: object
    prepared: PreparedConversation
    day: date | None
    started: float
    history: list[CompanionMessage] = field(default_factory=list)
    learner_turn: list[str] = field(default_factory=list)
    companion_turn: list[str] = field(default_factory=list)
    end_reason: str | None = None
    breach: str | None = None
    turns: int = 0
    audio_in_s: float = 0.0
    audio_out_s: float = 0.0


@dataclass(frozen=True)
class RealtimePolicy:
    enabled: bool
    allowed_user_ids: frozenset[UUID]
    limits: RealtimeLimits


class RealtimeCompanionService:
    def __init__(self, *, companion: CompanionService, voice: RealtimeVoice | None, gate: RealtimeGate,
                 verifier: TokenVerifier, policy: RealtimePolicy):
        self.companion = companion
        self.voice = voice
        self.gate = gate
        self.verifier = verifier
        self.policy = policy

    async def run(self, channel: ClientChannel) -> None:
        user = await self._authenticate(channel)
        if user is None:
            return
        if not self.policy.enabled or self.voice is None or user.id not in self.policy.allowed_user_ids:
            await self._refuse(channel, 4403, "realtime_not_available",
                               "Realtime conversation is not available for this account.")
            return
        start = await self._start_message(channel)
        if start is None:
            return
        budget = self.gate.acquire(user.id)
        if budget is None:
            await self._refuse(channel, 4429, "realtime_limit",
                               "You have reached the realtime limit for now. Try the regular conversation.")
            return
        session = None
        try:
            try:
                prepared = await asyncio.to_thread(self.companion.prepare, user, start.entry, start.library_item_id)
            except SpeakingPracticeError as exc:
                await self._refuse(channel, 4400, exc.code, str(exc))
                return
            session = _Session(user=user, prepared=prepared, day=start.day, started=time.monotonic())
            await self._converse(channel, session, budget)
        finally:
            self.gate.release(user.id, time.monotonic() - session.started if session else 0.0)

    # --- Steps -------------------------------------------------------------------------------

    async def _authenticate(self, channel: ClientChannel):
        try:
            kind, data = await asyncio.wait_for(channel.receive(), AUTH_TIMEOUT_S)
            auth = _Auth.model_validate_json(data) if kind == "text" else None
        except (asyncio.TimeoutError, ValidationError, ValueError):
            auth = None
        if auth is None or auth.token.count(".") != 2:
            await self._refuse(channel, 4401, "authentication_required", "Sign in again.")
            return None
        try:
            return await asyncio.to_thread(self.verifier.verify, auth.token.strip())
        except Exception:
            await self._refuse(channel, 4401, "authentication_required", "Sign in again.")
            return None

    async def _start_message(self, channel: ClientChannel) -> _Start | None:
        try:
            kind, data = await asyncio.wait_for(channel.receive(), AUTH_TIMEOUT_S)
            return _Start.model_validate_json(data) if kind == "text" else None
        except (asyncio.TimeoutError, ValidationError, ValueError):
            await self._refuse(channel, 4400, "realtime_start_invalid", "Choose where to start the conversation.")
            return None

    async def _converse(self, channel: ClientChannel, session: _Session, budget: int) -> None:
        ticket = session.prepared.ticket
        instruction = build_realtime_instruction(
            learning_language=ticket.language_code, topic=ticket.topic, items=list(ticket.items),
            excerpt=ticket.excerpt, memory_notes=list(ticket.memory_notes))
        try:
            connection = await self.voice.open(language_code=ticket.language_code, instruction=instruction,
                                               silence_ms=self.policy.limits.end_of_turn_silence_ms)
        except Exception as exc:
            logger.warning("realtime provider unavailable error=%s", type(exc).__name__)
            await self._refuse(channel, 1011, "realtime_unavailable",
                               "Realtime conversation is unavailable right now. Try the regular conversation.")
            session.end_reason = "provider_unavailable"
            self._trace(session)
            return
        await channel.send_json({"type": "ready", "max_seconds": budget, "input_sample_rate": INPUT_SAMPLE_RATE,
                                 "language_code": ticket.language_code, "topic": ticket.topic,
                                 "memory_status": session.prepared.memory_status})
        upstream = asyncio.create_task(self._from_learner(channel, connection, session))
        downstream = asyncio.create_task(self._from_provider(channel, connection, session))
        try:
            done, _ = await asyncio.wait({upstream, downstream}, timeout=budget,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                session.end_reason = session.end_reason or "time_limit"
        finally:
            for task in (upstream, downstream):
                task.cancel()
            await asyncio.gather(upstream, downstream, return_exceptions=True)
            await connection.close()
        self._flush_turn(session)
        finished = await self._finish(session)
        await self._safe(channel.send_json({"type": "ended", "reason": session.end_reason or "ended",
                                            "remembered": finished.remembered if finished else False,
                                            "follow_ups": [item.model_dump(mode="json")
                                                           for item in (finished.follow_ups if finished else [])]}))
        await self._safe(channel.close(1000))
        self._trace(session)

    async def _from_learner(self, channel: ClientChannel, connection: RealtimeConnection, session: _Session) -> None:
        while True:
            kind, data = await channel.receive()
            if kind == "closed":
                session.end_reason = session.end_reason or "learner_left"
                return
            if kind == "text":
                if '"end"' in (data or ""):  # {"type": "end"}; other control text is ignored
                    session.end_reason = session.end_reason or "learner_ended"
                    return
                continue
            if not valid_audio_frame(data):
                session.end_reason = "invalid_audio"
                return
            session.audio_in_s += len(data) / 2 / INPUT_SAMPLE_RATE
            await connection.send_audio(data)

    async def _from_provider(self, channel: ClientChannel, connection: RealtimeConnection, session: _Session) -> None:
        language = session.prepared.ticket.language_code
        try:
            async for event in connection.events():
                if isinstance(event, AudioOut):
                    session.audio_out_s += len(event.pcm) / 2 / event.sample_rate
                    await channel.send_bytes(event.pcm)
                elif isinstance(event, TranscriptPiece):
                    (session.learner_turn if event.role == "learner" else session.companion_turn).append(event.text)
                    await channel.send_json({"type": "transcript", "role": event.role, "text": event.text})
                elif isinstance(event, Interrupted):
                    await channel.send_json({"type": "interrupted"})
                elif isinstance(event, TurnComplete):
                    breach = transcript_breach("".join(session.companion_turn), language)
                    self._flush_turn(session)
                    await channel.send_json({"type": "turn_complete"})
                    if breach is not None:
                        session.breach, session.end_reason = breach, "policy"
                        return
        except RealtimeUnavailable as exc:
            logger.warning("realtime provider closed error=%s", type(exc).__name__)
        session.end_reason = session.end_reason or "provider_closed"

    def _flush_turn(self, session: _Session) -> None:
        said = " ".join("".join(session.learner_turn).split())
        reply = " ".join("".join(session.companion_turn).split())
        if said:
            session.history.append(CompanionMessage(role="learner", text=clip_message(said)))
        if reply:
            session.history.append(CompanionMessage(role="companion", text=clip_message(reply)))
            session.turns += 1
        session.history = session.history[-MAX_HISTORY_MESSAGES:]
        session.learner_turn, session.companion_turn = [], []

    async def _finish(self, session: _Session):
        try:
            return await asyncio.to_thread(self.companion.end_conversation, session.user, session.prepared,
                                           list(session.history), session.day)
        except Exception as exc:
            logger.warning("realtime end of conversation failed error=%s", type(exc).__name__)
            return None

    async def _refuse(self, channel: ClientChannel, code: int, error: str, message: str) -> None:
        await self._safe(channel.send_json({"type": "error", "code": error, "message": message}))
        await self._safe(channel.close(code))

    @staticmethod
    async def _safe(action) -> None:
        try:
            await action
        except Exception:
            pass  # the learner may already have gone

    def _trace(self, session: _Session) -> None:
        """Content-free: durations, counts and outcome codes only."""
        logger.info(
            "companion_realtime_trace entry=%s language=%s end=%s breach=%s turns=%s audio_in_s=%.1f "
            "audio_out_s=%.1f session_s=%.1f model=%s prompt=%s",
            session.prepared.ticket.entry.value, session.prepared.ticket.language_code, session.end_reason,
            session.breach, session.turns, session.audio_in_s, session.audio_out_s,
            time.monotonic() - session.started, getattr(self.voice, "model_name", None), REALTIME_PROMPT_VERSION,
        )

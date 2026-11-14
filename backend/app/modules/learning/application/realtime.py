"""Realtime voice companion relay: learner <-> server <-> Gemini Live.

The learner's client opens a WebSocket to the backend and authenticates with its first message. The
server checks the owner-only switch and the limits, builds the conversation context exactly like the
turn-based mode, opens the provider session and relays audio both ways. After each companion turn the
transcript is checked and a breach ends the session. Selected-word sessions can queue consented text
analysis for word-use events and their usage ladder. Other modes add follow-ups. With the learner's separate
transcript consent (FR-3.11) the learner's turns are kept as text after the session. No audio
or transcript is logged.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.activity.contracts import log_activity
from app.modules.learning.application.companion import CompanionService, PreparedConversation
from app.modules.learning.application.companion_views import CompanionFinishView
from app.modules.learning.application.learned_items import LearnedItem
from app.modules.learning.application.session_events import (
    LearnerTurn, SelectedWord, SessionEventsService, SessionText, contains_form,
)
from app.modules.learning.domain.grammar_notes import grammar_notes
from app.modules.learning.application.conversation_pronunciation import (
    MAX_SCORED_TURNS, MAX_TURN_AUDIO_MS, MAX_TURN_TEXT_CHARS, TurnAudioBuffer, weak_words,
)
from app.modules.learning.application.speaking_signals import pace_code, turn_length_code, turn_units
from app.modules.learning.application.speaking_activity import record_activity
from app.modules.learning.application.spoken_words import saved_word_targets, turns_with_server_support
from app.modules.learning.application.speaking_activity import record_pronunciation
from app.modules.learning.domain.roleplay import find_scenario, roleplay_instruction
from app.modules.learning.application.realtime_prompts import REALTIME_PROMPT_VERSION, build_realtime_instruction
from app.modules.learning.application.speaking_ports import NoSpeechDetected, SpeakingPracticeError, SpeechProviderFailure
from app.modules.learning.domain.companion import CompanionEntry, CompanionMessage, clip_message
from app.modules.learning.domain.companion import lookup_word_allowed
from app.modules.learning.domain.speech_audio import SpeechAudio, trim_to_speech
from app.modules.learning.domain.realtime import (
    INPUT_SAMPLE_RATE,
    RealtimeLimits,
    clean_transcript,
    hint_fields_for_level,
    says_stuck,
    asks_to_explain,
    hint_items,
    transcript_breach,
    valid_audio_frame,
    valid_error_type,
    valid_grammar_explanation,
    valid_signal,
    valid_suggestions,
    valid_correction,
    valid_hint,
)

logger = logging.getLogger(__name__)

AUTH_TIMEOUT_S = 10
MAX_HISTORY_MESSAGES = 80
HELP_CUES = {
    1: ("(The learner tapped Help. Call show_hint with ONLY a guiding question and up to three of the listed "
        "words they could use; no sentence frame and no model answer. Then wait for them to answer. "
        "Do not read the hint aloud.)"),
    2: ("(The learner tapped Help again. Call show_hint with the guiding question, up to three listed words "
        "and a sentence frame with ___ and its reason; no model answer. Then wait for them to answer. "
        "Do not read the hint aloud.)"),
    3: ("(The learner is still stuck. Call show_hint with the guiding question, the words, the sentence frame "
        "and one model answer. Then wait for them to answer. Do not read the hint aloud.)"),
}
EXPLAIN_CUE = ("(The learner asked why. Call explain_grammar with the rule behind their last sentence in a few "
               "short sentences and one example. Then wait for them to answer. Do not read it aloud.)")
NATURAL_CUE = ("(The learner asked to sound more natural. Call show_natural with up to three more natural ways to "
               "say their last sentence. Then wait for them to answer. Do not read them aloud.)")
SUGGEST_CUE = ("(The learner asked for ideas. Call show_suggestions with up to three different short things they "
               "could say next, each with a short explanation. Then wait for them to answer. "
               "Do not read them aloud.)")


class ActivityTools(Protocol):
    """The learner's learning log and study requests as the agent may use them; the composition root builds it."""

    def recent(self, user_id: UUID, language_code: str, *, kind: str | None, limit: int) -> list[dict]:
        """Newest first, at most `limit` short rows."""
        ...

    def create_request(self, user_id: UUID, language_code: str, support_language_code: str | None, *, kind: str,
                       item_id: str, reason: str | None) -> Literal["created", "exists", "invalid"]:
        """Validates that the grammar point or word exists for this language before storing anything."""
        ...


MAX_ACTIVITY_ROWS = 10
MAX_STUDY_REQUESTS_PER_SESSION = 3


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


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict


RealtimeEvent = AudioOut | TranscriptPiece | TurnComplete | Interrupted | ToolCall


class RealtimeUnavailable(Exception):
    """The provider session could not be opened or broke; never learner failure."""


class RealtimeConnection(Protocol):
    async def send_audio(self, pcm: bytes) -> None: ...

    async def send_tool_response(self, call_id: str, name: str, response: dict) -> None: ...

    async def send_text(self, text: str) -> None:
        """A server-written cue for the model (never learner text)."""
        ...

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
        self._held: dict[UUID, list[int]] = {}  # seconds granted to the learner's sessions still running
        self._lock = threading.Lock()

    def acquire(self, user_id: UUID) -> int | None:
        """Seconds this session may last, or None when a limit is reached."""
        with self._lock:
            used = self._used.get((user_id, self.clock().date()), 0.0)
            held = self._held.setdefault(user_id, [])
            left = self.limits.daily_seconds_per_learner - used - sum(held)
            if self._active >= self.limits.max_concurrent_sessions or left < 30:
                return None
            self._active += 1
            granted = int(min(self.limits.max_session_seconds, left))
            held.append(granted)
            return granted

    def release(self, user_id: UUID, seconds: float) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
            if self._held.get(user_id):
                self._held[user_id].pop(0)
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
    # Free conversation only: the notebook to practise words from. The agent picks the words.
    topic_id: UUID | None = None
    # The transcript part the learner is watching; the server re-checks that it belongs to their video.
    segment_id: UUID | None = None
    scenario_id: str | None = Field(default=None, min_length=1, max_length=40)
    swap_roles: bool = False


MAX_KEPT_TURNS = 40
CONSENT_RECHECK_S = 5.0  # a revoked voice consent stops a running conversation within this time
LOOKUP_TIMEOUT_S = 2.0  # the provider events wait for a lookup, so a slow dictionary must not hold them up


@dataclass
class KeptTurn:
    """One learner turn as kept with the transcript consent (FR-3.11): text and scores, never audio."""
    turn_index: int
    learner_text: str
    agent_text: str
    assistance_level: int
    occurred_at: datetime
    grammar_errors: list[dict] = field(default_factory=list)
    pronunciation: object | None = None  # the turn's PronunciationResult, when Azure scored it


@dataclass
class _Session:
    user: object
    prepared: PreparedConversation
    day: date | None
    started: float
    transient: bool = False
    # The learner's voice consent, rechecked when the session ends (they may revoke it meanwhile).
    consented: bool = True
    id: UUID = field(default_factory=uuid4)
    analysis_turns: list[LearnerTurn] = field(default_factory=list)
    assisted_ids: set[UUID] = field(default_factory=set)
    examples: list[str] = field(default_factory=list)
    turn_assistance: list[UUID] = field(default_factory=list)
    turn_examples_seen: int = 0
    turn_occurred_at: datetime | None = None
    support_truncated: bool = False
    turn_support_truncated: bool = False
    analysis: dict | None = None
    history: list[CompanionMessage] = field(default_factory=list)
    learner_turn: list[str] = field(default_factory=list)
    companion_turn: list[str] = field(default_factory=list)
    end_reason: str | None = None
    breach: str | None = None
    turns: int = 0
    hints: int = 0
    corrections: int = 0
    rejected_calls: int = 0
    help_requests: int = 0
    help_level: int = 0
    suggest_pending: bool = False
    explain_pending: bool = False
    lesson_menu: object | None = None  # a LessonMenu, or False once it could not be built
    explain_asked: bool = False
    natural_pending: bool = False
    error_codes: list[str] = field(default_factory=list)
    interests: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    turn_sizes: list[int] = field(default_factory=list)
    speech_ms: int = 0
    speech_units: int = 0
    recurring_errors: list[str] = field(default_factory=list)
    suggestions: int = 0
    learner_turns: int = 0
    reuse_words: list[str] = field(default_factory=list)
    # Pronunciation feedback: this turn's audio lives in memory only, until it is scored and dropped.
    score_speech: bool = False
    audio: TurnAudioBuffer = field(default_factory=TurnAudioBuffer)
    turn_audio: tuple[bytes, bool] | None = None
    pron_tasks: list = field(default_factory=list)
    pron_results: list = field(default_factory=list)
    output_rate: int | None = None
    audio_in_s: float = 0.0
    audio_out_s: float = 0.0
    # FR-3.11: the learner's turns as text, collected only when both consents were granted at the start and
    # stored after the session only if they still are. Memory only until then; never logged.
    keep_transcripts: bool = False
    kept_turns: list[KeptTurn] = field(default_factory=list)
    turn_prompt: str = ""
    turn_help_level: int = 0
    pending_corrections: list[dict] = field(default_factory=list)
    # FR-3.11 memory: the learner's own earlier turns read back for this conversation (both consents granted).
    past_turns: list[dict] = field(default_factory=list)
    tasks_shown: bool = False
    study_requests: int = 0

    @property
    def tracks(self) -> bool:
        """Learner turns and prior support are recorded while the learner's consent stands."""
        return self.transient or self.consented


@dataclass(frozen=True)
class RealtimePolicy:
    enabled: bool
    allowed_user_ids: frozenset[UUID]
    limits: RealtimeLimits


def _client_action(data) -> str | None:
    try:
        message = json.loads(data or "")
    except ValueError:
        return None
    return message.get("type") if isinstance(message, dict) and isinstance(message.get("type"), str) else None


def _text(value) -> str | None:
    return " ".join(value.split()) if isinstance(value, str) and value.strip() else None


def _last_learner(session: _Session) -> str:
    return next((message.text for message in reversed(session.history) if message.role == "learner"), "")


class RealtimeCompanionService:
    def __init__(self, *, companion: CompanionService, voice: RealtimeVoice | None, gate: RealtimeGate,
                 verifier: TokenVerifier, policy: RealtimePolicy,
                 session_events: SessionEventsService | None = None, pronunciation=None, signals=None,
                 consent=None, activity=None, transcripts=None, lessons=None, tasks=None, scores=None,
                 learning_log=None, activity_tools: ActivityTools | None = None):
        self.learning_log = learning_log  # the learning log (activity module); None = not recording
        self.activity_tools = activity_tools
        # (user, day) -> today's plan items as JSON-ready dicts; None when not wired.
        self.tasks = tasks
        self.scores = scores
        # (user_id, language_code, support_language_code) -> LessonMenu | None; None when switched off.
        self.lessons = lessons
        self.consent = consent
        self.transcripts = transcripts
        self.activity = activity
        self.pronunciation = pronunciation
        self.signals = signals
        self.companion = companion
        self.voice = voice
        self.gate = gate
        self.verifier = verifier
        self.policy = policy
        self.session_events = session_events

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
        if not await self._has_consent(user):
            await self._refuse(channel, 4403, "voice_consent_required",
                               "Allow voice processing in Profile to talk with the agent.")
            return
        budget = self.gate.acquire(user.id)
        if budget is None:
            await self._refuse(channel, 4429, "realtime_limit",
                               "You have reached the realtime limit for now. Try the regular conversation.")
            return
        session = None
        try:
            try:
                prepared = await asyncio.to_thread(self.companion.prepare, user, start.entry, start.library_item_id,
                    start.segment_id, start.topic_id,
                    **({"scenario_id": start.scenario_id, "swap_roles": start.swap_roles} if start.scenario_id else {}))
            except SpeakingPracticeError as exc:
                await self._refuse(channel, 4400, exc.code, str(exc))
                return
            session = _Session(user=user, prepared=prepared, day=start.day, started=time.monotonic(),
                               transient=prepared.focused,
                               score_speech=bool(self.pronunciation is not None
                                                 and self.pronunciation.supports(prepared.ticket.language_code)))
            if prepared.ticket.scenario_id:
                self._log_roleplay(session, prepared.ticket.scenario_id, prepared.ticket.swap_roles)
            session.recurring_errors = await self._recurring_errors(user, prepared.ticket.language_code)
            session.keep_transcripts = await self._may_keep_transcripts(user)
            if session.keep_transcripts:
                session.past_turns = await self._past_turns(user, prepared.ticket.language_code)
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
            excerpt=ticket.excerpt,
            support_language=ticket.support_language_code, recurring_errors=session.recurring_errors,
            past_turns=session.past_turns,
            offer_tasks=self.tasks is not None and ticket.entry == CompanionEntry.HOME and not session.transient)
        from app.modules.learning.domain.roleplay import roleplay_instruction
        instruction += roleplay_instruction(ticket.scenario_id, ticket.swap_roles)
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
                                 "language_code": ticket.language_code, "topic": ticket.topic})
        upstream = asyncio.create_task(self._from_learner(channel, connection, session))
        downstream = asyncio.create_task(self._from_provider(channel, connection, session))
        watcher = asyncio.create_task(self._watch_consent(session))
        try:
            done, _ = await asyncio.wait({upstream, downstream, watcher}, timeout=budget,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                session.end_reason = session.end_reason or "time_limit"
        finally:
            for task in (upstream, downstream, watcher):
                task.cancel()
            await asyncio.gather(upstream, downstream, watcher, return_exceptions=True)
            await connection.close()
        self._flush_turn(session)
        finished = await self._finish(session)
        await self._safe(channel.send_json({"type": "ended", "reason": session.end_reason or "ended",
                                            **({"summary": self._summary(session)} if session.learner_turns else {}),
                                            "follow_ups": [item.model_dump(mode="json")
                                                           for item in (finished.follow_ups if finished else [])],
                                            **({"analysis": session.analysis} if session.analysis else {})}))
        await self._safe(channel.close(1000))
        self._trace(session)

    async def _watch_consent(self, session: _Session) -> None:
        """Audio stops soon after the learner revokes; a consent that cannot be read counts as not given."""
        while True:
            await asyncio.sleep(CONSENT_RECHECK_S)
            if not await self._has_consent(session.user):
                session.score_speech = False  # the turn in progress must not go to Azure
                session.end_reason = session.end_reason or "consent_revoked"
                return

    async def _from_learner(self, channel: ClientChannel, connection: RealtimeConnection, session: _Session) -> None:
        while True:
            kind, data = await channel.receive()
            if kind == "closed":
                session.end_reason = session.end_reason or "learner_left"
                return
            if kind == "text":
                action = _client_action(data)
                if action == "end":
                    session.end_reason = session.end_reason or "learner_ended"
                    return
                if action in ("explain", "natural") and session.help_requests < 20:
                    session.help_requests += 1
                    if action == "explain":
                        session.explain_pending = True
                    else:
                        session.natural_pending = True
                    await connection.send_text(await self._explain_cue(session) if action == "explain" else NATURAL_CUE)
                if action == "suggest" and session.help_requests < 20:
                    session.help_requests += 1
                    session.suggest_pending = True
                    await connection.send_text(SUGGEST_CUE)
                if action == "help" and session.help_requests < 20:
                    session.help_requests += 1
                    session.help_level = min(session.help_level + 1, 3)  # one step per tap
                    cue = HELP_CUES[session.help_level]
                    if session.transient:
                        words = json.dumps([item.text for item in session.prepared.ticket.items], ensure_ascii=False)
                        cue += (" For this hint, help the learner use one of the selected words (data): " + words
                                + ". Put that exact word in show_hint.words and use it in the frame and model answer.")
                    await connection.send_text(cue)
                continue  # other control text is ignored
            if not valid_audio_frame(data):
                session.end_reason = "invalid_audio"
                return
            session.audio_in_s += len(data) / 2 / INPUT_SAMPLE_RATE
            session.audio.add(data)  # memory only, bounded; dropped after each turn
            await connection.send_audio(data)

    async def _from_provider(self, channel: ClientChannel, connection: RealtimeConnection, session: _Session) -> None:
        language = session.prepared.ticket.language_code
        try:
            async for event in connection.events():
                if isinstance(event, AudioOut):
                    if event.sample_rate != session.output_rate:
                        # Binary frames carry no header: say the format before the first one, and on change.
                        session.output_rate = event.sample_rate
                        await channel.send_json({"type": "audio_format", "sample_rate": event.sample_rate,
                                                 "encoding": "pcm_s16le", "channels": 1})
                    session.audio_out_s += len(event.pcm) / 2 / event.sample_rate
                    await channel.send_bytes(event.pcm)
                elif isinstance(event, TranscriptPiece):
                    text = clean_transcript(event.text) if event.role == "companion" else event.text
                    if event.role == "learner" and not session.learner_turn:
                        # Barge-in can arrive before the companion's turn-complete event.
                        self._note_support(session, "".join(session.companion_turn))
                        session.turn_occurred_at = datetime.now(UTC)
                        if session.keep_transcripts:
                            # The agent turn this learner turn answers, and the help reached before it.
                            session.turn_prompt = " ".join("".join(session.companion_turn).split()) or next(
                                (message.text for message in reversed(session.history) if message.role == "companion"),
                                "")
                            session.turn_help_level = session.help_level
                        session.help_level = 0  # a new question starts the ladder again
                        session.explain_asked = False
                        session.turn_assistance = list(session.assisted_ids)
                        session.turn_examples_seen = len(session.examples)
                        session.turn_support_truncated = session.support_truncated
                    if event.role == "companion" and session.learner_turn and session.turn_audio is None:
                        session.turn_audio = session.audio.take()  # the learner has finished: keep only their part
                    (session.learner_turn if event.role == "learner" else session.companion_turn).append(text)
                    if event.role == "learner" and says_stuck("".join(session.learner_turn), language):
                        session.help_level = 3  # they said they do not know: a hint may show the example
                    if event.role == "learner" and not session.explain_asked and session.help_requests < 20                             and asks_to_explain("".join(session.learner_turn), language):
                        # They asked why in words: the same as pressing Explain, once per turn.
                        session.explain_asked = session.explain_pending = True
                        session.help_requests += 1
                        await connection.send_text(await self._explain_cue(session))
                    if text:
                        await channel.send_json({"type": "transcript", "role": event.role, "text": text})
                elif isinstance(event, ToolCall):
                    await self._tool_call(channel, connection, session, event)
                elif isinstance(event, Interrupted):
                    if session.tracks:
                        self._flush_turn(session)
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

    async def _explain_cue(self, session: _Session) -> str:
        """The Explain cue; when approved lessons are switched on it also lists the points the agent may name."""
        if self.lessons is None:
            return EXPLAIN_CUE
        if session.lesson_menu is None:
            ticket = session.prepared.ticket
            try:
                session.lesson_menu = await asyncio.to_thread(
                    self.lessons, ticket.user_id, ticket.language_code, ticket.support_language_code) or False
            except Exception as exc:
                logger.warning("approved lessons unavailable error=%s", type(exc).__name__)
                session.lesson_menu = False
        return EXPLAIN_CUE + session.lesson_menu.cue() if session.lesson_menu else EXPLAIN_CUE

    async def _tool_call(self, channel: ClientChannel, connection: RealtimeConnection, session: _Session,
                         call: ToolCall) -> None:
        """Validate a function call like the turn-based contract; only valid content reaches the learner.

        Every call gets a response: arguments of the wrong type are refused instead of stalling the
        conversation (Codex review, 2026-11-05).
        """
        try:
            response = await self._handle_tool(channel, session, call)
        except (TypeError, ValueError, AttributeError) as exc:
            logger.warning("realtime tool arguments rejected tool=%s error=%s", call.name, type(exc).__name__)
            response = {"error": "invalid arguments"}
        if response.get("shown") is False and "error" not in response:
            session.rejected_calls += 1
        await connection.send_tool_response(call.id, call.name, response)

    async def _handle_tool(self, channel: ClientChannel, session: _Session, call: ToolCall) -> dict:
        ticket = session.prepared.ticket
        args = call.args if isinstance(call.args, dict) else {}
        learner_said = " ".join("".join(session.learner_turn).split()) or _last_learner(session)
        response: dict = {"shown": False}
        if call.name == "show_hint":
            words = args.get("words")
            items = hint_items([word for word in words if isinstance(word, str)] if isinstance(words, list) else [],
                               ticket.items)
            # The server owns the ladder; a hint nobody asked for stays at the first step.
            level = max(1, session.help_level)
            fields = hint_fields_for_level(level, {key: _text(args.get(key)) for key in (
                "question", "frame", "frame_reason", "model_sentence")})
            if fields["question"] and valid_hint(question=fields["question"], frame=fields["frame"],
                                                frame_reason=fields["frame_reason"],
                                                model_sentence=fields["model_sentence"],
                                                language_code=ticket.language_code):
                await channel.send_json({"type": "hint", "level": level, **fields, "items": [
                    {"id": item.item_id, "text": item.text, "meaning": item.meaning} for item in items]})
                response, session.hints = {"shown": True, "words_shown": [item.text for item in items]}, session.hints + 1
                session.reuse_words.extend(item.text for item in items if item.text not in session.reuse_words)
                if session.tracks:
                    session.assisted_ids.update(UUID(item.item_id) for item in items)
                for text in fields.values():
                    self._note_support(session, text)
        elif call.name == "show_suggestions":
            items = valid_suggestions(args.get("suggestions"), ticket.language_code) if session.suggest_pending else []
            if items:
                session.suggest_pending = False
                await channel.send_json({"type": "suggestions", "items": items})
                response, session.suggestions = {"shown": True}, session.suggestions + 1
                for item in items:
                    self._note_support(session, item["sentence"])
        elif call.name == "explain_grammar":
            lesson = session.lesson_menu.card(args.get("grammar_point"))                 if session.explain_pending and session.lesson_menu else None
            shown = None if lesson else valid_grammar_explanation(args.get("explanation"), args.get("example"), ticket.language_code) \
                if session.explain_pending else None
            if lesson:
                # The agent only named a point; what the learner reads is the lesson the owner approved for it.
                session.explain_pending = False
                await channel.send_json({"type": "grammar", **lesson})
                response = {"shown": True}
                self._note_support(session, lesson["example"])
            elif shown:
                session.explain_pending = False
                await channel.send_json({"type": "grammar", "explanation": shown[0], "example": shown[1],
                                         "unverified": True})  # AI-written, not from a checked grammar entry
                response = {"shown": True}
                self._note_support(session, shown[1])
        elif call.name == "show_natural":
            items = valid_suggestions(args.get("options"), ticket.language_code) if session.natural_pending else []
            if items:
                session.natural_pending = False
                await channel.send_json({"type": "natural", "items": items})
                response = {"shown": True}
                for item in items:
                    self._note_support(session, item["sentence"])
        elif call.name in ("note_interest", "note_goal"):
            # Quiet notes for personalization: a closed code or nothing, never shown to the learner.
            kind = "topic" if call.name == "note_interest" else "goal"
            noted = valid_signal(kind, args.get("topic" if kind == "topic" else "goal"))
            response = {"noted": noted is not None}
            if noted is not None:
                bucket = session.interests if kind == "topic" else session.goals
                if noted[1] not in bucket:
                    bucket.append(noted[1])
        elif call.name == "show_correction":
            quote, suggestion, note = (_text(args.get(key)) or "" for key in ("quote", "suggestion", "note"))
            if valid_correction(quote=quote, suggestion=suggestion, note=note, learner_said=learner_said):
                await channel.send_json({"type": "correction", "quote": quote, "suggestion": suggestion,
                                         "note": note})
                response, session.corrections = {"shown": True}, session.corrections + 1
                kind = valid_error_type(args.get("error_type"))
                if kind and kind not in session.error_codes:
                    session.error_codes.append(kind)  # the kind only, unless the learner allowed transcripts
                if session.keep_transcripts:
                    self._keep_correction(session, {"quote": quote, "suggestion": suggestion, "note": note or None,
                                                    "error_type": kind})
                self._note_support(session, suggestion)
        elif call.name == "show_tasks":
            response = await self._show_tasks(channel, session)
        elif call.name == "start_roleplay":
            scenario = find_scenario(_text(args.get("scenario")))
            if scenario is not None:
                await channel.send_json({"type": "roleplay", "title": scenario.title[1 if session.prepared.ticket.support_language_code == "vi" else 2 if session.prepared.ticket.support_language_code == "zh" else 0]})
                response = {"started": True, "instruction": roleplay_instruction(scenario.id, args.get("swap_roles") is True)}
                self._log_roleplay(session, scenario.id, args.get("swap_roles") is True)
            else:
                response = {"started": False}
        elif call.name == "offer_activity":
            kind = args.get("kind")
            if kind in ("review", "grammar", "notebook"):
                await channel.send_json({"type": "offer", "kind": kind})
                response = {"shown": True}
        elif call.name == "lookup_word":
            response = await self._lookup(channel, session, _text(args.get("word")), learner_said)
        elif call.name == "get_recent_activity":
            response = await self._recent_activity(session, args)
        elif call.name == "create_study_request":
            response = await self._create_study_request(session, args)
        else:
            response = {"error": "unknown function"}
        return response

    def _log_roleplay(self, session: _Session, scenario_id: str, swap_roles: bool) -> None:
        if self.learning_log is None:
            return
        ticket = session.prepared.ticket
        log_activity(self.learning_log, user_id=session.user.id, language_code=ticket.language_code,
                     client_event_id=f"roleplay:{session.id}:{scenario_id}", kind="roleplay", outcome="done",
                     source_type="agent_session", source_id=str(session.id),
                     detail={"scenario": scenario_id, "swap_roles": swap_roles})

    async def _recent_activity(self, session: _Session, args: dict) -> dict:
        """Read: the learner's latest results in the language of this conversation, short and capped."""
        if self.activity_tools is None:
            return {"found": False}
        limit = args.get("limit")
        limit = min(max(limit, 1), MAX_ACTIVITY_ROWS) if isinstance(limit, int) and not isinstance(limit, bool) \
            else MAX_ACTIVITY_ROWS
        kind = args.get("kind") if isinstance(args.get("kind"), str) else None
        try:
            rows = await asyncio.wait_for(asyncio.to_thread(
                self.activity_tools.recent, session.user.id, session.prepared.ticket.language_code,
                kind=kind, limit=limit), LOOKUP_TIMEOUT_S)
        except Exception as exc:
            logger.warning("recent activity unavailable error=%s", type(exc).__name__)
            return {"found": False}
        return {"found": bool(rows), "activity": rows[:limit]}

    async def _create_study_request(self, session: _Session, args: dict) -> dict:
        """Action: ask the learner to practise one grammar point or word again. The server checks it exists."""
        kind, item = args.get("kind"), _text(args.get("item"))
        if (self.activity_tools is None or kind not in ("grammar_redo", "word_review") or item is None
                or len(item) > 120 or session.study_requests >= MAX_STUDY_REQUESTS_PER_SESSION):
            return {"created": False}
        reason = _text(args.get("reason"))
        ticket = session.prepared.ticket
        try:
            outcome = await asyncio.wait_for(asyncio.to_thread(
                self.activity_tools.create_request, session.user.id, ticket.language_code,
                ticket.support_language_code, kind=kind, item_id=item, reason=reason[:300] if reason else None),
                LOOKUP_TIMEOUT_S)
        except Exception as exc:
            logger.warning("study request unavailable error=%s", type(exc).__name__)
            return {"created": False}
        if outcome == "created":
            session.study_requests += 1
        return {"created": outcome == "created", "already_open": outcome == "exists"}

    async def _show_tasks(self, channel: ClientChannel, session: _Session) -> dict:
        if self.tasks is None or session.tasks_shown:
            return {"shown": False}
        session.tasks_shown = True
        try:
            items = await asyncio.wait_for(asyncio.to_thread(self.tasks, session.user, session.day), LOOKUP_TIMEOUT_S * 2)
        except Exception as exc:
            logger.warning("realtime tasks unavailable error=%s", type(exc).__name__)
            return {"shown": False}
        await channel.send_json({"type": "tasks", "items": items})
        return {"shown": True, "tasks": [item["kind"] for item in items]}

    async def _lookup(self, channel: ClientChannel, session: _Session, word: str | None, learner_said: str) -> dict:
        ticket = session.prepared.ticket
        lookup = self.companion.word_lookup
        allowed = lookup_word_allowed(word, learner_said, ticket.items, ticket.language_code)
        if lookup is None or allowed is None:
            return {"found": False}
        try:
            found = await asyncio.wait_for(asyncio.to_thread(lookup.lookup, allowed, language_code=ticket.language_code),
                                           LOOKUP_TIMEOUT_S)
            entries = [entry for entry in found if entry.senses][:2]
        except Exception as exc:
            logger.warning("realtime lookup unavailable error=%s", type(exc).__name__)
            return {"found": False}
        if not entries:
            return {"found": False}
        await channel.send_json({"type": "looked_up", "word": allowed, "entries": [{
            "headword": entry.headword,
            "senses": [{"text": sense.text, "part_of_speech": sense.part_of_speech} for sense in entry.senses[:3]],
            "source_name": entry.source_name, "source_license": entry.source_license, "source_url": entry.source_url,
        } for entry in entries]})
        # The model sees the dictionary text as data in the function response.
        return {"found": True, "entries": [{"headword": entry.headword[:60],
                                            "senses": [sense.text[:120] for sense in entry.senses[:3]]}
                                           for entry in entries]}

    @staticmethod
    def _summary(session: _Session) -> dict:
        """Counts and word names only: no speech, no scores, nothing stored."""
        return {"spoken_turns": session.learner_turns, "corrections": session.corrections,
                "hints": session.hints, "suggestions": session.suggestions,
                "words_to_reuse": session.reuse_words[:6],
                **({"error_types": list(session.error_codes),
                    "grammar_notes": grammar_notes(session.error_codes, session.prepared.ticket.language_code,
                                                   session.prepared.ticket.support_language_code)}
                   if session.error_codes else {}),
                **({"weak_words": weak} if (weak := weak_words(session.pron_results)) else {})}

    def _flush_turn(self, session: _Session) -> None:
        said = " ".join("".join(session.learner_turn).split())
        reply = " ".join("".join(session.companion_turn).split())
        audio = session.turn_audio if session.turn_audio is not None else session.audio.take()
        session.turn_audio = None
        kept = self._keep_turn(session, said) if said else None
        if said:
            self._observe_turn(session, audio, said, kept)
        if said:
            session.learner_turns += 1
            if session.tracks and len(session.analysis_turns) < 40:
                session.analysis_turns.append(LearnerTurn(
                    text=clip_message(said), assisted_ids=session.turn_assistance,
                    occurred_at=session.turn_occurred_at,
                    examples_seen=session.turn_examples_seen,
                    truncated=len(said) > 300 or session.turn_support_truncated,
                ))
            session.history.append(CompanionMessage(role="learner", text=clip_message(said)))
        if reply:
            self._note_support(session, reply)
            session.history.append(CompanionMessage(role="companion", text=clip_message(reply)))
            session.turns += 1
        session.history = session.history[-MAX_HISTORY_MESSAGES:]
        session.learner_turn, session.companion_turn = [], []

    @staticmethod
    def _keep_turn(session: _Session, said: str) -> KeptTurn | None:
        if not session.keep_transcripts or len(session.kept_turns) >= MAX_KEPT_TURNS:
            session.pending_corrections = []
            return None
        kept = KeptTurn(turn_index=len(session.kept_turns), learner_text=said, agent_text=session.turn_prompt,
                        assistance_level=session.turn_help_level,
                        occurred_at=session.turn_occurred_at or datetime.now(UTC),
                        grammar_errors=session.pending_corrections[:10])
        session.kept_turns.append(kept)
        session.pending_corrections, session.turn_prompt, session.turn_help_level = [], "", 0
        return kept

    @staticmethod
    def _keep_correction(session: _Session, correction: dict) -> None:
        """A correction belongs to the learner turn it quotes: the one still being spoken, or the last one."""
        if session.learner_turn:
            session.pending_corrections.append(correction)
        elif session.kept_turns and len(session.kept_turns[-1].grammar_errors) < 10:
            session.kept_turns[-1].grammar_errors.append(correction)

    def _note_support(self, session: _Session, text: str | None) -> None:
        if not session.tracks or not text:
            return
        if len(text) > 300 or len(session.examples) >= 80:
            session.support_truncated = True
        if len(session.examples) < 80:
            session.examples.append(clip_message(text))
        ticket = session.prepared.ticket
        for item in ticket.items:
            if any(contains_form(text, form, ticket.language_code) for form in item.forms):
                session.assisted_ids.add(UUID(item.item_id))

    def _observe_turn(self, session: _Session, audio: tuple[bytes, bool], said: str,
                      kept: KeptTurn | None = None) -> None:
        """What one turn tells about how the learner speaks (counts only), and, when Azure can score the
        language, start scoring it in the background; the conversation never waits for it."""
        pcm, truncated = audio
        language = session.prepared.ticket.language_code
        units = turn_units(said, language)
        session.turn_sizes.append(units)
        clip = trim_to_speech(SpeechAudio(pcm))
        # A long turn, or one whose start was cut off, would not match the words: do not judge it.
        if clip is None or clip.duration_ms > MAX_TURN_AUDIO_MS or (truncated and len(clip.pcm) >= len(pcm) - 6400):
            return
        session.speech_ms += clip.duration_ms
        session.speech_units += units
        if session.score_speech and len(session.pron_tasks) < MAX_SCORED_TURNS and len(said) <= MAX_TURN_TEXT_CHARS:
            session.pron_tasks.append(asyncio.get_running_loop().create_task(
                self._assess(session, clip, said, language, kept)))

    async def _assess(self, session: _Session, clip: SpeechAudio, said: str, language: str,
                      kept: KeptTurn | None = None) -> None:
        try:
            result = await asyncio.to_thread(self.pronunciation.assess, clip, reference_text=said,
                                             language_code=language)
        except (NoSpeechDetected, SpeechProviderFailure):
            return
        except Exception as exc:
            logger.warning("conversation pronunciation unavailable error=%s", type(exc).__name__)
            return
        session.pron_results.append(result)
        if kept is not None:
            kept.pronunciation = result

    async def _has_consent(self, user) -> bool:
        if self.consent is None:
            return False
        try:
            return bool(await asyncio.to_thread(self.consent.has_consent, user.id))
        except Exception as exc:
            logger.warning("voice consent unavailable error=%s", type(exc).__name__)
            return False  # no answer is not a yes

    async def _may_keep_transcripts(self, user) -> bool:
        if self.transcripts is None:
            return False
        try:
            return bool(await asyncio.to_thread(self.transcripts.may_keep, user.id))
        except Exception as exc:
            logger.warning("transcript consent unavailable error=%s", type(exc).__name__)
            return False  # no answer is not a yes

    async def _past_turns(self, user, language_code: str) -> list[dict]:
        try:
            return list(await asyncio.to_thread(self.transcripts.recent, user.id, language_code=language_code))
        except Exception as exc:
            logger.warning("earlier transcripts unavailable error=%s", type(exc).__name__)
            return []

    async def _keep_transcripts(self, session: _Session) -> None:
        """FR-3.11: hand the turns over once; the learner module stores them only if both consents still stand."""
        turns, session.kept_turns = session.kept_turns, []
        if not turns or self.transcripts is None:
            return
        ticket = session.prepared.ticket
        try:
            await asyncio.to_thread(
                self.transcripts.keep, session.user.id, session_id=session.id, language_code=ticket.language_code,
                library_item_id=ticket.library_item_id, topic=ticket.topic, turns=turns)
        except Exception as exc:
            logger.warning("transcripts could not be kept error=%s", type(exc).__name__)

    async def _finish_scoring(self, session: _Session) -> None:
        if session.pron_tasks:
            _, pending = await asyncio.wait(session.pron_tasks, timeout=8 if session.consented else 0)
            for task in pending:
                task.cancel()
        if not session.consented:
            session.pron_results.clear()
        session.audio.clear()
        session.turn_audio = None

    async def _recurring_errors(self, user, language_code: str) -> list[str]:
        if self.signals is None:
            return []
        try:
            return await asyncio.to_thread(self.signals.recurring, user.id, language_code=language_code)
        except Exception as exc:
            logger.warning("recurring error kinds unavailable error=%s", type(exc).__name__)
            return []

    async def _remember_signals(self, session: _Session) -> None:
        """Closed-code personalization signals only: error kinds, interests, goals, pace and turn length."""
        language = session.prepared.ticket.language_code
        found = [("error_type", code) for code in session.error_codes]
        found += [("topic", code) for code in session.interests] + [("goal", code) for code in session.goals]
        pace = pace_code(session.speech_units, session.speech_ms, language)
        length = turn_length_code(session.turn_sizes, language)
        found += [("pace", pace)] if pace else []
        found += [("turn_length", length)] if length else []
        if self.signals is None or not found:
            return
        try:
            await asyncio.to_thread(self.signals.record, session.user.id, language_code=language, signals=found)
        except Exception as exc:
            logger.warning("signals could not be remembered error=%s", type(exc).__name__)

    async def _finish(self, session: _Session):
        # Revoking consent stops analysis, scoring and remembering, even for a conversation already running.
        session.consented = await self._has_consent(session.user)
        await self._finish_scoring(session)
        if session.consented:
            await self._remember_signals(session)
            await self._keep_transcripts(session)
            await asyncio.to_thread(record_pronunciation, self.scores, session.user.id,
                                    language_code=session.prepared.ticket.language_code, source="conversation",
                                    results=list(session.pron_results))
            if session.learner_turns:
                record_activity(self.activity, session.user.id, language_code=session.prepared.ticket.language_code,
                                source="conversation", seconds=int(time.monotonic() - session.started),
                                turns=session.learner_turns, reuse_words=session.reuse_words[:6])
                log_activity(self.learning_log, user_id=session.user.id,
                             language_code=session.prepared.ticket.language_code,
                             client_event_id=f"speaking_session:{session.id}", kind="speaking_session",
                             outcome="done", source_type="agent_session", source_id=str(session.id),
                             detail={"turns": session.learner_turns, "channel": "voice",
                                     "seconds": int(time.monotonic() - session.started),
                                     "corrections": session.corrections})
        session.kept_turns = []  # without consent at the end nothing of them is kept
        if session.consented and self.session_events is not None and session.analysis_turns \
                and session.end_reason not in {"policy", "invalid_audio"}:
            try:
                data = await asyncio.wait_for(asyncio.to_thread(self._analysis_text, session), timeout=5)
                if data is None:
                    pass  # No saved word was said: nothing to check and no model call.
                else:
                    session.analysis = await asyncio.wait_for(
                        asyncio.to_thread(self.session_events.submit, data), timeout=5,
                    )
            except asyncio.TimeoutError:
                # The thread may still complete. Poll this ID rather than claim failure or enqueue again.
                session.analysis = {"session_id": str(session.id), "status": "queued"}
            except Exception:
                logger.warning("speaking analysis context could not be submitted")
                session.analysis = {"session_id": str(session.id), "status": "unavailable"}
        if session.transient:
            return CompanionFinishView()
        try:
            return await asyncio.to_thread(self.companion.end_conversation, session.user, session.prepared,
                                           list(session.history), session.day)
        except Exception as exc:
            logger.warning("realtime end of conversation failed error=%s", type(exc).__name__)
            return None

    def _analysis_text(self, session: _Session) -> SessionText | None:
        """The words to check: the selected ones plus every other saved word the learner said."""
        ticket = session.prepared.ticket
        selected = [LearnedItem(item.item_id, item.text, "vocabulary", item.meaning, "selected", tuple(item.forms))
                    for item in ticket.items] if session.transient else []
        catalog = self.companion.target_catalog
        try:
            saved = list(catalog.saved_items(session.user.id, language_code=ticket.language_code,
                                             support_language_code=ticket.support_language_code)) if catalog else []
        except Exception:
            if not selected:
                raise
            logger.warning("saved words could not be read; checking only the selected words")
            saved = []
        targets = saved_word_targets(saved, session.analysis_turns, ticket.language_code, selected=selected)
        if not targets:
            return None
        return SessionText(
            id=session.id, user_id=session.user.id, language_code=ticket.language_code,
            library_item_id=ticket.library_item_id,
            context_key=("video:" + str(ticket.library_item_id) if ticket.library_item_id
                         else "home:" + ticket.topic[:100].casefold()),
            ended_at=datetime.now(UTC),
            targets=[SelectedWord(concept_id=UUID(item.concept_id), text=item.text, meaning=item.meaning,
                                  forms=list(item.forms)) for item in targets],
            turns=turns_with_server_support(session.analysis_turns, session.examples, targets,
                                            ticket.language_code),
            examples=session.examples,
        )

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
            "companion_realtime_trace entry=%s language=%s end=%s breach=%s turns=%s hints=%s corrections=%s "
            "rejected_calls=%s help=%s audio_in_s=%.1f audio_out_s=%.1f session_s=%.1f model=%s prompt=%s",
            session.prepared.ticket.entry.value, session.prepared.ticket.language_code, session.end_reason,
            session.breach, session.turns, session.hints, session.corrections, session.rejected_calls,
            session.help_requests, session.audio_in_s, session.audio_out_s,
            time.monotonic() - session.started, getattr(self.voice, "model_name", None), REALTIME_PROMPT_VERSION,
        )

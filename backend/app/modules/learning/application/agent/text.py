"""The agent's text channel: one turn per request, with a signed ticket instead of server storage.

Flow: start (entry point + selectors -> server-built context, opening turn, signed ticket) -> turn (WAV or typed
text + ticket -> the agent loop -> validated turn, synthesised reply, new ticket) -> finish. The loop is the
core's: the model either answers or calls one tool from the ToolRegistry (a dictionary lookup or a read of the
learner's own data), sees the result as data, and answers; at most two tool steps. Hesitation (only fillers, or
"I can't say it") raises the hint step like in the voice channel; a correction on an approved grammar point
becomes a `grammar_redo` study request. Audio stays transient. This is the channel the Flutter app uses
(`/learner/me/companion/*`) and the web's fallback when the microphone or live voice is unavailable.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import secrets
from dataclasses import replace
from datetime import UTC, date, datetime
from functools import wraps
from uuid import UUID

from app.modules.activity.contracts import log_activity
from app.modules.learning.application.agent.choices import opening_choices, starts_open
from app.modules.learning.application.agent.context import ContextBuilder, practice_lines
from app.modules.learning.application.agent.ports import (
    CompanionTicket,
    CompanionTicketCodec,
    DictionaryWord,
    InvalidCompanionTicket,
    LookupRecorder,
    SpeechSynthesisUnavailable,
    SpeechSynthesizer,
)
from app.modules.learning.application.agent.prompts import (
    COMPANION_SYSTEM_PROMPT,
    COMPANION_TOOLS_SECTION,
    CompanionAgentStep,
    CompanionTurnOutput,
    build_companion_turn_prompt,
    grammar_points_block,
    render_lookup_observation,
    render_tool_observation,
)
from app.modules.learning.application.agent.session import AgentSession
from app.modules.learning.application.agent.setup import EXPIRED, UNAVAILABLE, ConversationSetup, PreparedConversation
from app.modules.learning.application.agent.tools import ToolRegistry
from app.modules.learning.application.agent.trace import CompanionTrace, traced
from app.modules.learning.application.agent.views import (
    CompanionChoiceView,
    CompanionAudioView,
    CompanionCorrectionView,
    CompanionFinishView,
    CompanionFrameView,
    CompanionHintsView,
    CompanionItemView,
    CompanionPracticeSuggestionView,
    CompanionSenseView,
    CompanionStudyRequestView,
    CompanionTurnView,
    CompanionWordView,
)
from app.modules.learning.application.conversation_pronunciation import (
    MAX_SCORED_TURNS, MAX_TURN_AUDIO_MS, MAX_TURN_TEXT_CHARS, weak_words,
)
from app.modules.learning.application.session_events import LearnerTurn, SelectedWord, SessionText
from app.modules.learning.application.shadowing import provider_failure_error
from app.modules.learning.application.speaking_activity import record_activity
from app.modules.learning.application.speaking_ports import (
    NoSpeechDetected,
    SpeakingPracticeError,
    SpeechProviderFailure,
    StructuredTextModel,
)
from app.modules.learning.application.speech_transcription import SpeechTranscriber
from app.modules.learning.application.spoken_words import saved_word_targets, turns_with_server_support
from app.modules.learning.domain.companion import (
    MAX_HISTORY_MESSAGES,
    MAX_TURNS,
    CompanionItem,
    CompanionMessage,
    CompanionNext,
    clip_message,
    level_policy,
    lookup_word_allowed,
    reply_in_learning_script,
    reply_within_policy,
)
from app.modules.learning.domain.realtime import filler_only, says_stuck
from app.modules.learning.domain.roleplay import roleplay_instruction
from app.modules.learning.domain.speaking import HintMatcher, is_grounded_quote, spoken_unit_count, used_hint_ids
from app.modules.learning.domain.speech_audio import SpeechAudio, voice_activity
from app.platform.llm.usage import usage_scope

logger = logging.getLogger(__name__)

MODEL_ATTEMPTS = 2
MAX_TOOL_STEPS = 2
MAX_TYPED_CHARS = 300
_ADDED_TO_NOTEBOOK = {"vi": "Mình đã thêm điểm ngữ pháp này vào Sổ tay để bạn luyện lại.",
                      "zh": "我把这个语法点加到你的笔记本里了，方便你再练习。",
                      "en": "I added this grammar point to your notebook so you can practise it again."}


class CompanionTurnRejected(Exception):
    """The model turn failed validation; never shown to the learner."""


def _spent_on_video(method):
    """M1 S7: model calls of a conversation are logged against its Library item (cost per session)."""
    @wraps(method)
    def scoped(self, session, *args, **kwargs):
        with usage_scope("companion", session.ticket.library_item_id):
            return method(self, session, *args, **kwargs)
    return scoped


def _run(coroutine):
    """The registry is shared with the voice channel (async); the text channel runs in a worker thread."""
    return asyncio.run(coroutine)


class TextChannel(ConversationSetup):
    def __init__(self, *, model: StructuredTextModel | None, transcriber: SpeechTranscriber | None,
                 synthesizer: SpeechSynthesizer | None, tickets: CompanionTicketCodec | None,
                 lookups: LookupRecorder | None = None, practice=None, consent=None, session_events=None,
                 pronunciation=None, activity=None, learning_log=None, facts=None,
                 context_builder: ContextBuilder | None = None, enabled: bool = True, **setup):
        super().__init__(**setup)
        self.model = model
        self.transcriber = transcriber
        self.synthesizer = synthesizer
        self.tickets = tickets
        self.lookups = lookups
        # The Flutter session summary still counts companion turns about a video from the practice log (write only).
        self.practice = practice
        self.consent, self.session_events = consent, session_events
        self.pronunciation, self.activity = pronunciation, activity
        self.learning_log = learning_log  # the learning log (activity module); None = not recording
        self.enabled = enabled  # channel configuration: "text" in AGENT_CHANNELS
        self.facts = facts
        if context_builder is not None:
            self.context_builder = context_builder  # shared across requests, so its short cache is used

    @property
    def facts(self):
        return self._facts

    @facts.setter
    def facts(self, value) -> None:
        self._facts = value
        self.context_builder = ContextBuilder(value)

    @property
    def tools(self) -> ToolRegistry:
        return ToolRegistry(facts=self.facts, word_lookup=self.word_lookup, lookups=self.lookups,
                            learning_log=self.learning_log)

    # --- Start -----------------------------------------------------------------------------

    def start(self, user, entry, library_item_id: UUID | None, segment_id: UUID | None = None,
              topic_id: UUID | None = None, scenario_id: str | None = None,
              swap_roles: bool = False) -> CompanionTurnView:
        self._require_consent(user.id)
        with traced("start", entry=entry.value) as trace:
            if not self.enabled or self.model is None or self.tickets is None or self.transcriber is None:
                raise SpeakingPracticeError(*UNAVAILABLE)
            with trace.timed("context"):
                prepared = self.prepare(user, entry, library_item_id, segment_id, topic_id,
                                        scenario_id=scenario_id, swap_roles=swap_roles)
            session = self._session(user, prepared.ticket)
            trace.language = session.ticket.language_code
            opens = starts_open(entry, library_item_id=library_item_id, segment_id=segment_id, topic_id=topic_id,
                                scenario_id=scenario_id)
            if opens:
                session.mode = "open"
            output, _ = self._model_turn(session, learner_said=None, trace=trace)
            self._require_consent(user.id)
            if session.ticket.scenario_id:
                self.tools.log_roleplay(session, session.ticket.scenario_id, session.ticket.swap_roles)
            view = self._respond(session, output, learner_said=None, trace=trace)
            if opens:
                view = view.model_copy(update={"choices": [CompanionChoiceView(**choice) for choice in opening_choices(
                    words=len(session.ticket.items) if prepared.focused else 0, context=session.context)]})
            _record(trace, view, session.ticket.language_code)
            return view

    # --- Finish ----------------------------------------------------------------------------

    def finish(self, user, token: str, *, day: date | None = None) -> CompanionFinishView:
        """The learner left: the conversation is closed and its follow-ups are added to today's plan."""
        with traced("finish") as trace:
            ticket = self._ticket(user, token)
            trace.entry, trace.language, trace.turn = ticket.entry.value, ticket.language_code, ticket.turn
            if not self.tickets.consume(ticket):
                raise SpeakingPracticeError(*EXPIRED)
            if not self._has_consent(user.id):
                return CompanionFinishView()
            if ticket.library_item_id is not None:
                self.recheck_owner(user, ticket.library_item_id)
            return CompanionFinishView(follow_ups=self.follow_ups_after(user, ticket, list(ticket.history), day),
                                       **self._finish_feedback(ticket))

    # --- Turn ------------------------------------------------------------------------------

    def turn(self, user, token: str, audio: SpeechAudio | None = None, *, text: str | None = None,
             day: date | None = None) -> CompanionTurnView:
        """One learner turn, spoken (WAV) or typed (when the microphone is unavailable)."""
        with traced("turn") as trace:
            ticket = self._ticket(user, token)
            self._require_consent(user.id)
            trace.entry, trace.language, trace.turn = ticket.entry.value, ticket.language_code, ticket.turn
            if not self.enabled or self.model is None or (audio is not None and self.transcriber is None):
                raise SpeakingPracticeError(*UNAVAILABLE)
            if ticket.turn >= MAX_TURNS:
                raise SpeakingPracticeError(*EXPIRED)
            said = self._typed(text) if audio is None else self._transcribe(audio, ticket, trace)
            if ticket.library_item_id is not None:
                with trace.timed("context"):
                    self.recheck_owner(user, ticket.library_item_id)
            # Proactive scaffolding: fillers only, or "I can't say it", raise the hint step for the same question.
            stalled = filler_only(said, ticket.language_code) or says_stuck(said, ticket.language_code)
            ticket = replace(ticket, hesitation=min(ticket.hesitation + 1, 3) if stalled else 0)
            session = self._session(user, ticket)
            session.learner_turn = [said]
            session.learner_spoke()
            output, looked_up = self._model_turn(session, learner_said=said, trace=trace)
            # Spend the ticket only once the turn succeeded, so a provider failure lets the
            # learner simply try again with the same ticket; a replayed ticket is refused.
            if not self.tickets.consume(ticket):
                raise SpeakingPracticeError(*EXPIRED)
            # A revocation while transcription/model work was in flight suppresses the result too.
            self._require_consent(user.id)
            observed = LearnerTurn(text=clip_message(said), occurred_at=datetime.now(UTC),
                                   examples_seen=len(ticket.examples), truncated=len(said) > 300)
            spoken_ms = voice_activity(audio).speech_ms if audio is not None else 0
            ticket = replace(ticket, observations=(*ticket.observations, observed),
                             weak_words=self._score_turn(ticket, audio, said) if audio is not None else ticket.weak_words,
                             speech_ms=min(600_000, ticket.speech_ms + spoken_ms))
            session.prepared = PreparedConversation(ticket=ticket, focused=session.transient)
            self._require_consent(user.id)
            view = self._respond(session, output, learner_said=said, trace=trace, looked_up=looked_up)
            if view.finished:
                view.follow_ups = self.follow_ups_after(user, ticket, [*ticket.history, CompanionMessage(
                    role="learner", text=said)], day)
            _record(trace, view, ticket.language_code)
            self._record_turn(session, view, typed=audio is None)
            return view

    def _typed(self, text: str | None) -> str:
        said = " ".join((text or "").split())
        if not said or len(said) > MAX_TYPED_CHARS:
            raise SpeakingPracticeError("invalid_input", "companion_text_invalid",
                                        "Type a short answer (up to 300 characters).")
        return said

    def _transcribe(self, audio: SpeechAudio, ticket: CompanionTicket, trace: CompanionTrace) -> str:
        if voice_activity(audio).speech_ms < 300:
            raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.")
        try:
            with trace.timed("transcribe"):
                return self.transcriber.transcribe(audio, language_code=ticket.language_code).text
        except NoSpeechDetected as exc:
            raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.") from exc
        except SpeechProviderFailure as exc:
            raise provider_failure_error(exc) from exc

    def _session(self, user, ticket: CompanionTicket) -> AgentSession:
        """The core's session for this request; what must last between turns travels in the signed ticket."""
        session = AgentSession(user=user, prepared=PreparedConversation(ticket=ticket), id=ticket.session_id,
                               history=list(ticket.history), redo_points=set(ticket.redo_points),
                               study_requests=len(ticket.redo_points))
        session.scaffolding.level = ticket.hesitation
        session.context = self.context_builder.build(user.id, ticket.language_code, ticket.support_language_code,
                                                     region_id=ticket.region_id)
        if self.facts is not None:
            try:
                session.lesson_menu = self.facts.grammar_menu(user.id, ticket.language_code,
                                                              ticket.support_language_code)
            except Exception as exc:
                logger.warning("approved lessons unavailable error=%s", type(exc).__name__)
        return session

    def _has_consent(self, user_id: UUID) -> bool:
        try:
            return self.consent is not None and self.consent.has_consent(user_id) is True
        except Exception:
            return False

    def _require_consent(self, user_id: UUID) -> None:
        if not self._has_consent(user_id):
            raise SpeakingPracticeError("conflict", "voice_consent_required",
                                        "Allow voice processing in Profile to talk with the agent.")

    def _score_turn(self, ticket: CompanionTicket, audio: SpeechAudio, text: str) -> tuple[str, ...]:
        assessor = self.pronunciation
        if assessor is None or not assessor.supports(ticket.language_code) or ticket.turn >= MAX_SCORED_TURNS \
                or audio.duration_ms > MAX_TURN_AUDIO_MS or len(text) > MAX_TURN_TEXT_CHARS:
            return ticket.weak_words
        try:
            result = assessor.assess(audio, reference_text=text, language_code=ticket.language_code)
            return tuple(dict.fromkeys([*ticket.weak_words, *weak_words([result])]))[:6]
        except Exception as exc:
            logger.warning("fallback pronunciation unavailable error=%s", type(exc).__name__)
            return ticket.weak_words

    def _finish_feedback(self, ticket: CompanionTicket) -> dict:
        if not self._has_consent(ticket.user_id):
            return {}
        feedback = {"weak_words": list(ticket.weak_words)}
        if not ticket.observations:
            return feedback
        record_activity(self.activity, ticket.user_id, language_code=ticket.language_code,
                        source="conversation", seconds=ticket.speech_ms // 1000,
                        turns=len(ticket.observations))
        log_activity(self.learning_log, user_id=ticket.user_id, language_code=ticket.language_code,
                     client_event_id=f"speaking_session:{ticket.session_id}", kind="speaking_session",
                     outcome="done", source_type="agent_session", source_id=str(ticket.session_id),
                     detail={"turns": len(ticket.observations), "seconds": ticket.speech_ms // 1000,
                             "channel": "text"})
        unavailable = {"session_id": str(ticket.session_id), "status": "unavailable"}
        if ticket.analysis_incomplete or self.session_events is None or self.target_catalog is None:
            return {**feedback, "analysis": unavailable}
        try:
            saved = self.target_catalog.saved_items(ticket.user_id, language_code=ticket.language_code,
                                                    support_language_code=ticket.support_language_code)
            targets = saved_word_targets(saved, ticket.observations, ticket.language_code)
            if targets:
                data = SessionText(id=ticket.session_id, user_id=ticket.user_id,
                    language_code=ticket.language_code, library_item_id=ticket.library_item_id,
                    context_key=("video:" + str(ticket.library_item_id) if ticket.library_item_id
                                 else "home:" + ticket.topic[:100].casefold()), ended_at=datetime.now(UTC),
                    targets=[SelectedWord(concept_id=UUID(word.concept_id), text=word.text,
                                          meaning=word.meaning, forms=list(word.forms)) for word in targets],
                    turns=turns_with_server_support(ticket.observations, ticket.examples, targets, ticket.language_code),
                    examples=list(ticket.examples))
                feedback["analysis"] = self.session_events.submit(data)
        except Exception as exc:
            logger.warning("fallback analysis unavailable error=%s", type(exc).__name__)
            feedback["analysis"] = unavailable
        return feedback

    def _record_turn(self, session: AgentSession, view: CompanionTurnView, *, typed: bool) -> None:
        """One learner turn in the learning log, and (for the Flutter session summary) a turn about this video."""
        ticket = session.ticket
        log_activity(self.learning_log, user_id=ticket.user_id, language_code=ticket.language_code,
                     client_event_id=f"speaking_turn:{ticket.session_id}:{view.turn}", kind="speaking_turn",
                     outcome="done", source_type="agent_session", source_id=str(ticket.session_id),
                     detail={"channel": "text", "typed": typed, "hint_level": ticket.hesitation,
                             "corrected": view.correction is not None})
        if self.practice is None or ticket.library_item_id is None:
            return
        try:
            self.practice.record_companion_turn(user_id=ticket.user_id, library_item_id=ticket.library_item_id,
                                                turn=ticket.turn + 1)
        except Exception as exc:
            logger.warning("companion turn not recorded error=%s", type(exc).__name__)

    # --- The agent loop ----------------------------------------------------------------------

    @_spent_on_video
    def _model_turn(self, session: AgentSession, *, learner_said: str | None,
                    trace: CompanionTrace) -> tuple[CompanionTurnOutput, tuple[str, list[DictionaryWord]] | None]:
        ticket = session.ticket
        prompt = build_companion_turn_prompt(
            learning_language=ticket.language_code, support_language=ticket.support_language_code,
            policy=level_policy(ticket.language_code, _declared_level(session)), topic=ticket.topic,
            topic_excerpt=None if ticket.region_lines else ticket.excerpt,
            region_excerpt=ticket.excerpt if ticket.region_lines else None,
            items=list(ticket.items), history=list(ticket.history), learner_said=learner_said,
            practice_lines=self._practice_lines(session), hesitation_level=ticket.hesitation,
            open_start=session.mode == "open" and learner_said is None,
        )
        prompt += roleplay_instruction(ticket.scenario_id, ticket.swap_roles)
        prompt += session.context.render() if session.context else ""
        prompt += grammar_points_block(session.lesson_menu or None)
        if learner_said is None or (self.word_lookup is None and self.facts is None):
            return self._turn_attempts(prompt, session, learner_said, trace), None
        for _ in range(MAX_TOOL_STEPS):
            step = self._agent_step(prompt, session, learner_said, trace)
            if step is None:
                break
            if step.action == "respond":
                return step.turn, None
            if step.action == "lookup_word":
                looked_up = self._lookup(session, step, learner_said, trace)
                if looked_up is None:
                    break
                prompt += render_lookup_observation(looked_up[0], looked_up[1], nonce=secrets.token_hex(6))
                return self._turn_attempts(prompt, session, learner_said, trace, after_lookup=True), looked_up
            observation = self._read(session, step, trace)
            if observation is None:
                break
            prompt += observation
        return self._turn_attempts(prompt, session, learner_said, trace), None

    def _agent_step(self, prompt: str, session: AgentSession, learner_said: str,
                    trace: CompanionTrace) -> CompanionAgentStep | None:
        """The model answers, looks up one word, or reads the learner's data. Any invalid step falls back to the
        plain turn (None). The model never chooses who, what language or what data source."""
        trace.model_attempts += 1
        try:
            with trace.timed("model"):
                step = self.model.generate_structured(
                    prompt + COMPANION_TOOLS_SECTION, CompanionAgentStep, system_prompt=COMPANION_SYSTEM_PROMPT,
                    temperature=0.5, max_tokens=1500,
                )
        except Exception as exc:
            trace.agent, trace.last_rejection = "fallback", type(exc).__name__
            logger.warning("companion agent step unavailable error=%s", type(exc).__name__)
            return None
        if step.action == "respond":
            try:
                if step.turn is None:
                    raise CompanionTurnRejected("respond without a turn")
                _validate(step.turn, session.ticket, learner_said, _declared_level(session))
            except Exception as exc:
                trace.agent, trace.last_rejection = "fallback", type(exc).__name__
                return None
            trace.agent = trace.agent if trace.agent == "read" else "respond"
            return step
        if step.turn is not None or (step.action == "read" and step.tool is None):
            trace.agent, trace.last_rejection = "fallback", "LookupRejected" if step.action == "lookup_word" \
                else "ToolRejected"
            return None
        return step

    def _lookup(self, session: AgentSession, step: CompanionAgentStep, learner_said: str,
                trace: CompanionTrace) -> tuple[str, list[DictionaryWord]] | None:
        ticket = session.ticket
        word = lookup_word_allowed(step.lookup_word, learner_said, ticket.items, ticket.language_code)
        if word is None or self.word_lookup is None:
            trace.agent, trace.last_rejection = "fallback", "LookupRejected"
            return None
        trace.agent, trace.tool = "lookup", "lookup_word"
        try:
            with trace.timed("tool"):
                entries = self.word_lookup.lookup(word, language_code=ticket.language_code)
        except Exception as exc:
            # A failed lookup is not the learner's failure: answer without the entry.
            logger.warning("companion lookup unavailable error=%s", type(exc).__name__)
            entries = []
        shown = [entry for entry in entries if entry.senses][:2]
        if shown:
            self.tools.record_lookup(session, word, shown)
        return word, shown

    def _read(self, session: AgentSession, step: CompanionAgentStep, trace: CompanionTrace) -> str | None:
        trace.agent, trace.tool = "read", step.tool
        args = {key: value for key, value in (("days", step.days), ("grammar_point", step.grammar_point))
                if value is not None}
        with trace.timed("tool"):
            result = _run(self.tools.call(session, step.tool, args))
        if "error" in result.response:
            return None
        return render_tool_observation(step.tool, result.response, nonce=secrets.token_hex(6))

    def _turn_attempts(self, prompt: str, session: AgentSession, learner_said: str | None,
                       trace: CompanionTrace, *, after_lookup: bool = False) -> CompanionTurnOutput:
        for attempt in range(1, MODEL_ATTEMPTS + 1):
            trace.model_attempts += 1
            try:
                with trace.timed("model"):
                    output = self.model.generate_structured(
                        prompt, CompanionTurnOutput, system_prompt=COMPANION_SYSTEM_PROMPT,
                        temperature=0.5, max_tokens=1500,
                    )
                _validate(output, session.ticket, learner_said, _declared_level(session))
                if after_lookup and not reply_in_learning_script(output.reply):
                    raise CompanionTurnRejected("support-language words in the spoken reply")
                return output
            except Exception as exc:
                # Bodies are never logged; only the failure type and attempt.
                trace.last_rejection = type(exc).__name__
                logger.warning("companion turn rejected attempt=%s error=%s", attempt, type(exc).__name__)
        raise SpeakingPracticeError("unavailable", "companion_turn_unavailable",
                                    "The companion could not answer. Please try again.")

    def _practice_lines(self, session: AgentSession) -> list[str]:
        """What the learner just practised in the study region, read from the learning log on every turn so practice
        done during the conversation (a suggested Dictation) is seen; a failed read means no lines."""
        ticket = session.ticket
        if self.facts is None or not ticket.region_id:
            return []
        try:
            rows = self.facts.region_activity(ticket.user_id, ticket.region_id, limit=20)
        except Exception as exc:
            logger.warning("companion practice log unavailable error=%s", type(exc).__name__)
            return []
        return practice_lines(rows, {line.segment_id: line.ref for line in ticket.region_lines})

    # --- Respond -------------------------------------------------------------------------------

    def _respond(self, session: AgentSession, output: CompanionTurnOutput, *, learner_said: str | None,
                 trace: CompanionTrace, looked_up: tuple[str, list[DictionaryWord]] | None = None) -> CompanionTurnView:
        ticket = session.ticket
        items = {item.item_id: item for item in ticket.items}
        used = _used_items(output, ticket, learner_said)
        study_request = self._grammar_redo(session, output) if learner_said is not None else None
        history = list(ticket.history)
        if learner_said is not None:
            history.append(CompanionMessage(role="learner", text=clip_message(learner_said)))
        history.append(CompanionMessage(role="companion", text=clip_message(output.reply)))
        turn = ticket.turn + (1 if learner_said is not None else 0)
        finished = output.next == CompanionNext.CLOSE or turn >= MAX_TURNS
        all_used = tuple(dict.fromkeys([*ticket.used_item_ids, *used]))
        # All support delivered to this client is conservatively treated as exposed. The client
        # cannot claim to have hidden a model answer in order to obtain independent-use credit.
        support = [output.reply, output.hint_model_sentence,
                   output.hint_frame.frame if output.hint_frame else None,
                   *(items[item_id].text for item_id in output.hint_item_ids)]
        examples = (*ticket.examples, *(clip_message(text) for text in support if text))
        updated = replace(ticket, history=tuple(history[-MAX_HISTORY_MESSAGES:]), turn=turn,
                          used_item_ids=all_used, examples=examples[:80],
                          analysis_incomplete=ticket.analysis_incomplete or len(examples) > 80,
                          redo_points=tuple(sorted(session.redo_points))[:3])
        token, expires_at = (None, None)
        if not finished:
            token, expires_at = self.tickets.issue(updated)
        with trace.timed("synth"):
            audio, audio_status = self._speak(output.reply, ticket.language_code)
        correction = output.correction
        suggestion = _practice_suggestion(output, ticket)
        trace.region = bool(ticket.region_lines)
        if output.suggest_practice is not None:
            trace.suggestion = output.suggest_practice.tool if suggestion is not None else "dropped"
        reply_support = " ".join(output.reply_support.split())
        if study_request is not None:
            reply_support += " " + _ADDED_TO_NOTEBOOK.get(ticket.support_language_code, _ADDED_TO_NOTEBOOK["en"])
        return CompanionTurnView(
            session_ticket=token, expires_at=expires_at, turn=turn, max_turns=MAX_TURNS, finished=finished,
            language_code=ticket.language_code, support_language_code=ticket.support_language_code,
            entry=ticket.entry.value, library_item_id=ticket.library_item_id, topic=ticket.topic,
            learner_transcript=learner_said, reply=" ".join(output.reply.split()),
            reply_support=reply_support,
            hints=CompanionHintsView(
                question=_text(output.hint_question_support),
                items=[_item_view(items[item_id]) for item_id in dict.fromkeys(output.hint_item_ids)],
                frame=CompanionFrameView(frame=_text(output.hint_frame.frame),
                                         reason=_text(output.hint_frame.reason_support))
                if output.hint_frame else None,
                model_sentence=_text(output.hint_model_sentence),
            ),
            correction=CompanionCorrectionView(
                quote=_text(correction.quote), suggestion=_text(correction.suggestion),
                note=_text(correction.note_support),
            ) if correction else None,
            used_items=[_item_view(items[item_id]) for item_id in used],
            next=output.next.value, audio=audio, audio_status=audio_status,
            looked_up=[_word_view(looked_up[0], entry) for entry in looked_up[1]] if looked_up else [],
            practice_suggestion=suggestion,
            auto_hint_level=ticket.hesitation or None,
            study_request=study_request,
            **(self._finish_feedback(updated) if finished else {}),
        )

    def _grammar_redo(self, session: AgentSession, output: CompanionTurnOutput) -> CompanionStudyRequestView | None:
        """A correction that names an approved grammar point becomes a `grammar_redo` study request (deduplicated)."""
        correction = output.correction
        if correction is None or not correction.grammar_point:
            return None
        result = _run(self.tools.call(session, "show_correction", {
            "quote": correction.quote, "suggestion": correction.suggestion, "note": correction.note_support,
            "grammar_point": correction.grammar_point}))
        event = next((item for item in result.events if item["type"] == "study_request"), None)
        if event is None:
            return None
        return CompanionStudyRequestView(kind=event["kind"], item=event["item"], title=event.get("title"))

    def _speak(self, text: str, language: str) -> tuple[CompanionAudioView | None, str]:
        if self.synthesizer is None or not self.synthesizer.supports(language):
            return None, "unavailable"
        try:
            speech = self.synthesizer.synthesize(text, language_code=language)
        except SpeechSynthesisUnavailable:
            return None, "unavailable"
        return CompanionAudioView(mime_type=speech.mime_type,
                                  base64=base64.b64encode(speech.audio).decode("ascii")), "ready"

    def _ticket(self, user, token: str) -> CompanionTicket:
        if self.tickets is None:
            raise SpeakingPracticeError(*UNAVAILABLE)
        try:
            ticket = self.tickets.read(token)
        except InvalidCompanionTicket as exc:
            raise SpeakingPracticeError(*EXPIRED) from exc
        if ticket.user_id != user.id:
            raise SpeakingPracticeError(*EXPIRED)
        return ticket


def _declared_level(session: AgentSession) -> str | None:
    return session.context.declared_level if session.context else None


def _validate(output: CompanionTurnOutput, ticket: CompanionTicket, learner_said: str | None,
              declared_level: str | None = None) -> None:
    offered = {item.item_id for item in ticket.items}
    if not reply_within_policy(output.reply, ticket.language_code, declared_level):
        raise CompanionTurnRejected("reply exceeds level policy")
    if any(item_id not in offered for item_id in [*output.hint_item_ids, *output.used_item_ids]):
        raise CompanionTurnRejected("unoffered item")
    if not output.reply.strip() or not output.reply_support.strip():
        raise CompanionTurnRejected("empty reply")
    if (output.correction is not None) != (output.next == CompanionNext.RETRY):
        raise CompanionTurnRejected("a correction and a retry go together")
    if output.correction is not None:
        correction = output.correction
        if learner_said is None or not is_grounded_quote(correction.quote, learner_said):
            raise CompanionTurnRejected("correction quote is not an exact span")
        if not correction.suggestion.strip() or not correction.note_support.strip():
            raise CompanionTurnRejected("empty correction")
    if output.hint_frame is not None and (
            "___" not in output.hint_frame.frame or not output.hint_frame.reason_support.strip()):
        raise CompanionTurnRejected("frame has no blank or reason")


def _practice_suggestion(output: CompanionTurnOutput, ticket: CompanionTicket) -> CompanionPracticeSuggestionView | None:
    """Only a suggestion on a line this conversation offered survives; anything else is dropped."""
    suggestion = output.suggest_practice
    if suggestion is None or not suggestion.reason_support.strip():
        return None
    line = next((line for line in ticket.region_lines if line.ref == suggestion.segment_ref), None)
    if line is None:
        return None
    return CompanionPracticeSuggestionView(
        tool=suggestion.tool, segment_id=UUID(line.segment_id), start_ms=line.start_ms, end_ms=line.end_ms,
        reason=" ".join(suggestion.reason_support.split()),
    )


def _used_items(output: CompanionTurnOutput, ticket: CompanionTicket, learner_said: str | None) -> list[str]:
    if not learner_said:
        return []
    matchers = [HintMatcher(hint_id=item.item_id, forms=item.forms or (item.text,)) for item in ticket.items]
    detected = used_hint_ids(learner_said, matchers, ticket.language_code)
    return list(dict.fromkeys([*detected, *output.used_item_ids]))


def _record(trace: CompanionTrace, view: CompanionTurnView, language: str) -> None:
    trace.language, trace.turn, trace.next = language, view.turn, view.next
    trace.reply_units = spoken_unit_count(view.reply, language)
    trace.has_correction = view.correction is not None
    trace.used_items = len(view.used_items)
    trace.audio = view.audio_status


def _word_view(word: str, entry: DictionaryWord) -> CompanionWordView:
    return CompanionWordView(
        word=word, headword=entry.headword,
        senses=[CompanionSenseView(text=sense.text, part_of_speech=sense.part_of_speech) for sense in entry.senses],
        source_name=entry.source_name, source_license=entry.source_license, source_url=entry.source_url,
    )


def _item_view(item: CompanionItem) -> CompanionItemView:
    return CompanionItemView(id=item.item_id, text=item.text, meaning=item.meaning)


def _text(value: str | None) -> str | None:
    return " ".join(value.split()) if value and value.strip() else None

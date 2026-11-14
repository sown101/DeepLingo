"""Consented turn-based voice fallback using the same word-use evidence rules as Live.

Flow: start (entry point + selectors -> server-built context, opening turn, signed ticket)
-> turn (WAV + ticket -> transcript, validated model turn, synthesised reply, new ticket).
Audio stays transient. Server-signed bounded context records prior support; ending a consented
session can submit saved-word evidence for verification, never grant credit from model replies.
"""
from __future__ import annotations

import base64
import logging
import secrets
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from functools import wraps
from uuid import UUID

from app.modules.learning.application.companion_ports import (
    CompanionTicket,
    CompanionTicketCodec,
    ConversationFollowUps,
    DictionaryWord,
    DueConceptReader,
    InvalidCompanionTicket,
    SpeechSynthesisUnavailable,
    SpeechSynthesizer,
    StudyRegionReader,
    WordLookup,
    LookupRecorder,
)
from app.modules.learning.application.companion_prompts import (
    COMPANION_TOOLS_SECTION,
    MAX_LOOKUP_ENTRIES,
    COMPANION_SYSTEM_PROMPT,
    CompanionAgentStep,
    CompanionTurnOutput,
    build_companion_turn_prompt,
    render_lookup_observation,
)
from app.modules.learning.application.companion_trace import CompanionTrace, traced
from app.modules.learning.application.companion_views import (
    CompanionAudioView,
    CompanionFinishView,
    CompanionCorrectionView,
    CompanionFrameView,
    CompanionHintsView,
    CompanionItemView,
    CompanionPracticeSuggestionView,
    CompanionSenseView,
    CompanionTurnView,
    CompanionWordView,
)
from app.modules.learning.application.learned_items import LearnedItem, LearnedItemCatalog
from app.modules.learning.application.selected_targets import SelectedTargetCatalog
from app.modules.learning.application.shadowing import provider_failure_error
from app.modules.learning.application.speaking_ports import (
    NoSpeechDetected,
    SpeakingPracticeError,
    SpeechProviderFailure,
    StructuredTextModel,
)
from app.modules.learning.application.speech_transcription import SpeechTranscriber
from app.modules.learning.application.session_events import LearnerTurn, SelectedWord, SessionText
from app.modules.learning.application.spoken_words import saved_word_targets, turns_with_server_support
from app.modules.learning.application.conversation_pronunciation import MAX_SCORED_TURNS, MAX_TURN_AUDIO_MS, MAX_TURN_TEXT_CHARS, weak_words
from app.modules.activity.contracts import log_activity
from app.modules.learning.application.speaking_activity import record_activity
from app.modules.learning.domain.roleplay import SCENARIOS, find_scenario, roleplay_instruction
from app.modules.learning.domain.companion import (
    MAX_EXCERPT_CHARS,
    MAX_HISTORY_MESSAGES,
    MAX_ITEMS,
    MAX_TURNS,
    CompanionEntry,
    CompanionItem,
    CompanionMessage,
    CompanionNext,
    RegionLine,
    clip_message,
    level_policy,
    lookup_word_allowed,
    render_region_excerpt,
    reply_in_learning_script,
    reply_within_policy,
)
from app.modules.learning.domain.speaking import (
    HintMatcher,
    is_grounded_quote,
    normalize_for_matching,
    spoken_unit_count,
    used_hint_ids,
)
from app.modules.learning.domain.practice_log import practice_line
from app.platform.llm.usage import usage_scope
from app.modules.learning.domain.speech_audio import SpeechAudio, voice_activity

logger = logging.getLogger(__name__)

MODEL_ATTEMPTS = 2
EXCERPT_SEGMENTS = 6
_UNAVAILABLE = ("unavailable", "companion_unavailable", "The companion is temporarily unavailable.")
_EXPIRED = ("invalid_input", "companion_session_invalid", "This conversation has ended. Start a new one.")


@dataclass(frozen=True)
class PreparedConversation:
    """A new conversation's context before any model call."""

    ticket: CompanionTicket
    # The words to practise were chosen by the agent (due words of one topic), not taken from a video.
    focused: bool = False


@dataclass(frozen=True)
class _Lookup:
    """The learner's word the companion looked up this turn and the dictionary entries found."""

    word: str
    entries: tuple[DictionaryWord, ...]


class CompanionTurnRejected(Exception):
    """The model turn failed validation; never shown to the learner."""


def _spent_on_video(method):
    """M1 S7: model calls of a conversation are logged against its Library item (cost per session)."""
    @wraps(method)
    def scoped(self, ticket: CompanionTicket, *args, **kwargs):
        with usage_scope("companion", ticket.library_item_id):
            return method(self, ticket, *args, **kwargs)
    return scoped


class CompanionService:
    def __init__(
        self, *, preferences, catalog: LearnedItemCatalog, library, videos, transcripts, segments,
        due: DueConceptReader | None, model: StructuredTextModel | None,
        transcriber: SpeechTranscriber | None, synthesizer: SpeechSynthesizer | None,
        tickets: CompanionTicketCodec | None,
        word_lookup: WordLookup | None = None, follow_ups: ConversationFollowUps | None = None,
        lookups: LookupRecorder | None = None,
        regions: StudyRegionReader | None = None, practice=None,
        target_catalog: SelectedTargetCatalog | None = None, focus=None,
        consent=None, session_events=None, pronunciation=None, activity=None, profile_brief=None,
        learning_log=None,
    ):
        self.learning_log = learning_log  # the learning log (activity module); None = not recording
        self.preferences = preferences
        self.catalog = catalog
        self.library = library
        self.videos = videos
        self.transcripts = transcripts
        self.segments = segments
        self.due = due
        self.model = model
        self.transcriber = transcriber
        self.synthesizer = synthesizer
        self.tickets = tickets
        self.word_lookup = word_lookup
        self.lookups = lookups
        self.follow_ups = follow_ups
        self.regions = regions
        # M1 S4: recent practice-log facts of this video (observed events only); M1 S7: it also
        # records that a turn about this video happened (the fact only).
        self.practice = practice
        self.target_catalog = target_catalog
        self.focus = focus
        # (user_id, language_code) -> short plain text of server facts about the learner; None when off.
        self.profile_brief = profile_brief
        self.consent, self.session_events = consent, session_events
        self.pronunciation, self.activity = pronunciation, activity

    # --- Start -----------------------------------------------------------------

    def scenarios(self, user) -> list[dict]:
        _, support = self._languages(user)
        return [scenario.view(support) for scenario in SCENARIOS]

    def prepare(self, user, entry: CompanionEntry, library_item_id: UUID | None,
                segment_id: UUID | None = None, topic_id: UUID | None = None,
                scenario_id: str | None = None, swap_roles: bool = False) -> PreparedConversation:
        """Server-built context for a new conversation, shared by the turn-based and
        the realtime mode: languages, topic and offered items."""
        language, support = self._languages(user)
        if scenario_id is not None:
            scenario = find_scenario(scenario_id)
            if scenario is None:
                raise SpeakingPracticeError("invalid_input", "companion_scenario_invalid", "Choose an available situation.")
            items, excerpt, lines = [], None, ()
            if entry == CompanionEntry.VIDEO:
                _, excerpt, items, lines = self._context(user, entry, library_item_id, language, support,
                                                        segment_id=segment_id)
            elif self.focus is not None:
                choice = self.focus.choose(user.id, language_code=language, support_language_code=support, topic_id=topic_id)
                if choice is not None and (topic_id is None or choice.topic_id == topic_id):
                    items = [CompanionItem(item_id=word.concept_id, text=word.text, meaning=word.meaning,
                                           forms=word.forms, practiced=False) for word in choice.items]
            ticket = CompanionTicket(user_id=user.id, language_code=language, support_language_code=support,
                entry=entry, library_item_id=library_item_id if entry == CompanionEntry.VIDEO else None,
                topic=scenario.title[0], items=tuple(items), history=(), turn=0, excerpt=excerpt,
                region_lines=lines, scenario_id=scenario.id, swap_roles=swap_roles)
            return PreparedConversation(ticket=ticket, focused=bool(items))
        choice = None
        if entry == CompanionEntry.HOME and library_item_id is None and segment_id is None and self.focus is not None:
            choice = self.focus.choose(user.id, language_code=language, support_language_code=support, topic_id=topic_id)
            if choice is not None and choice.items:
                return self.prepare_selected(user, entry, None, [UUID(item.concept_id) for item in choice.items],
                                             topic=choice.title)
        if choice is not None:
            topic, excerpt, items, region_lines = choice.title, None, [], ()
        else:
            topic, excerpt, items, region_lines = self._context(user, entry, library_item_id, language, support,
                                                               segment_id=segment_id)
        ticket = CompanionTicket(
            user_id=user.id, language_code=language, support_language_code=support, entry=entry,
            library_item_id=library_item_id if entry == CompanionEntry.VIDEO else None,
            topic=topic, items=tuple(items), history=(), turn=0,
            excerpt=excerpt, region_lines=region_lines,
        )
        return PreparedConversation(ticket=ticket)

    def prepare_selected(self, user, entry: CompanionEntry, library_item_id: UUID | None,
                         concept_ids: list[UUID], segment_id: UUID | None = None,
                         topic: str | None = None) -> PreparedConversation:
        """L2: explicit owned targets, including backlog; no activation or provider call."""
        language, support = self._languages(user)
        if self.target_catalog is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        selected = self.target_catalog.select(user.id, concept_ids, language_code=language,
                                              support_language_code=support)
        context_topic, excerpt, items, lines = self._context(user, entry, library_item_id, language, support,
                                                             selected_items=selected, segment_id=segment_id)
        ticket = CompanionTicket(user_id=user.id, language_code=language, support_language_code=support,
                                 entry=entry, library_item_id=library_item_id if entry == CompanionEntry.VIDEO else None,
                                 topic=topic or context_topic, items=tuple(items), history=(), turn=0,
                                 excerpt=excerpt, region_lines=lines)
        return PreparedConversation(ticket=ticket, focused=True)

    def end_conversation(self, user, prepared: PreparedConversation, history: list[CompanionMessage],
                         day: date | None) -> CompanionFinishView:
        """A conversation held outside the ticket flow (realtime) ended: follow-ups follow the same rules as
        the turn-based mode; the history is the server's own transcripts."""
        ticket = prepared.ticket
        if ticket.user_id != user.id:
            raise SpeakingPracticeError(*_EXPIRED)
        return CompanionFinishView(follow_ups=self._follow_ups(user, ticket, history, day))

    def start(self, user, entry: CompanionEntry, library_item_id: UUID | None,
              segment_id: UUID | None = None, topic_id: UUID | None = None,
              scenario_id: str | None = None, swap_roles: bool = False) -> CompanionTurnView:
        self._require_consent(user.id)
        with traced("start", entry=entry.value) as trace:
            if self.model is None or self.tickets is None or self.transcriber is None:
                raise SpeakingPracticeError(*_UNAVAILABLE)
            with trace.timed("context"):
                prepared = self.prepare(user, entry, library_item_id, segment_id, topic_id,
                                        scenario_id=scenario_id, swap_roles=swap_roles)
            ticket = prepared.ticket
            language = ticket.language_code
            trace.language = language
            output, _ = self._model_turn(ticket, learner_said=None, trace=trace)
            self._require_consent(user.id)
            if ticket.scenario_id:
                log_activity(self.learning_log, user_id=user.id, language_code=language,
                             client_event_id=f"roleplay:{ticket.session_id}:{ticket.scenario_id}", kind="roleplay",
                             outcome="done", source_type="agent_session", source_id=str(ticket.session_id),
                             detail={"scenario": ticket.scenario_id, "swap_roles": ticket.swap_roles})
            view = self._respond(ticket, output, learner_said=None, trace=trace)
            _record(trace, view, language)
            return view

    # --- Finish ------------------------------------------------------------------

    def finish(self, user, token: str, *, day: date | None = None) -> CompanionFinishView:
        """The learner left: the conversation is closed and its follow-ups are added to today's plan."""
        with traced("finish") as trace:
            ticket = self._ticket(user, token)
            trace.entry, trace.language, trace.turn = ticket.entry.value, ticket.language_code, ticket.turn
            if not self.tickets.consume(ticket):
                raise SpeakingPracticeError(*_EXPIRED)
            if not self._has_consent(user.id):
                return CompanionFinishView()
            if ticket.library_item_id is not None:
                self._recheck_owner(user, ticket.library_item_id)
            return CompanionFinishView(follow_ups=self._follow_ups(user, ticket, list(ticket.history), day),
                                       **self._finish_feedback(ticket))

    # --- Turn ------------------------------------------------------------------

    def turn(self, user, token: str, audio: SpeechAudio, *, day: date | None = None) -> CompanionTurnView:
        with traced("turn") as trace:
            ticket = self._ticket(user, token)
            self._require_consent(user.id)
            trace.entry, trace.language, trace.turn = ticket.entry.value, ticket.language_code, ticket.turn
            if self.model is None or self.transcriber is None:
                raise SpeakingPracticeError(*_UNAVAILABLE)
            if ticket.turn >= MAX_TURNS:
                raise SpeakingPracticeError(*_EXPIRED)
            if voice_activity(audio).speech_ms < 300:
                raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.")
            try:
                with trace.timed("transcribe"):
                    said = self.transcriber.transcribe(audio, language_code=ticket.language_code).text
            except NoSpeechDetected as exc:
                raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.") from exc
            except SpeechProviderFailure as exc:
                raise provider_failure_error(exc) from exc
            if ticket.library_item_id is not None:
                with trace.timed("context"):
                    self._recheck_owner(user, ticket.library_item_id)
            output, looked_up = self._model_turn(ticket, learner_said=said, trace=trace)
            # Spend the ticket only once the turn succeeded, so a provider failure lets the
            # learner simply try again with the same ticket; a replayed ticket is refused.
            if not self.tickets.consume(ticket):
                raise SpeakingPracticeError(*_EXPIRED)
            # A revocation while transcription/model work was in flight suppresses the result too.
            self._require_consent(user.id)
            observed = LearnerTurn(text=clip_message(said), occurred_at=datetime.now(UTC),
                                   examples_seen=len(ticket.examples), truncated=len(said) > 300)
            ticket = replace(ticket, observations=(*ticket.observations, observed),
                             weak_words=self._score_turn(ticket, audio, said),
                             speech_ms=min(600_000, ticket.speech_ms + voice_activity(audio).speech_ms))
            self._require_consent(user.id)
            view = self._respond(ticket, output, learner_said=said, trace=trace, looked_up=looked_up)
            if view.finished:
                view.follow_ups = self._follow_ups(user, ticket, [*ticket.history, CompanionMessage(
                    role="learner", text=said)], day)
            _record(trace, view, ticket.language_code)
            self._record_turn(ticket)
            self._record_lookup(ticket, looked_up)
            return view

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

    def _record_lookup(self, ticket: CompanionTicket, looked_up: "_Lookup | None") -> None:
        """M1 S7d: only an unambiguous word (one entry, one sense) is recorded. Never fails a turn."""
        if self.lookups is None or looked_up is None or len(looked_up.entries) != 1:
            return
        entry = looked_up.entries[0]
        if len(entry.senses) != 1 or entry.entry_id is None or not entry.senses[0].sense_id:
            return
        try:
            self.lookups.record(ticket.user_id, language_code=ticket.language_code, entry_id=entry.entry_id,
                                sense_id=entry.senses[0].sense_id)
        except Exception as exc:
            logger.warning("companion lookup not recorded error=%s", type(exc).__name__)

    def _record_turn(self, ticket: CompanionTicket) -> None:
        """M1 S7: one turn about this video, for the session summary and the pilot. Never fails a turn."""
        if self.practice is None or ticket.library_item_id is None:
            return
        try:
            self.practice.record_companion_turn(user_id=ticket.user_id, library_item_id=ticket.library_item_id,
                                                turn=ticket.turn + 1)
        except Exception as exc:
            logger.warning("companion turn not recorded error=%s", type(exc).__name__)

    def _follow_ups(self, user, ticket: CompanionTicket, history: list[CompanionMessage], day: date | None) -> list:
        """Only after the learner spoke; any failure means none."""
        if self.follow_ups is None or day is None or not any(message.role == "learner" for message in history):
            return []
        try:
            return self.follow_ups.after_conversation(user, day, library_item_id=ticket.library_item_id)
        except Exception as exc:
            logger.warning("companion follow-ups unavailable error=%s", type(exc).__name__)
            return []

    # --- Model turn --------------------------------------------------------------

    @_spent_on_video
    def _model_turn(self, ticket: CompanionTicket, *, learner_said: str | None,
                    trace: CompanionTrace) -> tuple[CompanionTurnOutput, _Lookup | None]:
        prompt = build_companion_turn_prompt(
            learning_language=ticket.language_code, support_language=ticket.support_language_code,
            policy=level_policy(ticket.language_code), topic=ticket.topic,
            topic_excerpt=None if ticket.region_lines else ticket.excerpt,
            region_excerpt=ticket.excerpt if ticket.region_lines else None,
            items=list(ticket.items), history=list(ticket.history), learner_said=learner_said,
            practice_lines=self._practice_lines(ticket),
        )
        prompt += roleplay_instruction(ticket.scenario_id, ticket.swap_roles)
        prompt += self._profile_brief(ticket)
        if self.word_lookup is not None and learner_said is not None:
            stepped = self._agent_step(prompt, ticket, learner_said, trace)
            if stepped is not None:
                return stepped
        return self._turn_attempts(prompt, ticket, learner_said, trace), None

    def _profile_brief(self, ticket: CompanionTicket) -> str:
        """Server facts about this learner for the prompt; any failure means none, never a failed turn."""
        if self.profile_brief is None:
            return ""
        try:
            text = self.profile_brief(ticket.user_id, ticket.language_code)
        except Exception as exc:
            logger.warning("companion profile brief unavailable error=%s", type(exc).__name__)
            return ""
        return "\n\n" + text if text else ""

    def _agent_step(self, prompt: str, ticket: CompanionTicket, learner_said: str,
                    trace: CompanionTrace) -> tuple[CompanionTurnOutput, _Lookup | None] | None:
        """The model either answers or asks for one dictionary lookup.

        Any invalid step falls back to the plain turn (None); a lookup is followed by a plain turn
        that sees the entry as delimited data. The model never chooses who, what language or what
        data source: the word must be the learner's own and the server runs the lookup.
        """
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
                _validate(step.turn, ticket, learner_said)
            except Exception as exc:
                trace.agent, trace.last_rejection = "fallback", type(exc).__name__
                return None
            trace.agent = "respond"
            return step.turn, None
        word = lookup_word_allowed(step.lookup_word, learner_said, ticket.items, ticket.language_code)
        if word is None or step.turn is not None:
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
        observation = render_lookup_observation(word, entries, nonce=secrets.token_hex(6))
        output = self._turn_attempts(prompt + observation, ticket, learner_said, trace, after_lookup=True)
        return output, _Lookup(word=word, entries=tuple(entry for entry in entries if entry.senses)[:MAX_LOOKUP_ENTRIES])

    def _turn_attempts(self, prompt: str, ticket: CompanionTicket, learner_said: str | None,
                       trace: CompanionTrace, *, after_lookup: bool = False) -> CompanionTurnOutput:
        for attempt in range(1, MODEL_ATTEMPTS + 1):
            trace.model_attempts += 1
            try:
                with trace.timed("model"):
                    output = self.model.generate_structured(
                        prompt, CompanionTurnOutput, system_prompt=COMPANION_SYSTEM_PROMPT,
                        temperature=0.5, max_tokens=1500,
                    )
                _validate(output, ticket, learner_said)
                if after_lookup and not reply_in_learning_script(output.reply):
                    raise CompanionTurnRejected("support-language words in the spoken reply")
                return output
            except Exception as exc:
                # Bodies are never logged; only the failure type and attempt.
                trace.last_rejection = type(exc).__name__
                logger.warning("companion turn rejected attempt=%s error=%s", attempt, type(exc).__name__)
        raise SpeakingPracticeError("unavailable", "companion_turn_unavailable",
                                    "The companion could not answer. Please try again.")

    def _respond(self, ticket: CompanionTicket, output: CompanionTurnOutput, *, learner_said: str | None,
                 trace: CompanionTrace, looked_up: _Lookup | None = None) -> CompanionTurnView:
        items = {item.item_id: item for item in ticket.items}
        used = _used_items(output, ticket, learner_said)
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
                          analysis_incomplete=ticket.analysis_incomplete or len(examples) > 80)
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
        return CompanionTurnView(
            session_ticket=token, expires_at=expires_at, turn=turn, max_turns=MAX_TURNS, finished=finished,
            language_code=ticket.language_code, support_language_code=ticket.support_language_code,
            entry=ticket.entry.value, library_item_id=ticket.library_item_id, topic=ticket.topic,
            learner_transcript=learner_said, reply=" ".join(output.reply.split()),
            reply_support=" ".join(output.reply_support.split()),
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
            looked_up=[_word_view(looked_up.word, entry) for entry in looked_up.entries] if looked_up else [],
            practice_suggestion=suggestion,
            **(self._finish_feedback(updated) if finished else {}),
        )

    def _speak(self, text: str, language: str) -> tuple[CompanionAudioView | None, str]:
        if self.synthesizer is None or not self.synthesizer.supports(language):
            return None, "unavailable"
        try:
            speech = self.synthesizer.synthesize(text, language_code=language)
        except SpeechSynthesisUnavailable:
            return None, "unavailable"
        return CompanionAudioView(mime_type=speech.mime_type,
                                  base64=base64.b64encode(speech.audio).decode("ascii")), "ready"

    # --- Context -------------------------------------------------------------------

    def _context(self, user, entry: CompanionEntry, library_item_id: UUID | None, language: str,
                 support: str, *, selected_items: list[LearnedItem] | None = None,
                 segment_id: UUID | None = None
                 ) -> tuple[str, str | None, list[CompanionItem], tuple[RegionLine, ...]]:
        if entry == CompanionEntry.VIDEO:
            if library_item_id is None:
                raise SpeakingPracticeError("invalid_input", "companion_video_required", "Choose a video first.")
            video = self._owned_video(user, library_item_id)
            watching, watching_ids = self._watching(video, segment_id) if segment_id else (None, set())
            # M1 S7b: video conversations never read ConceptMastery (M1 flows, and Flutter's video
            # entry too: only the order of offered words changes). With a study part, readiness is
            # the part's: its words, else the video's prepared words.
            region = self._region(user, library_item_id)
            has_part = region is not None and bool(region.lines)
            if video.original_language_code != language or (not has_part and video.learning_status != "ready"):
                raise SpeakingPracticeError("conflict", "companion_video_not_ready",
                                            "This video is not ready for conversation yet.")
            if region is not None:
                # M1 S3: talk about the learner's study region. Items come from the region first (else
                # the video) and are not ranked by mastery: M1 flows do not read ConceptMastery.
                excerpt, lines = render_region_excerpt(region)
                if lines:
                    segment_ids = {UUID(line.segment_id) for line in lines}
                    learned = selected_items if selected_items is not None else self.catalog.for_learner(
                        user.id, language_code=language, support_language_code=support, owned_videos=[video],
                        segment_ids=segment_ids,
                    ) or self.catalog.for_learner(
                        user.id, language_code=language, support_language_code=support, owned_videos=[video],
                    )
                    return (video.title, _with_watching(watching, excerpt),
                            self._offered(learned, preserve_senses=selected_items is not None), lines)
            learned = selected_items
            if learned is None and watching_ids:
                learned = self.catalog.for_learner(
                    user.id, language_code=language, support_language_code=support, owned_videos=[video],
                    segment_ids=watching_ids) or None
            if learned is None:
                learned = self.catalog.for_learner(
                    user.id, language_code=language, support_language_code=support, owned_videos=[video])
            return (video.title, _with_watching(watching, self._excerpt(video)),
                    self._offered(learned, preserve_senses=selected_items is not None), ())
        if library_item_id is not None or segment_id is not None:
            raise SpeakingPracticeError("invalid_input", "companion_selector_unexpected",
                                        "A video can only be chosen for a video conversation.")
        if selected_items is not None:
            return "Words you chose to practise", None, self._offered(selected_items, preserve_senses=True), ()
        learned = self.catalog.for_learner(user.id, language_code=language, support_language_code=support)
        if entry == CompanionEntry.REVIEW:
            due = set(self.due.due_concept_ids(user.id, limit=50)) if self.due is not None else set()
            learned = [item for item in learned if item.concept_id in due]
            topic = "Words you are reviewing today"
        else:
            topic = "Everyday life and the videos you watched recently"
        return topic, None, self._offered(learned), ()

    def _offered(self, learned: list[LearnedItem], *, preserve_senses: bool = False) -> list[CompanionItem]:
        # One item per surface text: two senses of the same word would only confuse a beginner.
        unique: dict[str, LearnedItem] = {}
        for item in learned:
            unique.setdefault(item.concept_id if preserve_senses else normalize_for_matching(item.text), item)
        items = [CompanionItem(item_id=item.concept_id, text=item.text,
                               meaning=(item.meaning or None) and clip_message(item.meaning)[:120],
                               forms=item.forms, practiced=item.source == "practiced")
                 for item in list(unique.values())[:MAX_ITEMS]]
        if not items:
            raise SpeakingPracticeError("conflict", "companion_no_items",
                                        "Watch and prepare a video first, then talk about it.")
        return items

    def _owned_video(self, user, library_item_id: UUID):
        association = self.library.get_for_user(library_item_id=library_item_id, user_id=user.id)
        video = self.videos.get_by_id(association.video_id) if association is not None else None
        if video is None:
            raise SpeakingPracticeError("not_found", "companion_video_not_found", "Video not found.")
        return video

    def _recheck_owner(self, user, library_item_id: UUID) -> None:
        """Every turn: the video must still be in this learner's Library (one read)."""
        if self.library.get_for_user(library_item_id=library_item_id, user_id=user.id) is None:
            raise SpeakingPracticeError("not_found", "companion_video_not_found", "Video not found.")

    def _region(self, user, library_item_id: UUID):
        """The learner's study region of this owned video, or None when no region is chosen."""
        if self.regions is None:
            return None
        try:
            return self.regions.for_learner(user.id, library_item_id)
        except Exception as exc:
            # M1 S7b: a part that cannot be read is not "no part": never talk about another part
            # of the video instead.
            logger.warning("companion study region unavailable error=%s", type(exc).__name__)
            raise SpeakingPracticeError("unavailable", "companion_region_unavailable",
                                        "Your study part could not be loaded. Try again in a moment.") from exc

    def _practice_lines(self, ticket: CompanionTicket) -> list[str]:
        """Recent observed practice in this video, named by region line when it is in the region.

        Read on every turn so practice done during the conversation (a suggested Dictation) is seen;
        a failed read means no lines, never a failed turn.
        """
        if self.practice is None or ticket.library_item_id is None:
            return []
        try:
            events = self.practice.recent(user_id=ticket.user_id, library_item_id=ticket.library_item_id)
        except Exception as exc:
            logger.warning("companion practice log unavailable error=%s", type(exc).__name__)
            return []
        refs = {line.segment_id: line.ref for line in ticket.region_lines}
        lines = [practice_line(event, refs.get(str(event.segment_id))) for event in events]
        return [line for line in lines if line]

    def _watching(self, video, segment_id: UUID) -> tuple[str, set[UUID]]:
        """The part being watched with its neighbours. The segment must belong to the original transcript
        of this learner's own video: Library item, video, transcript and segment are checked as a chain."""
        transcript = next((row for row in self.transcripts.list_for_video(video.id)
                           if row.is_original and row.language_code == video.original_language_code), None)
        current = self.segments.get_by_id(segment_id) if transcript is not None and transcript.id else None
        if current is None or current.transcript_id != transcript.id:
            raise SpeakingPracticeError("not_found", "companion_segment_not_found", "That part of the video was not found.")
        neighbours = [self.segments.get_neighbor(transcript_id=transcript.id, sequence_number=current.sequence_number,
                                                 offset=offset) for offset in (-1, 1)]
        seconds = max(0, current.start_ms) // 1000
        pieces = [f"Playing now ({seconds // 60:02d}:{seconds % 60:02d}): {_one_line(current.text)}"]
        if neighbours[0] is not None:
            pieces.insert(0, _one_line(neighbours[0].text))
        if neighbours[1] is not None:
            pieces.append(_one_line(neighbours[1].text))
        ids = {part.id for part in (current, *neighbours) if part is not None and part.id is not None}
        return " ".join(pieces), ids

    def _excerpt(self, video) -> str | None:
        transcript = next((row for row in self.transcripts.list_for_video(video.id)
                           if row.is_original and row.language_code == video.original_language_code), None)
        if transcript is None or transcript.id is None:
            return None
        segments = self.segments.list_head_for_transcript(transcript.id, limit=EXCERPT_SEGMENTS)
        text = " ".join(" ".join(segment.text for segment in segments).split())
        return text[:MAX_EXCERPT_CHARS] or None

    # --- Helpers ---------------------------------------------------------------------

    def _languages(self, user) -> tuple[str, str]:
        profile = self.preferences.get_profile_for_user(user.id)
        if profile is None or not profile.language_code:
            raise SpeakingPracticeError("conflict", "language_profile_required", "Choose your learning language first.")
        return profile.language_code, profile.support_language_code or "vi"

    def _ticket(self, user, token: str) -> CompanionTicket:
        if self.tickets is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        try:
            ticket = self.tickets.read(token)
        except InvalidCompanionTicket as exc:
            raise SpeakingPracticeError(*_EXPIRED) from exc
        if ticket.user_id != user.id:
            raise SpeakingPracticeError(*_EXPIRED)
        return ticket


def _one_line(text: str) -> str:
    return " ".join(text.split())[:300]


def _with_watching(watching: str | None, excerpt: str | None) -> str | None:
    """What the learner is watching right now comes first; the rest of the excerpt follows."""
    if not watching:
        return excerpt
    return f"{watching}\n{excerpt}" if excerpt else watching


def _validate(output: CompanionTurnOutput, ticket: CompanionTicket, learner_said: str | None) -> None:
    offered = {item.item_id for item in ticket.items}
    if not reply_within_policy(output.reply, ticket.language_code):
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

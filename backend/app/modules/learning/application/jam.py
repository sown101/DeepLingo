"""JAM ("Just A Minute"): a one-minute talk with live learned-item hints.

Flow: start (topic + hints + signed ticket) -> live chunks (verbatim transcript,
used/suggested hints) -> report (metrics, grounded feedback, pronunciation).
All of it is non-evidential practice; nothing is persisted.
"""
from __future__ import annotations

import logging
import random

from app.modules.learning.application.learned_items import LearnedItem, LearnedItemCatalog
from app.modules.learning.application.shadowing import provider_failure_error, require_voice_consent, scores_view
from app.modules.learning.application.speaking_activity import record_activity, record_pronunciation
from app.modules.learning.application.speaking_ports import (
    InvalidJamTicket,
    JamTicket,
    JamTicketCodec,
    JamTicketTooLarge,
    NoSpeechDetected,
    PronunciationAssessor,
    SpeakingPracticeError,
    SpeechProviderFailure,
    StructuredTextModel,
)
from app.modules.learning.application.speaking_prompts import (
    JAM_PLAN_SYSTEM_PROMPT,
    JAM_REVIEW_SYSTEM_PROMPT,
    JamPlanOutput,
    JamReviewOutput,
    build_jam_plan_prompt,
    build_jam_review_prompt,
)
from app.modules.learning.application.speaking_views import (
    JamCorrectionView,
    JamHintView,
    JamLiveView,
    JamMetricsView,
    JamMissedOpportunityView,
    JamPhraseView,
    JamPronunciationView,
    JamReportView,
    JamSessionView,
    JamTopicListView,
    JamTopicPromptView,
    JamTopicView,
)
from app.modules.learning.application.speech_transcription import SpeechTranscriber
from app.modules.learning.domain.jam_topics import JAM_TOPICS, JamTopic, find_topic
from app.modules.learning.domain.speaking import (
    JamHintMatcher,
    PronunciationErrorType,
    contains_form,
    feedback_band,
    filler_count,
    is_grounded_quote,
    normalize_for_matching,
    spoken_unit_count,
    suggested_hint_ids,
    units_per_minute,
    used_hint_ids,
)
from app.modules.learning.domain.speech_audio import SpeechAudio, voice_activity

logger = logging.getLogger(__name__)

SESSION_SECONDS = 60
CHUNK_SECONDS = 6
MAX_LIVE_SEQUENCE = 30
MAX_HINTS = 8
BASIC_HINTS = 6
MAX_PRONUNCIATION_MS = 60_000
_UNAVAILABLE = ("unavailable", "speech_service_unavailable", "Speech practice is temporarily unavailable.")


class JamPracticeService:
    def __init__(
        self, *, preferences, catalog: LearnedItemCatalog, coach: StructuredTextModel | None,
        transcriber: SpeechTranscriber | None, assessor: PronunciationAssessor | None,
        tickets: JamTicketCodec | None, rng: random.Random | None = None, activity=None, consent=None, scores=None,
    ):
        self.scores = scores
        self.consent = consent  # Codex review 2026-11-05: voice consent before any audio is processed
        self.preferences = preferences
        self.catalog = catalog
        self.coach = coach
        self.transcriber = transcriber
        self.assessor = assessor
        self.tickets = tickets
        self.rng = rng or random.Random()
        self.activity = activity  # FR-4.2: that a speaking session happened (the streak)

    # --- Topics and start ----------------------------------------------------

    def topics(self, user) -> JamTopicListView:
        _, support = self._languages(user)
        return JamTopicListView(topics=[
            JamTopicView(id=topic.id, category=topic.category, title=topic.title(support))
            for topic in JAM_TOPICS
        ])

    def start(self, user, topic_id: str | None) -> JamSessionView:
        require_voice_consent(self.consent, user.id)
        language, support = self._languages(user)
        if self.tickets is None or self.transcriber is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        topic = find_topic(topic_id) if topic_id else self.rng.choice(JAM_TOPICS)
        if topic is None:
            raise SpeakingPracticeError("invalid_input", "jam_topic_not_found", "Topic not found.")

        items = self.catalog.for_learner(user.id, language_code=language, support_language_code=support)
        require_voice_consent(self.consent, user.id)
        plan = self._plan(topic, language, support, items)
        by_id = {item.concept_id: item for item in items}
        if plan is None:
            hint_source = "basic"
            prompt, starters, phrases = topic.prompt_en, [], []
            chosen = [(item, None, None, ()) for item in items[:BASIC_HINTS]]
        else:
            hint_source = "coach"
            prompt = " ".join(plan.topic_prompt.split())
            starters = [" ".join(text.split()) for text in plan.idea_starters if text.strip()]
            phrases = [JamPhraseView(text=item.text.strip(), meaning=item.meaning.strip())
                       for item in plan.extra_phrases if item.text.strip() and item.meaning.strip()]
            chosen, seen = [], set()
            for hint in plan.hints:
                item = by_id.get(hint.item_id)
                if item is None or item.concept_id in seen:
                    continue  # Never trust a model-invented item.
                seen.add(item.concept_id)
                example = hint.example.strip()
                if not any(contains_form(example, form, language) for form in item.forms):
                    example = None
                chosen.append((item, hint.tip.strip() or None, example, _clean_triggers(hint.triggers, item, language)))
            chosen = chosen[:MAX_HINTS]

        require_voice_consent(self.consent, user.id)
        while True:
            ticket = JamTicket(
                user_id=user.id, language_code=language, support_language_code=support, topic_id=topic.id,
                hints=tuple(JamHintMatcher(hint_id=item.concept_id, forms=item.forms, triggers=triggers)
                            for item, _, _, triggers in chosen),
            )
            try:
                token, expires_at = self.tickets.issue(ticket)
                break
            except JamTicketTooLarge:
                if not chosen:
                    raise
                # Drop the lowest-priority hint so shown hints always match the ticket.
                chosen = chosen[:-1]
        return JamSessionView(
            ticket=token, expires_at=expires_at, language_code=language, support_language_code=support,
            topic=JamTopicPromptView(id=topic.id, title=topic.title(support), prompt=prompt,
                                     idea_starters=starters[:3]),
            hints=[JamHintView(id=item.concept_id, text=item.text, kind=item.kind, meaning=item.meaning,
                               tip=tip, example=example, source=item.source)
                   for item, tip, example, _ in chosen],
            extra_phrases=phrases[:4], duration_seconds=SESSION_SECONDS, chunk_seconds=CHUNK_SECONDS,
            hint_source=hint_source,
        )

    def _plan(self, topic: JamTopic, language: str, support: str, items: list[LearnedItem]) -> JamPlanOutput | None:
        if self.coach is None:
            return None
        try:
            return self.coach.generate_structured(
                build_jam_plan_prompt(
                    topic=topic.prompt_en, learning_language=language, support_language=support,
                    items=[(item.concept_id, item.text, item.kind, item.meaning) for item in items],
                ),
                JamPlanOutput, system_prompt=JAM_PLAN_SYSTEM_PROMPT, temperature=0.4, max_tokens=2500,
            )
        except Exception as exc:
            # A basic plan from trusted items is used instead; nothing invalid is accepted.
            logger.warning("jam plan unavailable error=%s", type(exc).__name__)
            return None

    # --- Live chunks -----------------------------------------------------------

    def live(self, user, token: str, sequence: int, audio: SpeechAudio) -> JamLiveView:
        ticket = self._ticket(user, token)
        require_voice_consent(self.consent, user.id)
        if not 0 <= sequence <= MAX_LIVE_SEQUENCE:
            raise SpeakingPracticeError("invalid_input", "jam_sequence_invalid", "Invalid chunk sequence.")
        if self.transcriber is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        text = ""
        if voice_activity(audio).has_speech:
            try:
                text = self.transcriber.transcribe(audio, language_code=ticket.language_code).text
            except NoSpeechDetected:
                text = ""
            except SpeechProviderFailure as exc:
                raise provider_failure_error(exc) from exc
        require_voice_consent(self.consent, user.id)
        hints = list(ticket.hints)
        return JamLiveView(
            sequence=sequence, text=text,
            used_hint_ids=used_hint_ids(text, hints, ticket.language_code) if text else [],
            suggested_hint_ids=suggested_hint_ids(text, hints, ticket.language_code) if text else [],
        )

    # --- Report ----------------------------------------------------------------

    def report(self, user, token: str, audio: SpeechAudio) -> JamReportView:
        ticket = self._ticket(user, token)
        require_voice_consent(self.consent, user.id)
        if self.transcriber is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        topic = find_topic(ticket.topic_id)
        if topic is None:
            raise SpeakingPracticeError("invalid_input", "jam_ticket_invalid", "This JAM session is not valid.")
        activity = voice_activity(audio)
        if activity.speech_ms < 1500:
            raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.")
        try:
            transcript = self.transcriber.transcribe(audio, language_code=ticket.language_code).text
        except NoSpeechDetected as exc:
            raise SpeakingPracticeError("invalid_input", "no_speech_detected", "No speech was detected.") from exc
        except SpeechProviderFailure as exc:
            raise provider_failure_error(exc) from exc

        require_voice_consent(self.consent, user.id)
        hints = list(ticket.hints)
        used = used_hint_ids(transcript, hints, ticket.language_code)
        units = spoken_unit_count(transcript, ticket.language_code)
        metrics = JamMetricsView(
            duration_ms=audio.duration_ms, speech_ms=activity.speech_ms, word_count=units,
            words_per_minute=units_per_minute(units, activity.span_ms),
            filler_count=filler_count(transcript, ticket.language_code),
            long_pause_count=activity.long_pause_count, longest_pause_ms=activity.longest_pause_ms,
        )
        review = self._review(topic, ticket, transcript, used)
        require_voice_consent(self.consent, user.id)
        hint_text = {hint.hint_id: hint.forms[0] for hint in hints if hint.forms}
        corrections, missed = [], []
        if review is not None:
            for item in review.corrections:
                if is_grounded_quote(item.quote, transcript) and normalize_for_matching(item.quote) != \
                        normalize_for_matching(item.better):
                    corrections.append(JamCorrectionView(
                        quote=item.quote.strip(), better=item.better.strip(),
                        explanation=item.explanation.strip(), kind=item.kind))
            seen = set()
            for item in review.missed_opportunities:
                if item.item_id in hint_text and item.item_id not in used and item.item_id not in seen:
                    seen.add(item.item_id)
                    missed.append(JamMissedOpportunityView(
                        hint_id=item.item_id, text=hint_text[item.item_id], example=item.example.strip()))
        scored: list = []
        pronunciation = self._pronunciation(audio, transcript, ticket.language_code, scored)
        require_voice_consent(self.consent, user.id)
        record_pronunciation(self.scores, user.id, language_code=ticket.language_code, source="jam", results=scored)
        record_activity(self.activity, user.id, language_code=ticket.language_code, source="jam",
                        seconds=audio.duration_ms // 1000)
        return JamReportView(
            topic=JamTopicPromptView(id=topic.id, title=topic.title(ticket.support_language_code),
                                     prompt=topic.prompt_en),
            transcript=transcript, metrics=metrics, used_hint_ids=used, hint_count=len(hints),
            feedback_status="ready" if review is not None else "unavailable",
            summary=review.summary.strip() if review is not None else None,
            strengths=[text.strip() for text in review.strengths if text.strip()] if review is not None else [],
            corrections=corrections, missed_opportunities=missed,
            on_topic=review.on_topic if review is not None else None,
            pronunciation=pronunciation,
        )

    def _review(self, topic: JamTopic, ticket: JamTicket, transcript: str, used: list[str]) -> JamReviewOutput | None:
        if self.coach is None:
            return None
        try:
            return self.coach.generate_structured(
                build_jam_review_prompt(
                    topic=topic.prompt_en, learning_language=ticket.language_code,
                    support_language=ticket.support_language_code, transcript=transcript,
                    hints=[(hint.hint_id, hint.forms[0]) for hint in ticket.hints if hint.forms],
                    used_hint_ids=used,
                ),
                JamReviewOutput, system_prompt=JAM_REVIEW_SYSTEM_PROMPT, temperature=0.2, max_tokens=2500,
            )
        except Exception as exc:
            logger.warning("jam review unavailable error=%s", type(exc).__name__)
            return None

    def _pronunciation(self, audio: SpeechAudio, transcript: str, language: str, scored: list) -> JamPronunciationView | None:
        # Two-pass assessment: the verbatim transcript is the reference for free speech.
        if (self.assessor is None or not self.assessor.supports(language)
                or audio.duration_ms > MAX_PRONUNCIATION_MS or len(transcript) > 1500):
            return None
        try:
            result = self.assessor.assess(audio, reference_text=transcript, language_code=language)
        except (NoSpeechDetected, SpeechProviderFailure):
            return None
        scored.append(result)
        weak = [word.word for word in sorted(result.words, key=lambda word: word.accuracy)
                if word.error_type == PronunciationErrorType.MISPRONUNCIATION or word.accuracy < 60]
        return JamPronunciationView(
            band=feedback_band(result.scores.pronunciation), scores=scores_view(result),
            weak_words=list(dict.fromkeys(weak))[:6],
        )

    # --- Helpers ---------------------------------------------------------------

    def _languages(self, user) -> tuple[str, str]:
        profile = self.preferences.get_profile_for_user(user.id)
        if profile is None or not profile.language_code:
            raise SpeakingPracticeError("conflict", "language_profile_required",
                                        "Choose your learning language first.")
        return profile.language_code, profile.support_language_code or "en"

    def _ticket(self, user, token: str) -> JamTicket:
        if self.tickets is None:
            raise SpeakingPracticeError(*_UNAVAILABLE)
        try:
            ticket = self.tickets.read(token)
        except InvalidJamTicket as exc:
            raise SpeakingPracticeError("invalid_input", "jam_ticket_invalid",
                                        "This JAM session has expired. Start a new one.") from exc
        if ticket.user_id != user.id:
            raise SpeakingPracticeError("invalid_input", "jam_ticket_invalid",
                                        "This JAM session has expired. Start a new one.")
        return ticket


def _clean_triggers(triggers: list[str], item: LearnedItem, language: str) -> tuple[str, ...]:
    forms = {normalize_for_matching(form) for form in item.forms}
    cleaned = []
    for trigger in triggers:
        text = " ".join(trigger.split())
        normalized = normalize_for_matching(text)
        if not normalized or len(text) > 40 or normalized in forms:
            continue
        if any(contains_form(text, form, language) for form in item.forms):
            continue
        cleaned.append(text)
    return tuple(dict.fromkeys(cleaned))[:6]


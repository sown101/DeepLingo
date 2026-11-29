"""Composition of speaking-practice services and the voice companion.

Routers reference these factories; tests override the same function objects.
Provider construction failures leave the capability unavailable (fail closed)
instead of failing unrelated API startup.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from functools import lru_cache
from uuid import UUID

from fastapi import HTTPException, status

from app.bootstrap.wiring.activity import build_activity_service
from app.modules.activity.infrastructure.repositories import ActivityLogRepository
from app.platform.rate_limit import SlidingWindowLimiter
from app.bootstrap.wiring.clients import redis_client, request_limiter
from app.bootstrap.wiring.providers import language_model as _language_model
from app.bootstrap.wiring.providers import pronunciation_assessor as _pronunciation_assessor
from app.bootstrap.wiring.providers import speech_synthesizer as _speech_synthesizer
from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.bootstrap.wiring.content import get_word_concept_service
from app.modules.learning.application.agent.ports import DictionarySense, DictionaryWord
from app.modules.learning.application.agent.regions import StudyRegions as _StudyRegions
from app.modules.content.infrastructure.repositories.learner_video_workspaces import (
    LearnerVideoWorkspaceRepository,
)
from app.modules.learning.application.agent.text import TextChannel
from app.modules.learning.application.agent.setup import ConversationSetup
from app.modules.learning.application.study_plan import ConversationFollowUpService
from app.modules.learning.infrastructure.study_plans import StudyPlanRepository
from app.modules.learning.application.learned_items import LearnedItemCatalog
from app.modules.learning.application.shadowing import ShadowingPracticeService
from app.modules.learning.application.speech_transcription import SpeechTranscriber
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
from app.modules.learning.infrastructure.speaking_activity import PronunciationScoreRepository
from app.modules.learning.infrastructure.speech.companion_tickets import SignedCompanionTicketCodec
from app.modules.review.infrastructure.review_states import ReviewStateRepository
from app.modules.review.application.readiness import ReviewReadiness as _DueInLanguage

SPEAKING_LIMITS = {
    "shadowing": (30, 300.0),
    "companion_start": (30, 3600.0),
    "companion_turn": (200, 3600.0),
    # A word read aloud (dictionary or saved card). The notebook can read a page of words in a row.
    "word_audio": (120, 300.0),
}


def _require_database():
    if not supabase_service:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"code": "speech_service_unavailable",
                                    "message": "Speech practice is temporarily unavailable."})
    return supabase_service


def speaking_ticket_secret() -> bytes | None:
    if settings.SPEAKING_TICKET_SECRET:
        return settings.SPEAKING_TICKET_SECRET.encode("utf-8")
    if settings.SUPABASE_SERVICE_ROLE_KEY:
        # Domain-separated derivation; the service key itself never signs tickets.
        # The label keeps its historical name: changing it would change the companion ticket key.
        return hmac.new(settings.SUPABASE_SERVICE_ROLE_KEY.encode("utf-8"),
                        b"deeplingo/speaking-jam-ticket/v1", hashlib.sha256).digest()
    return None


@lru_cache(maxsize=1)
def get_speaking_rate_limiter() -> SlidingWindowLimiter:
    return request_limiter(SPEAKING_LIMITS)


def _practice_log(client):
    """M1 S4: the learner's practice log (learning-owned)."""
    from app.modules.learning.application.practice_log import PracticeLogService
    return PracticeLogService(
        read_event=ActivityLogRepository(client).by_event,
        library=LearnerVideoRepository(client), videos=VideoRepository(client),
        transcripts=VideoTranscriptRepository(client), segments=TranscriptSegmentRepository(client),
        learning_log=build_activity_service(client),
    )


def get_practice_log_service():
    return _practice_log(_require_database())


class _RegionQuestions:
    """M1 S6: read-only adapter over the current region's questions (content data, keys included)."""

    def __init__(self, workspace):
        self.workspace = workspace

    def current(self, user, library_item_id: UUID):
        from app.modules.content.application.library import LearnerLibraryError
        from app.modules.learning.application.practice_log import PracticeLogError
        from app.modules.learning.application.region_questions import CurrentRegionQuestionSet, RegionQuestionItem
        try:
            current = self.workspace.current_region_questions(user, library_item_id)
        except LearnerLibraryError as exc:
            raise PracticeLogError(exc.status_code, exc.code, str(exc)) from exc
        return CurrentRegionQuestionSet(
            status=current.status, transcript_id=current.transcript_id, region_id=current.region_id,
            questions=tuple(RegionQuestionItem(
                id=row.id, position=row.position, question=row.question, options=tuple(row.options),
                correct_index=row.correct_index, evidence_segment_id=row.evidence_segment_id,
                evidence_quote=row.evidence_quote, explanation=row.explanation,
            ) for row in current.questions),
        )


def _study_regions(client) -> "_StudyRegions":
    return _StudyRegions(
        workspaces=LearnerVideoWorkspaceRepository(client), library=LearnerVideoRepository(client),
        videos=VideoRepository(client), transcripts=VideoTranscriptRepository(client),
        segments=TranscriptSegmentRepository(client),
    )


def get_region_result_service():
    """The result card of a study region, read back from the learning log."""
    from app.modules.learning.application.region_result import RegionResultService
    return RegionResultService(read_totals=ActivityLogRepository(_require_database()).region_totals)


def get_region_question_service():
    """M1 S6: region comprehension questions; answers go to the practice log only."""
    from app.bootstrap.wiring.content import get_video_workspace_service
    from app.modules.learning.application.region_questions import RegionQuestionService
    client = _require_database()
    return RegionQuestionService(questions=_RegionQuestions(get_video_workspace_service()),
                                 transcripts=VideoTranscriptRepository(client),
                                 learning_log=build_activity_service(client),
                                 read_event=ActivityLogRepository(client).by_event)


# Dictation checks and lookups are small; bound runaway client loops only.
PRACTICE_LOG_LIMITS = {"practice_event": (600, 3600.0)}


@lru_cache(maxsize=1)
def get_practice_log_limiter() -> SlidingWindowLimiter:
    return request_limiter(PRACTICE_LOG_LIMITS)


def get_shadowing_practice_service() -> ShadowingPracticeService:
    from app.bootstrap.wiring.learner import get_agent_signals_service
    client = _require_database()
    return ShadowingPracticeService(
        library=LearnerVideoRepository(client),
        videos=VideoRepository(client),
        transcripts=VideoTranscriptRepository(client),
        segments=TranscriptSegmentRepository(client),
        assessor=_pronunciation_assessor(),
        scores=PronunciationScoreRepository(client),
        consent=get_agent_signals_service(), learning_log=build_activity_service(client),
    )


def get_word_speech_service():
    """A dictionary word read aloud, and one attempt at saying it. The service holds the audio cache."""
    return _word_speech_service()


@lru_cache(maxsize=1)
def _word_speech_service():
    from app.bootstrap.wiring.learner import get_agent_signals_service
    from app.modules.content.infrastructure.repositories.dictionary_entries import DictionaryEntryRepository
    from app.modules.learning.application.word_speech import WordSpeechService
    client = _require_database()
    return WordSpeechService(dictionary=DictionaryEntryRepository(client), synthesizer=_speech_synthesizer(),
                             assessor=_pronunciation_assessor(), consent=get_agent_signals_service(),
                             scores=PronunciationScoreRepository(client), learning_log=build_activity_service(client))


def companion_ticket_secret() -> bytes | None:
    base_secret = speaking_ticket_secret()
    if base_secret is None:
        return None
    # Domain-separated from the base speaking secret so the two can never be confused.
    return hmac.new(base_secret, b"deeplingo/speaking-companion-ticket/v1", hashlib.sha256).digest()


@lru_cache(maxsize=1)
def _companion_ticket_codec() -> SignedCompanionTicketCodec | None:
    secret = companion_ticket_secret()
    return SignedCompanionTicketCodec(secret, ttl_seconds=900) if secret else None


@lru_cache(maxsize=1)
def companion_sessions():
    """Where text conversations live between turns. They hold learner text, so only the transient Redis of
    COMPANION_SESSION_TEXT_REDIS_URL may keep them (the store refuses one that writes to disk); without it, this
    process's memory (one API process only: a second process would not see the conversation)."""
    from app.modules.learning.application.agent.conversation import MemorySessionStore
    from app.modules.learning.infrastructure.agent_state import RedisSessionStore
    if settings.COMPANION_SESSION_TEXT_REDIS_URL:
        return RedisSessionStore(redis_client(settings.COMPANION_SESSION_TEXT_REDIS_URL))
    return MemorySessionStore()


class _DictionaryLookup:
    """Adapter: the content module's dictionary search (no translation call)."""

    def __init__(self, words):
        self.words = words

    def lookup(self, word: str, *, language_code: str) -> list[DictionaryWord]:
        return [DictionaryWord(
            headword=entry.headword,
            senses=tuple(DictionarySense(text=sense.text, part_of_speech=sense.part_of_speech, sense_id=sense.sense_id)
                         for sense in entry.senses),
            source_name=entry.source_name, source_license=entry.source_license, source_url=entry.source_url,
            entry_id=entry.entry_id,
        ) for entry in self.words.search(language_code=language_code, query=word)]


class _DueConcepts:
    """Read-only adapter over review data for the companion's review entry point."""

    def __init__(self, states: ReviewStateRepository):
        self.states = states

    def due_concept_ids(self, user_id: UUID, *, language_code: str, limit: int) -> list[str]:
        rows = self.states.list_due_for_user(user_id=user_id, due_at=datetime.now(UTC), limit=limit,
                                             language_code=language_code, eligible_only=True)
        return list(dict.fromkeys(str(row.concept_id) for row in rows))


class _VideoTopics:
    """The title of the newest Library video in which each word occurs: a temporary topic for due words that
    are in no notebook (read-only, best effort)."""

    MAX_VIDEOS = 50

    def __init__(self, library, videos, objects):
        self.library, self.videos, self.objects = library, videos, objects

    def titles_for(self, user_id, concept_ids):
        wanted = [UUID(value) for value in concept_ids]
        associations = self.library.list_for_user(user_id, limit=self.MAX_VIDEOS)  # newest first
        video_ids = list(dict.fromkeys(item.video_id for item in associations))
        if not video_ids or not wanted:
            return {}
        titles = {video_id: video.title for video_id, video in self.videos.get_many_by_ids(video_ids).items()
                  if (video.title or "").strip()}
        rank = {video_id: index for index, video_id in enumerate(video_ids)}
        found: dict[str, tuple[int, str]] = {}
        for occurrence in self.objects.list_for_videos_concepts(video_ids, wanted):
            title = titles.get(occurrence.video_id)
            if title is None:
                continue
            key, order = str(occurrence.concept_id), rank[occurrence.video_id]
            if key not in found or order < found[key][0]:
                found[key] = (order, title)
        return {key: title for key, (_, title) in found.items()}


def _conversation_dependencies(client) -> dict:
    from app.modules.learning.application.selected_targets import SelectedTargetCatalog
    from app.modules.content.application.library_occurrences import LibraryOccurrenceService
    from app.modules.learner.infrastructure.saved_concepts import SavedConceptRepository
    from app.modules.content.infrastructure.repositories.sense_translations import SenseTranslationRepository
    from app.modules.learner.infrastructure.word_groups import WordGroupItemRepository, WordGroupRepository
    from app.modules.learning.application.focus_words import FocusWordChooser
    targets, group_items = SavedConceptRepository(client), WordGroupItemRepository(client)
    concepts = ConceptRepository(client)
    library, videos = LearnerVideoRepository(client), VideoRepository(client)
    transcripts, segments = VideoTranscriptRepository(client), TranscriptSegmentRepository(client)
    preferences = UserLanguagePreferenceRepository(client)
    objects = LearningObjectRepository(client)
    states = ReviewStateRepository(client)
    due = _DueConcepts(states)
    target_catalog = SelectedTargetCatalog(
        targets=targets, active_ids=targets.active_ids,
        matching_forms=targets.matching_forms,
        concepts=concepts, meanings=SenseTranslationRepository(client),
        occurrences=LibraryOccurrenceService(
            library=library, videos=videos, transcripts=transcripts, objects=objects,
            segments=segments, concepts=concepts,
        ),
    )
    return dict(
        preferences=preferences, target_catalog=target_catalog, library=library, videos=videos,
        transcripts=transcripts, segments=segments, due=due,
        focus=FocusWordChooser(due=due, groups=WordGroupRepository(client), group_items=group_items,
                               membership=group_items.membership, targets=targets, catalog=target_catalog,
                               video_topics=_VideoTopics(library, videos, objects)),
        catalog=LearnedItemCatalog(library=library, videos=videos, learning_objects=objects, concepts=concepts),
        word_lookup=_DictionaryLookup(get_word_concept_service()),
        follow_ups=ConversationFollowUpService(preferences=preferences, library=library, videos=videos,
                                               reviews=_DueInLanguage(states, concepts),
                                               store=StudyPlanRepository(client)),
        regions=_study_regions(client),
    )


def get_conversation_setup() -> ConversationSetup:
    return ConversationSetup(**_conversation_dependencies(_require_database()))


def get_companion_service() -> TextChannel:
    from app.bootstrap.wiring.learner import get_agent_signals_service
    from app.bootstrap.wiring.session_events import get_session_events_service
    from app.bootstrap.wiring.agent import (
        agent_channels, get_agent_memory, get_context_builder, get_learner_facts,
        lazy_plan_editor, lazy_text_turn_tracing, lazy_video_regions,
    )
    client = _require_database()
    audio_model = _language_model(settings.SPEAKING_TRANSCRIPTION_MODEL)
    return TextChannel(
        setup=ConversationSetup(**_conversation_dependencies(client)),
        consent=get_agent_signals_service(), session_events=get_session_events_service(),
        pronunciation=_pronunciation_assessor(),
        model=_language_model(settings.COMPANION_MODEL or settings.SPEAKING_COACH_MODEL),
        transcriber=SpeechTranscriber(audio_model) if audio_model is not None else None,
        synthesizer=_speech_synthesizer(),
        tickets=_companion_ticket_codec(), sessions=companion_sessions(),
        facts=get_learner_facts(), memory=get_agent_memory(), context_builder=get_context_builder(), enabled="text" in agent_channels(),
        plan=lazy_plan_editor(), video_regions=lazy_video_regions(), tracing=lazy_text_turn_tracing(),
        learning_log=build_activity_service(client),
    )

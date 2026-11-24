from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4
import asyncio

import httpx
import pytest
from pydantic import ValidationError

from app.bootstrap.wiring.content import get_transcript_grammar_service
from app.modules.content.application.transcript_grammar import TranscriptGrammarService
from app.modules.content.application.transcript_parts import fallback_parts
from app.modules.content.application.word_lookup import WordLookupService
from app.modules.content.domain.word_lookup import snap_selection
from app.modules.content.infrastructure.gemini_transcription import parse_clock
from app.modules.content.infrastructure.sources import YouTubeContentProvider
from app.modules.content.infrastructure.youtube import YouTubeService
from app.modules.identity.domain.errors import AuthenticationUnavailable
from app.modules.identity.infrastructure.jwt_verifier import SupabaseJWTVerifier
from app.modules.learner.application.learner_model import LearnerModelError, LearnerModelService
from app.modules.learner.application.speech_transcripts import SpeechTranscriptService
from app.modules.learner.domain.speech_transcripts import StoredTranscript, TranscriptTurn
from app.modules.learning.application.agent.client_resume import ReattachableChannel
from app.modules.learning.application.agent.context import ContextBuilder
from app.modules.learning.application.agent.realtime_port import RealtimeUnavailable, Resumed, ResumptionUpdate
from app.modules.learning.application.agent.realtime_resume import ResumableConnection
from app.modules.learning.application.agent.tools import ToolRegistry
from app.modules.learning.application.session_events import ExtractedUses, SessionText, confirmed_uses
from app.modules.learning.infrastructure.speech import gemini_live
from app.modules.practice.application.review import PracticeError
from app.modules.practice.domain.exercises import compact_assessment
from app.modules.review.domain.models import FSRSState, ReviewGrade, ReviewState, initial_review_state
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.platform.config import Settings
from app.platform.supabase import probe_database

from tests.content.test_transcript_parts import segments
from tests.practice.test_review import EN, USER, answer, make_review


def test_learning_step_survives_persistence():
    adapter = FSRSAdapter()
    state = initial_review_state(user_id=uuid4(), concept_id=uuid4())
    reviewed_at = datetime.now(UTC)
    first = adapter.apply(review_state=state, grade=ReviewGrade.GOOD, reviewed_at=reviewed_at).review_state
    reloaded = ReviewState.model_validate_json(first.model_dump_json(by_alias=True))
    second = adapter.apply(review_state=reloaded, grade=ReviewGrade.GOOD, reviewed_at=first.due_at).review_state
    assert first.state == FSRSState.LEARNING
    assert second.state == FSRSState.REVIEW
    assert second.step is None


def test_legacy_relearning_card_without_step_can_graduate():
    adapter = FSRSAdapter()
    state = ReviewState(user_id=uuid4(), concept_id=uuid4(), fsrs_state="relearning",
                        due_at=datetime.now(UTC), stability=2.0, difficulty=5.0, reps=4)
    result = adapter.apply(review_state=state, grade=ReviewGrade.GOOD, reviewed_at=state.due_at)
    assert result.review_state.state == FSRSState.REVIEW


@pytest.mark.asyncio
async def test_grammar_redo_does_not_keep_original_learner_sentence():
    facts = Mock(spec=["create_request"])
    facts.create_request.return_value = "created"
    point = "en.a1.present"
    session = SimpleNamespace(
        facts=facts, learner_said=lambda: "I goes to school.", study_requests=0,
        redo_points=set(), corrections=0, error_codes=[], note_support=lambda *_: None,
        lesson_menu=SimpleNamespace(lessons={point: ("Present",)}), user=SimpleNamespace(id=uuid4()),
        ticket=SimpleNamespace(language_code="en", support_language_code="vi"),
    )
    result = await ToolRegistry(facts=facts)._show_correction(session, {
        "quote": "I goes to school.", "suggestion": "I go to school.",
        "note": "Try the present tense.", "grammar_point": point,
    })
    assert result.response["study_request"] == "created"
    assert facts.create_request.call_args.kwargs["reason"] is None
    assert result.correction["quote"] == "I goes to school."


def test_auth_server_outage_is_not_an_invalid_token(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: httpx.Response(503))
    verifier = SupabaseJWTVerifier(SimpleNamespace(
        SUPABASE_URL="https://example.test", SUPABASE_KEY="fake-test-key",
        SUPABASE_JWT_VERIFICATION_MODE="auth-server",
    ))
    with pytest.raises(AuthenticationUnavailable):
        verifier.verify("fixture-token")


def test_invalid_language_does_not_create_learner_profile():
    profiles = Mock()
    profiles.get_by_user_id.return_value = None
    languages = Mock()
    languages.get_active.return_value = None
    model = LearnerModelService(profiles=profiles, languages=languages, language_preferences=Mock())
    with pytest.raises(LearnerModelError):
        model.initialize(SimpleNamespace(id=uuid4()), language_codes=["zz"])
    profiles.upsert_current_user.assert_not_called()


@pytest.mark.parametrize(("source", "language"), [("one two three four five", "en"), ("学习中文的时候", "zh"), ("你，好", "zh")])
def test_dictionary_lookup_preserves_selection_outside_expansion_window(source, language):
    dictionary = Mock()
    dictionary.list_by_headwords.return_value = []
    service = WordLookupService(library=None, videos=None, transcripts=None, segments=None,
                                preferences=None, dictionary=dictionary, provider=None)
    start, end = snap_selection(source, 0, len(source), language)
    window, entries = service.best_unit(source, start, end, language)
    assert (window.start, window.end) == (start, end)
    assert entries == []


def test_authored_explanation_can_use_prepared_word_meaning():
    concept = str(uuid4())
    point = {"key": "en.a1.present", "title": "Present", "pattern": "I + verb", "explanation": "Present tense"}
    reference = {"concept_id": concept, "raw_ai_diagnostics": {"enrichment": {
        "concept_id": concept, "concept_sense_key": "know", "source_language_code": "en",
        "target_language_code": "vi", "contextual_meaning": "biết",
    }}}
    result, keys = TranscriptGrammarService._authored([point], [(reference, {"sense_key": "know"}, "know")], "vi", "en")
    assert keys == ["en.a1.present"]
    assert result.important_words.text == "know: biết"


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_transcript_timestamp_is_rejected(value):
    with pytest.raises(ValueError):
        parse_clock(value)


def test_caption_merge_flushes_last_text_before_empty_fragments():
    result = YouTubeService()._merge_transcript_segments([
        {"text": "last words", "start": 0, "duration": 1},
        {"text": "", "start": 1, "duration": 1},
    ])
    assert [row["text"] for row in result] == ["last words"]


def test_invalid_use_does_not_discard_following_valid_use_of_same_word():
    concept = uuid4()
    data = SessionText(id=uuid4(), user_id=uuid4(), language_code="en", context_key="home:fixture",
                       ended_at=datetime.now(UTC),
                       targets=[{"concept_id": concept, "text": "test", "meaning": "check", "forms": ["test"]}],
                       turns=[{"text": "I test the water."}])
    use = {"concept_id": concept, "turn": 0, "used_form": "test", "correct_usage": True, "meaning_matches": True}
    output = ExtractedUses(uses=[{**use, "quote": "An unsupported quote."}, {**use, "quote": "I test the water."}])
    assert [event["concept_id"] for event in confirmed_uses(data, output)] == [str(concept)]



def test_revision_detects_changed_question_and_listening_hides_the_written_word():
    from app.modules.practice.application.review import ReviewService

    original = make_review([EN])
    service = ReviewService(store=original.store, cards=original.service.cards, adapter=FSRSAdapter(),
                            revision_secret="synthetic-review-secret")
    prompt = service.due(USER, "en", mode="listening")["cards"][0]
    assert prompt["text"] != EN.text and prompt["reading"] is None
    assert prompt["revision"] and EN.text in prompt["exercise"]["prompt"]["options"]

    outgoing = service.due(USER, "en", mode="choice")["cards"][0]
    request = replace(answer(EN, "choice"), revision=outgoing["revision"])
    service.cards = Mock(wraps=service.cards)
    service.cards.cards.return_value = {EN.concept_id: replace(EN, meaning="a changed meaning")}
    with pytest.raises(PracticeError, match="exercise changed") as error:
        service.answer(request)
    assert error.value.status_code == 409 and original.log.of("choice") == []


def test_readiness_rejects_a_publishable_key_and_probes_a_private_service_table(monkeypatch):
    from app.platform.config import settings

    read = Mock(return_value=SimpleNamespace(is_success=True))
    monkeypatch.setattr(httpx, "get", read)
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://synthetic.invalid")
    monkeypatch.setattr(settings, "SUPABASE_KEY", "publishable-fixture")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    assert probe_database() is False
    read.assert_not_called()
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "service-fixture")
    assert probe_database() is True
    assert read.call_args.args[0].endswith("/rest/v1/learner_activity_log")


@pytest.mark.parametrize(("provider", "url", "model"), [
    ("custom", "http://provider.invalid", "example-model"),
    ("openrouter", "https://openrouter.ai/api/v1", "openrouter/free"),
])
def test_release_settings_validate_https_and_the_companion_override(provider, url, model):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ENVIRONMENT="staging", AI_PROVIDER=provider,
                 AI_PROVIDER_DEPLOYMENT_CLASS="production_eligible", AI_API_KEY="synthetic",
                 AI_BASE_URL=url, AI_MODEL_NAME="test/paid", COMPANION_MODEL=model)


def test_grammar_factory_wires_the_normal_route_without_provider_credentials(monkeypatch):
    from app.bootstrap.wiring import content

    monkeypatch.setattr(content, "supabase_service", Mock())
    factory = Mock(side_effect=AssertionError("a provider should be lazy"))
    monkeypatch.setattr(content, "OpenAICompatibleLLMProvider", factory)
    assert isinstance(get_transcript_grammar_service(), TranscriptGrammarService)
    factory.assert_not_called()


def test_caption_selection_does_not_relabel_english_as_chinese():
    assert "en" not in YouTubeContentProvider()._language_priority("zh")


def test_study_part_does_not_span_a_missing_sentence_or_offer_a_too_long_sentence():
    track = uuid4()
    rows = segments(track, 3)
    rows[1] = rows[1].model_copy(update={"end_ms": 310_000})
    parts = fallback_parts(rows)
    assert [(part.start_segment_id, part.end_segment_id) for part in parts] == [
        (rows[0].id, rows[0].id), (rows[2].id, rows[2].id),
    ]


def test_pronunciation_persists_only_labels_from_its_reference():
    saved = compact_assessment({"recognized_text": "private phrase", "words": [
        {"word": "FIXTURE", "accuracy": 100}, {"word": "personal name", "accuracy": 5},
    ]}, "fixture")
    assert saved == {"words": [{"word": "fixture", "accuracy": 100}]}


def test_profile_consent_is_refetched_and_memory_keeps_references_only():
    session = uuid4()
    memory = Mock()
    memory.list_for_learner.return_value = [{
        "id": str(uuid4()), "language_code": "en", "text": "Fixture", "kind": "goal",
        "evidence": [{"session_id": str(session), "turn_index": 0, "quote": "private text"}],
    }]
    facts = SimpleNamespace(profile_brief_cacheable=False,
                            profile_brief=Mock(side_effect=["- interests: music", ""]),
                            declared_level=lambda *a: None, recent_activity=lambda *a, **kw: [],
                            due_counts=lambda *a: {}, study_requests=lambda *a, **kw: [])
    builder = ContextBuilder(facts, memory=memory)
    first = builder.build(USER, "en", "vi")
    assert "music" in first.profile and "(recall)" in first.render()
    assert first.memory[0]["evidence"] == [{"session_id": str(session), "turn_index": 0}]
    assert builder.build(USER, "en", "vi").profile == ""
    memory.list_for_learner.assert_called_once()


def test_transcript_cursor_preserves_other_turns_with_the_same_time():
    at = datetime.now(UTC)
    user = uuid4()
    turns = [
        StoredTranscript(
            **TranscriptTurn(session_id=uuid4(), turn_index=index, language_code="en", learner_text="Fixture",
                             occurred_at=at).model_dump(), id=uuid4(), user_id=user)
        for index in range(3)
    ]
    turns.sort(key=lambda turn: turn.id, reverse=True)

    def page(*_, before, limit, before_id=None, **__):
        return [turn for turn in turns if before is None or (turn.occurred_at, turn.id) < (before, before_id)][:limit]

    store = SimpleNamespace(list_page=page)
    service = SpeechTranscriptService(consents=None, transcripts=store)
    first = service.page(user, limit=2)
    stamp, row_id = first.next_before.split("|")
    second = service.page(user, before=datetime.fromisoformat(stamp), before_id=turns[1].id, limit=2)
    assert row_id == str(turns[1].id) and [turn.id for turn in second.transcripts] == [turns[2].id]


@pytest.mark.asyncio
async def test_socket_resume_catches_events_created_while_a_replay_frame_is_in_flight():
    old = AsyncMock()
    channel = ReattachableChannel(old, user_id=uuid4())
    await channel.send_json({"type": "first"})
    attached = Mock()
    caught = []

    async def send(event):
        caught.append(event["type"])
        if event["type"] == "first":
            await channel.send_json({"type": "during_replay"})

    attached.send_json = send
    assert await channel.attach(attached, 0)
    assert caught == ["first", "during_replay"]


@pytest.mark.asyncio
async def test_provider_reconnect_does_not_wait_for_its_own_event_reader():
    async def events():
        yield ResumptionUpdate(handle="fixture", resumable=True)
        yield "message"

    old = SimpleNamespace(events=events, send_tool_response=AsyncMock(side_effect=RealtimeUnavailable("closed")),
                          close=AsyncMock())
    replacement = SimpleNamespace(send_tool_response=AsyncMock())
    voice = SimpleNamespace(open=AsyncMock(return_value=replacement))
    connection = ResumableConnection(voice, old, open_args={})
    stream = connection.events()
    assert await anext(stream) == "message"
    await asyncio.wait_for(connection.send_tool_response("id", "fixture", {}), 0.2)
    replacement.send_tool_response.assert_awaited_once_with("id", "fixture", {})
    assert isinstance(await anext(stream), Resumed)
    await stream.aclose()


@pytest.mark.asyncio
async def test_provider_socket_closes_when_setup_json_is_invalid(monkeypatch):
    ws = SimpleNamespace(send=AsyncMock(), recv=AsyncMock(return_value="malformed"), close=AsyncMock())
    monkeypatch.setattr(gemini_live, "connect", AsyncMock(return_value=ws))
    voice = gemini_live.GeminiLiveVoice(project="fixture", region="global", model="fixture", token_provider=lambda _: "token")
    with pytest.raises(RealtimeUnavailable):
        await voice.open(language_code="en", instruction="Fixture", silence_ms=1000)
    ws.close.assert_awaited_once()


def test_question_retry_rejects_a_different_result_without_storing_the_option():
    from app.modules.learning.application.practice_log import PracticeLogError
    from app.modules.learning.application.region_questions import RegionQuestionAnswerRequest
    from tests.learning.test_region_questions import ITEM, QUESTION, USER, make

    service, log = make()
    service.read_event = lambda user_id, event_id: next(
        (entry for entry in log.entries if entry.user_id == user_id and entry.client_event_id == event_id), None,
    )
    event_id = uuid4()
    first = RegionQuestionAnswerRequest(id=event_id, selected_option=1)
    assert not service.answer(USER, ITEM, QUESTION.id, first).correct
    assert service.answer(USER, ITEM, QUESTION.id, first).status == "reused"
    changed = RegionQuestionAnswerRequest(id=event_id, selected_option=0)
    with pytest.raises(PracticeLogError, match="already used") as error:
        service.answer(USER, ITEM, QUESTION.id, changed)
    assert error.value.status_code == 409
    assert [row.detail for row in log.of("region_question")] == [{"question_id": str(QUESTION.id)}]


def test_word_image_route_limits_external_searches_and_keeps_the_cached_image():
    from app.modules.content.api.playback import WordImagesRequest, read_word_images
    from app.platform.rate_limit import SlidingWindowLimiter
    from tests.learner.test_notebook_tools import FakeImages, reference

    concept = SimpleNamespace(id=uuid4(), language_code="en", canonical_text="harbour")
    images = FakeImages([{"concept_id": concept.id, "image_url": "old", "search_term": "harbour", "result_index": 1}])
    search = Mock()
    search.search.return_value = None
    service, _ = reference(concept=concept, images=images, search=search)
    request = WordImagesRequest(concept_ids=[concept.id], refresh=concept.id)
    limiter = SlidingWindowLimiter({"image": (1, 3600.0)})
    user = SimpleNamespace(id=uuid4())

    assert read_word_images(request, user, service, limiter)[0].image_url == "old"
    assert read_word_images(request, user, service, limiter)[0].image_url == "old"
    search.search.assert_called_once_with("harbour", index=2)
    assert images.saved == [] and images.personal == {}


def test_export_scopes_custom_images_and_legacy_reviews_to_the_learner():
    from app.modules.content.infrastructure.data_export import WordImageDataSection
    from app.modules.review.infrastructure.data_export import ReviewDataSection
    from tests.learner.test_data_export import FakeClient

    learner, another, card, concept = (str(uuid4()) for _ in range(4))
    db = FakeClient({
        "learner_concept_images": [
            {"user_id": learner, "concept_id": concept, "image_url": "https://fixture.invalid/mine"},
            {"user_id": another, "concept_id": concept, "image_url": "https://fixture.invalid/theirs"},
        ],
        "review_history_archive": [
            {"user_id": learner, "entity": "review_state", "original_id": card,
             "snapshot": {"concept_id": concept, "review_mode": "audio_to_text", "stability": 13}},
            {"user_id": another, "entity": "review_event", "original_id": str(uuid4()), "snapshot": {}},
        ],
    })
    images = WordImageDataSection(db).export(learner)
    assert [row["image_url"] for row in images] == ["https://fixture.invalid/mine"]
    archived = ReviewDataSection(db).export(learner)["archived_review_history"]
    assert [row["id"] for row in archived] == [card]
    assert archived[0]["review_mode"] == "audio_to_text" and "stability" not in archived[0]


def test_enrichment_cache_rebuilds_when_the_neighboring_source_changes():
    from tests.content.test_learning_object_enrichment import LO_ID, make_service

    service, objects, provider = make_service()
    service.enrich(LO_ID, target_language_code="vi")
    original = objects.row.raw_ai_diagnostics["enrichment"]["source_context_hash"]
    service.segments.previous = service.segments.previous.model_copy(update={"text": "Different lead-in."})

    service.enrich(LO_ID, target_language_code="vi")

    current = objects.row.raw_ai_diagnostics["enrichment"]["source_context_hash"]
    assert current != original
    assert provider.calls == 2
    assert service.enrich(LO_ID, target_language_code="vi").status == "reused"
    assert provider.calls == 2


def test_voice_activity_uses_the_database_consent_check_while_text_still_records():
    from app.modules.activity.application.service import ActivityService
    from app.modules.activity.contracts import ActivityEntry

    log, requests = Mock(), Mock()
    log.insert_once.return_value = True
    decision = Mock(return_value=False)
    service = ActivityService(log=log, requests=requests, record_consented=decision)
    voice = ActivityEntry(user_id=uuid4(), language_code="en", client_event_id="voice-fixture",
                          kind="speaking_turn", outcome="done", detail={"channel": "voice"})
    assert service.record(voice) is False
    decision.assert_called_once_with(voice, None)
    log.insert_once.assert_not_called()

    message = voice.model_copy(update={"client_event_id": "text-fixture", "detail": {"channel": "text"}})
    assert service.record(message) is True
    log.insert_once.assert_called_once_with(message)


def test_speaking_analysis_and_hints_match_the_same_offered_form():
    from app.modules.learning.application.session_events import LearnerTurn, confirmed_uses
    from app.modules.learning.domain.speaking import HintMatcher
    from tests.learning.test_l2_session_events import output, sample

    base = sample()
    offered = "I'll"
    spoken = "I’ll go tomorrow."
    target = base.targets[0].model_copy(update={"text": offered, "forms": [offered]})
    data = base.model_copy(update={"targets": [target], "turns": [LearnerTurn(text=spoken)]})

    assert HintMatcher("fixture", (offered,)).used_in(spoken, "en")
    evidence = confirmed_uses(data, output(data, used_form=offered))
    assert [entry["kind"] for entry in evidence] == ["spontaneous_use"]


def test_agent_plan_edit_receives_the_remaining_turn_deadline():
    from datetime import timedelta

    from app.modules.learning.application.agent.core import AgentCore
    from app.modules.learning.application.agent.tools import ToolRegistry, tool_deadline
    from app.modules.learning.application.study_plan import PlanEdit
    from tests.learning.test_agent_actions import session_for

    editor = SimpleNamespace(edit_before=Mock(return_value=PlanEdit("added", uuid4(), "review", 4, edit_id=uuid4())))
    registry = ToolRegistry(plan=editor)
    core = AgentCore(registry, registry.specs(text=True))
    session = session_for()
    deadline = datetime.now(UTC) + timedelta(seconds=2)

    async def change_plan():
        context = tool_deadline.set(deadline)
        try:
            return await core.call(session, "edit_today", {"change": "add", "kind": "review"})
        finally:
            tool_deadline.reset(context)

    response = asyncio.run(change_plan())
    editor.edit_before.assert_called_once_with(session.user, session.day, change="add", kind="review",
                                                library_item_id=None, deadline=deadline)
    assert response.response["edited"] is True
    assert response.events[0]["edit_id"] == str(editor.edit_before.return_value.edit_id)


def test_voice_setup_needs_no_text_channel_dependencies(monkeypatch):
    from app.bootstrap.wiring import speaking
    from app.modules.learning.application.agent.setup import ConversationSetup

    monkeypatch.setattr(speaking, "_require_database", lambda: Mock())
    monkeypatch.setattr(speaking, "get_word_concept_service", lambda: Mock())
    for name in ("_language_model", "_speech_synthesizer", "_companion_ticket_codec", "companion_sessions"):
        monkeypatch.setattr(speaking, name, Mock(side_effect=AssertionError(name)))
    setup = speaking.get_conversation_setup()
    assert isinstance(setup, ConversationSetup)
    assert setup.target_catalog is not None


def test_a_translation_request_never_calls_the_model_when_the_version_is_claimed():
    from app.modules.content.application.segment_translation import SegmentTranslationService

    provider, store, leases = Mock(), Mock(), Mock()
    leases.claim.return_value = None
    store.translated_segment_ids.return_value = set()
    track = SimpleNamespace(id=uuid4(), language_code="en")
    rows = [SimpleNamespace(id=uuid4())]
    service = SegmentTranslationService(library=None, videos=None, transcripts=None, segments=None,
                                        preferences=None, translations=store, provider=provider,
                                        translation_leases=leases)
    result = service._translate_missing(track, rows, set(), "vi")
    assert result.status == "partial"
    leases.claim.assert_called_once_with(track.id, "vi")
    provider.generate_structured.assert_not_called()
    leases.release.assert_not_called()

    leases.claim.return_value = "fixture"
    store.translated_segment_ids.return_value = {rows[0].id}
    assert service._translate_missing(track, rows, set(), "vi").status == "ready"
    provider.generate_structured.assert_not_called()
    leases.release.assert_called_once_with(track.id, "vi", "fixture")



@pytest.mark.parametrize("kind", ["memory", "redis"])
def test_text_turn_replays_the_committed_response_after_a_lost_store_ack(kind, monkeypatch):
    from app.modules.identity.contracts import CurrentUser
    from app.modules.learning.application.agent.ports import SessionStoreUnavailable
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_agent_conversation_state import EXPIRED, UNAVAILABLE
    from tests.learning.test_companion import ITEM_ID, OTHER, USER, error_of, turn_output

    service = _text_service(kind, (turn_output(), turn_output(), turn_output()))
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)
    conversation = service.load(USER, first.session_ticket).id
    original_commit = service.sessions.commit_turn
    receipts = []

    def lose_ack(conversation_id, user_id, previous_token_id, state, *, ttl_seconds):
        assert original_commit(conversation_id, user_id, previous_token_id, state, ttl_seconds=ttl_seconds)
        receipts.append(state["text_turn_receipt"])
        raise SessionStoreUnavailable("fixture lost acknowledgement")

    with monkeypatch.context() as fixture:
        fixture.setattr(service.sessions, "commit_turn", lose_ack)
        assert error_of(lambda: service.turn(USER, first.session_ticket, text="I like flying")) == UNAVAILABLE

    assert len(receipts) == 2 and receipts[0] == receipts[1]
    assert "learner_transcript" not in receipts[0]["view"]
    calls = len(service.model.calls)
    replay = service.turn(USER, first.session_ticket, text="I  like flying")
    assert replay.turn == 1
    assert replay.learner_transcript == "I like flying"
    assert replay.session_ticket == receipts[0]["view"]["session_ticket"]
    assert service.turn(USER, first.session_ticket, text="I like flying") == replay
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="Try another topic")) == EXPIRED
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="I like flying", request="hint")) == EXPIRED
    assert error_of(lambda: service.turn(CurrentUser(id=OTHER), first.session_ticket, text="I like flying")) == EXPIRED
    assert len(service.model.calls) == calls

    next_view = service.turn(USER, replay.session_ticket, text="I want to travel")
    assert next_view.turn == 2
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="I like flying")) == EXPIRED
    service.finish(USER, next_view.session_ticket)
    assert service.sessions.get(conversation, USER.id) is None
    assert error_of(lambda: service.turn(USER, replay.session_ticket, text="I want to travel")) == EXPIRED



@pytest.mark.parametrize("kind", ["memory", "redis"])
def test_retry_after_lost_ack_cannot_overwrite_a_newer_turn(kind, monkeypatch):
    from app.modules.learning.application.agent.ports import SessionStoreUnavailable
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_agent_conversation_state import EXPIRED
    from tests.learning.test_companion import USER, error_of, turn_output

    service = _text_service(kind, (turn_output(), turn_output(), turn_output()))
    first = service.start(USER, CompanionEntry.HOME, None, text_only=True)
    conversation = service.load(USER, first.session_ticket).id
    original_commit = service.sessions.commit_turn
    later = []

    def lose_ack_after_a_newer_turn(conversation_id, user_id, previous_token_id, state, *, ttl_seconds):
        if previous_token_id == service.tickets.read(first.session_ticket).token_id and not later:
            assert original_commit(conversation_id, user_id, previous_token_id, state, ttl_seconds=ttl_seconds)
            recovered = service.turn(USER, first.session_ticket, text="I like flying")
            later.append(service.turn(USER, recovered.session_ticket, text="I want to travel"))
            raise SessionStoreUnavailable("fixture lost acknowledgement")
        return original_commit(conversation_id, user_id, previous_token_id, state, ttl_seconds=ttl_seconds)

    monkeypatch.setattr(service.sessions, "commit_turn", lose_ack_after_a_newer_turn)
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="I like flying")) == EXPIRED
    assert later[0].turn == 2
    assert service.load(USER, later[0].session_ticket).turn == 2
    service.finish(USER, later[0].session_ticket)
    assert service.sessions.get(conversation, USER.id) is None


def _text_service(kind, outputs):
    import json
    import time

    from tests.fake_redis import FakeRedis
    from tests.learning.test_agent_conversation_state import with_store

    class ConversationRedis(FakeRedis):
        def eval(self, script, numkeys, key, previous, new, value, ttl):
            assert numkeys == 1
            current = self.get(key)
            if current is None:
                return 0
            token = json.loads(current)["token"]
            if token == new:
                return 1
            if token != previous:
                return 0
            self.set(key, value, ex=ttl)
            return 1

    return with_store(kind, outputs=outputs, fake=ConversationRedis(clock=time.time))

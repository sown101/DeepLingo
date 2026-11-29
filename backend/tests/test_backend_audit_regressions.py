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


def test_question_retry_distinguishes_two_wrong_selections():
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
    for selected in (0, 2):
        changed = RegionQuestionAnswerRequest(id=event_id, selected_option=selected)
        with pytest.raises(PracticeLogError, match="already used") as error:
            service.answer(USER, ITEM, QUESTION.id, changed)
        assert error.value.status_code == 409
    assert [row.detail for row in log.of("region_question")] == [
        {"question_id": str(QUESTION.id), "selected_option": 1},
    ]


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
    import time

    from tests.fake_redis import FakeRedis
    from tests.learning.test_agent_conversation_state import with_store

    return with_store(kind, outputs=outputs, fake=FakeRedis(clock=time.time))



@pytest.mark.parametrize("overflow", [False, True])
def test_full_transcript_readers_enforce_the_same_exact_boundary(overflow):
    from app.modules.content.domain.catalog import MAX_TRANSCRIPT_SEGMENTS
    from app.modules.content.infrastructure.repositories.playback_transcripts import PlaybackTranscriptRepository
    from app.modules.content.infrastructure.repositories.transcript_segments import TranscriptSegmentRepository

    transcript = uuid4()
    count = MAX_TRANSCRIPT_SEGMENTS + overflow
    rows = [{"transcript_id": transcript, "sequence_number": index + 1, "start_ms": index,
             "end_ms": index + 1, "text": "A sentence."} for index in range(count)]
    query = Mock()
    for method in ("schema", "table", "select", "eq", "order"):
        getattr(query, method).return_value = query
    query.range.side_effect = lambda start, end: SimpleNamespace(
        execute=lambda: SimpleNamespace(data=rows[start:end + 1]))
    playback = PlaybackTranscriptRepository(query)
    segments = TranscriptSegmentRepository(query)

    if overflow:
        with pytest.raises(ValueError, match="supported size"):
            playback.list_aggregate(transcript)
        with pytest.raises(ValueError, match="supported size"):
            segments.list_for_transcript(transcript)
    else:
        assert playback.list_aggregate(transcript)[-1]["sequence_number"] == count
        assert segments.list_for_transcript(transcript)[-1].sequence_number == count


@pytest.mark.parametrize("old_setting", ["AI_ACTIVITY_GENERATION_MODEL", "AI_SEMANTIC_ASSESSMENT_MODEL"])
def test_removed_model_settings_do_not_override_explicit_release_model(old_setting):
    from app.platform.config import Settings
    from tests.platform.test_provider_environment_policy import PRODUCTION_PROVIDER

    config = Settings(_env_file=None, ENVIRONMENT="production", **PRODUCTION_PROVIDER, **{old_setting: ""})
    assert config.AI_MODEL_NAME == PRODUCTION_PROVIDER["AI_MODEL_NAME"]
    assert old_setting not in Settings.model_fields



def test_agent_region_uses_workspace_duration_limit_and_reads_neighbors_only():
    from app.modules.learning.application.agent.regions import VideoRegions
    from tests.learning.test_companion_region import ITEM_ID, OWNER, _adapter

    adapter, rows = _adapter(count=1300, region=(1250, 1251))
    adapter.videos.get_by_id.return_value.title = None
    video_regions = VideoRegions(library=adapter.library, videos=adapter.videos, transcripts=adapter.transcripts,
                                 segments=adapter.segments)
    track = rows[1249].transcript_id
    region_id = f"{rows[1249].id}_{rows[1250].id}"
    context = adapter.for_learner(OWNER, ITEM_ID)
    assert [line.text for line in context.lines] == ["Line 1250", "Line 1251"]
    adapter.segments.in_sequence_range.assert_called_once_with(track, 1249, 1252)
    adapter.segments.list_for_transcript.assert_not_called()
    assert video_regions.check(OWNER, ITEM_ID, region_id) is not None

    rows[1250].end_ms += 300_000
    assert adapter.for_learner(OWNER, ITEM_ID) is None
    assert video_regions.check(OWNER, ITEM_ID, region_id) is None
    adapter.segments.in_sequence_range.assert_called_once()



def test_review_requires_the_issued_revision_but_not_for_a_notebook_rating():
    from app.modules.practice.application.review import ReviewService
    from tests.practice.test_review import ZH

    env = make_review([EN, ZH])
    store = Mock(wraps=env.store)
    service = ReviewService(store=store, cards=env.service.cards, adapter=FSRSAdapter(),
                            revision_secret="synthetic-secret")
    unversioned = answer(EN, "choice")
    with pytest.raises(PracticeError, match="exercise changed"):
        service.answer(unversioned)
    store.submit_answer.assert_not_called()
    shown = service.due(USER, "en", mode="choice")["cards"][0]
    result = service.answer(replace(unversioned, revision=shown["revision"]))
    assert result["concept_id"] == EN.concept_id

    store.answer_context.reset_mock()
    service.rate_memory(USER, ZH.concept_id, "not_yet", "notebook-rating")
    store.answer_context.assert_called_once_with(USER, ZH.concept_id, None)


def test_review_pronunciation_requires_the_version_only_inside_a_pass():
    from app.modules.practice.application.review import ReviewService

    env = make_review([EN])
    service = ReviewService(store=env.store, cards=env.service.cards, adapter=FSRSAdapter(),
                            revision_secret="synthetic-secret")
    request = replace(answer(EN), exercise_type="pronunciation", answer={}, pass_id="pass")
    with pytest.raises(PracticeError, match="exercise changed"):
        service.pronunciation_card(request)
    assert service.pronunciation_card(replace(request, pass_id=None)).text == EN.text
    shown = service.due(USER, "en", mode="pronunciation")["cards"][0]
    assert service.pronunciation_card(replace(request, revision=shown["revision"])).text == EN.text



def test_review_retries_use_the_stored_result_after_the_card_changes():
    from app.modules.practice.application.review import ReviewService

    env = make_review([EN])
    persisted = {}
    store = Mock(wraps=env.store)

    def submit(user_id, concept_id, transition, log):
        result = env.store.submit_answer(user_id, concept_id, transition, log)
        detail = env.log.of(log["kind"])[-1].detail
        persisted[(user_id, log["client_event_id"])] = {
            "outcome": log["outcome"], "detail": detail, "review_receipt": log["receipt"],
        }
        return result

    store.submit_answer.side_effect = submit
    cards = Mock(wraps=env.service.cards)
    service = ReviewService(store=store, cards=cards, adapter=FSRSAdapter(),
                            revision_secret="fixture-secret",
                            read_receipt=lambda user, event_id: persisted.get((user, event_id)))
    revision = service.due(USER, "en", mode="choice")["cards"][0]["revision"]
    request = replace(answer(EN, "choice"), revision=revision)
    original = service.answer(request)

    cards.cards.reset_mock()
    cards.cards.side_effect = AssertionError("Retry must use the receipt before loading current card data")
    assert service.answer(request) == {**original, "duplicate": True}
    with pytest.raises(PracticeError) as error:
        service.answer(replace(request, answer={"option": "Someone else's answer"}))
    assert error.value.code == "review_event_conflict"
    cards.cards.assert_not_called()
    store.submit_answer.assert_called_once()



def test_candidate_resolution_passes_the_loaded_source_to_extraction():
    from app.modules.content.application.candidate_extraction import V3CandidateExtractionService
    from app.modules.content.application.knowledge_resolution import V3CandidateResolutionService
    from app.modules.content.domain.extraction import CandidateExtractionResult

    segment = SimpleNamespace(id=uuid4(), transcript_id=uuid4())
    segments = Mock()
    segments.get_by_id.return_value = segment
    transcripts = Mock()
    transcripts.get_by_id.return_value = SimpleNamespace(language_code="zh")
    extractor, resolver = Mock(), Mock()
    extractor.extract_segment.return_value = CandidateExtractionResult(source_segment_id=segment.id)
    resolver.resolve_candidates.return_value = SimpleNamespace(errors=[], metadata={})
    extracting = V3CandidateExtractionService(segments=segments, transcripts=transcripts, extraction=extractor)
    resolution = V3CandidateResolutionService(segments=segments, transcripts=transcripts,
                                               extraction=extracting, resolution=resolver)

    resolution.extract_and_resolve_by_segment_id(segment.id, previous_context="Earlier.", next_context="Later.")

    segments.get_by_id.assert_called_once_with(segment.id)
    transcripts.get_by_id.assert_called_once_with(segment.transcript_id)
    extractor.extract_segment.assert_called_once_with(segment=segment, source_language="zh",
                                                      previous_context="Earlier.", next_context="Later.")



def test_export_wiring_reads_one_snapshot_and_keeps_the_document_shape(monkeypatch):
    from app.bootstrap.wiring import learner
    from app.modules.learner.application.data_export import EXPORT_FORMAT

    user = uuid4()
    tables = dict.fromkeys(
        """profiles user_language_preferences saved_concepts target_events learner_video_words word_groups
        word_group_items word_group_import_rows learner_agent_consent learner_personalization_signals
        learner_pronunciation_scores learner_speech_transcripts learner_videos videos learner_video_workspaces
        learner_concept_images review_states review_events review_history_archive learner_activity_log
        learner_study_requests companion_plans companion_proposals speaking_sessions learner_agent_memory
        learner_grammar_progress concepts""".split(), [])
    tables["profiles"] = [{"id": str(user), "display_name": "Fixture", "timezone": "UTC", "created_at": "2026-11-24"}]
    client = Mock()
    client.schema.return_value.rpc.return_value.execute.return_value = SimpleNamespace(data=tables)
    monkeypatch.setattr(learner, "service_client", lambda: client)

    export = learner.get_learner_data_export_service().export(user)
    assert export["format"] == EXPORT_FORMAT and export["user_id"] == str(user)
    assert export["learner"]["profile"] == {"display_name": "Fixture", "timezone": "UTC", "created_at": "2026-11-24"}
    assert export["review"]["review_states"] == [] and export["library"] == []
    client.schema.assert_called_once_with("v3")
    client.schema.return_value.rpc.assert_called_once_with("read_learner_export_snapshot", {"p_user_id": str(user)})
    client.schema.return_value.table.assert_not_called()



def test_competing_default_image_request_does_not_search_again():
    from tests.learner.test_notebook_tools import FakeImages, reference

    learner, other, concept_id = uuid4(), uuid4(), uuid4()
    concept = SimpleNamespace(id=concept_id, language_code="en", canonical_text="harbour")
    images, search, leases = FakeImages([]), Mock(), Mock()
    leases.claim.side_effect = ["owner", None]
    service, _ = reference(concept=concept, images=images, search=search)
    service.image_leases = leases
    photo = {"image_url": "https://fixture.invalid/default"}

    def lookup(*args, **kwargs):
        assert service.images_for(other, [concept_id]) == []
        return photo

    search.search.side_effect = lookup
    leases.store_claimed.side_effect = lambda concept, user, token, row: row
    views = service.images_for(learner, [concept_id])
    assert views[0].image_url == photo["image_url"]
    search.search.assert_called_once()
    leases.release.assert_called_once_with(concept_id, None, "owner")



def test_word_lookup_scopes_prepared_occurrences_to_the_current_caption_and_word():
    from tests.content.test_word_concepts import GIVE_UP, GAVE, GIVE, VIDEO, save, words

    service, segment, _ = words("I never gave up.", GIVE_UP, GAVE, GIVE)
    service.lookup_occurrences = Mock(return_value=[])
    service.learning_objects.list_for_video = Mock(side_effect=AssertionError("must not read every occurrence"))
    concept = save(service, segment, 8, 15)
    assert concept.canonical_text == GIVE_UP.headword
    service.lookup_occurrences.assert_called_once_with(VIDEO, segment.transcript_id, "en", "give up")
    service.learning_objects.list_for_video.assert_not_called()



def test_one_preparation_reuses_the_same_immutable_neighbor_read():
    from app.modules.content.infrastructure.repositories.transcript_segments import TranscriptSegmentRepository
    from app.platform.persistence import request_read_cache

    query = Mock()
    for method in ("schema", "table", "select", "eq", "limit"):
        getattr(query, method).return_value = query
    transcript = uuid4()
    query.execute.return_value = SimpleNamespace(data=[{
        "transcript_id": transcript, "sequence_number": 4, "text": "The neighboring line.",
        "start_ms": 1000, "end_ms": 2000,
    }])
    segments = TranscriptSegmentRepository(query)
    with request_read_cache():
        first = segments.get_neighbor(transcript_id=transcript, sequence_number=5, offset=-1)
        second = segments.get_neighbor(transcript_id=transcript, sequence_number=5, offset=-1)
    assert first == second
    query.execute.assert_called_once()


def test_the_sync_text_channel_does_not_join_a_timed_out_tool_thread():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from app.modules.learning.application.agent.text import _run

    started, release = Event(), Event()

    def wait_until_released():
        started.set()
        release.wait()

    async def wait_for_tool():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.to_thread(wait_until_released), timeout=0.05)

    with ThreadPoolExecutor(max_workers=1) as caller:
        result = caller.submit(_run, wait_for_tool())
        try:
            assert started.wait(2)
            assert result.result(timeout=1) is None
        finally:
            release.set()



def test_lexical_repository_hides_a_snapshot_from_an_old_dictionary_revision():
    from app.modules.content.infrastructure.repositories.lexical_profiles import LexicalProfileRepository

    transcript = uuid4()
    profile = {"transcript_id": str(transcript), "language_code": "en", "profile_version": 1,
               "token_count": 1, "proper_noun_count": 0, "speech_ms": 1000,
               "dictionary_revision": "prior", "current_dictionary_revision": "updated"}
    client = Mock()
    response = SimpleNamespace(data=[{"profile": profile, "lexemes": []}])
    client.schema.return_value.rpc.return_value.execute.return_value = response
    store = LexicalProfileRepository(client)
    assert store.snapshots([transcript]) == {}
    profile["dictionary_revision"] = "updated"
    assert store.snapshots([transcript])[transcript].profile.dictionary_revision == "updated"



def test_gemini_transcription_cancels_http_at_the_shared_deadline():
    from app.modules.content.application.ports import ContentProviderFailure
    from tests.content.test_gemini_transcription import transcriber

    calls = []
    cancelled = []

    async def hanging_transport(request):
        calls.append(len(calls))
        try:
            await asyncio.Future()
        finally:
            cancelled.append(True)

    adapter = transcriber(hanging_transport, clip_seconds=60, max_parallel=1, deadline_seconds=0.25)
    with pytest.raises(ContentProviderFailure) as error:
        adapter.transcribe("fixture", 120)

    assert error.value.code == "transient_timeout"
    assert calls == [0] and cancelled == [True]


def test_companion_resolves_meanings_only_for_words_matching_a_saved_variant():
    from tests.learning.test_companion import OWNER
    from tests.learning.test_l2_speaking import FIRST, SECOND, catalog

    reader = catalog(statuses=("active", "suspended"))
    unused_entry, used_entry = uuid4(), uuid4()
    first, second = reader.concepts.list_by_ids.return_value
    first.metadata = {"dictionary_entry_id": str(unused_entry), "dictionary_sense_id": "first"}
    second.metadata = {"dictionary_entry_id": str(used_entry), "dictionary_sense_id": "second"}
    reader.occurrences.sentences_for.return_value = {
        SECOND: SimpleNamespace(target_form="travelling", meaning="đi lại"),
    }

    spoken, = reader.saved_items(
        OWNER, language_code="en", support_language_code="vi",
        utterances=["The airports are busy.", "I like travelling."],
    )

    assert spoken.concept_id == str(SECOND)
    assert spoken.forms == ("travel", "travelling")
    assert spoken.meaning == "đi lại"
    reader.meanings.for_senses.assert_called_once_with([(used_entry, "second")], support_language_code="vi")

    reader.meanings.for_senses.reset_mock()
    written, = reader.saved_items(
        OWNER, language_code="en", support_language_code="vi", utterances=["airport"], with_meanings=False,
    )
    assert written.concept_id == str(FIRST)
    assert written.meaning is None
    reader.meanings.for_senses.assert_not_called()


def test_live_does_not_forward_audio_when_consent_was_revoked_before_the_turn():
    from app.modules.learning.application.agent.voice import VoiceSession
    from tests.learning.test_realtime_companion import FRAME, FakeChannel, FakeConnection, service

    async def scenario():
        relay = service()
        relay.consent = SimpleNamespace(has_consent=lambda _user: False)
        connection = FakeConnection()
        channel = FakeChannel([("bytes", FRAME), ("closed", None)])
        session = VoiceSession(user=SimpleNamespace(id=uuid4()), prepared=None, mode="topic", score_speech=True)

        await relay._from_learner(channel, connection, session)

        assert connection.sent == []
        assert session.audio_in_s == 0
        assert not session.consented and not session.score_speech
        assert session.end_reason == "consent_revoked"

    asyncio.run(scenario())


def test_content_worker_reuses_dictionary_concept_only_when_one_sense_matches():
    from app.modules.content.domain.extraction import CandidateType
    from tests.content.test_knowledge_resolution import make_candidate, make_segment, make_service, resolve_one
    from tests.content.test_word_concepts import words
    from tests.content.test_word_lookup import entry

    word = entry("bank", {"sense_id": "enwikt:bank1", "text": "A financial institution."},
                 {"sense_id": "enwikt:bank2", "text": "Land along a river."})
    service, dictionary, _, _, _ = make_service()
    dictionary.rows[("en", "bank", "")] = word
    lookup, _, store = words("A bank.", word)
    service.concept_resolver.concepts = store
    selected = lookup.from_dictionary(language_code="en", entry_id=word.id, sense_id=word.definitions[0]["sense_id"])
    candidate = make_candidate(surface_form="bank", normalized_form="bank", sense_gloss="A financial institution.",
                               candidate_type=CandidateType.WORD)
    segment = make_segment(text="This is a bank.")

    resolved, = resolve_one(service, candidate, segment=segment).resolved
    assert resolved.concept.id == selected.id
    assert resolved.status["concept"] == "reused"

    definitions = [*word.definitions, {**word.definitions[0], "sense_id": "enwikt:bank3", "pos": "verb"}]
    dictionary.rows[("en", "bank", "")] = word.model_copy(update={"definitions": definitions})
    ambiguous, = resolve_one(service, candidate, segment=segment).resolved
    assert ambiguous.concept.id != selected.id
    assert "dictionary_sense_id" not in ambiguous.concept.metadata
    other_segment = segment.model_copy(update={"id": uuid4()})
    other_candidate = candidate.model_copy(update={"source_segment_id": other_segment.id})
    other, = resolve_one(service, other_candidate, segment=other_segment).resolved
    assert other.concept.id != ambiguous.concept.id


def test_persisted_revocation_stops_live_without_waiting_for_its_next_database_poll():
    from app.modules.learner.application.agent_signals import AgentSignalsService
    from app.modules.learning.application.agent.voice import VoiceSession
    from tests.learning.test_realtime_companion import service

    async def scenario():
        async_started = asyncio.Event()
        revoked = asyncio.Event()
        state = SimpleNamespace(voice_consent=True, decided_at=datetime.now(UTC))

        def persist(_user_id, granted):
            state.voice_consent = granted

        def notify(_user_id):
            assert not state.voice_consent
            revoked.set()

        async def wait_for_revocation(_user_id):
            async_started.set()
            await revoked.wait()

        signals = AgentSignalsService(consents=SimpleNamespace(set=persist, get=lambda _: state),
                                      signals=None, notify_revoked=notify)
        relay = service()
        relay.consent = signals
        relay.wait_for_revocation = wait_for_revocation
        session = VoiceSession(user=SimpleNamespace(id=uuid4()), prepared=None, mode="topic", score_speech=True)
        watcher = asyncio.create_task(relay._watch_consent(session))
        try:
            await asyncio.wait_for(async_started.wait(), timeout=1)
            assert signals.set_consent(session.user.id, granted=False).status == "revoked"
            await asyncio.wait_for(watcher, timeout=1)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)

        assert not session.consented and not session.score_speech
        assert session.end_reason == "consent_revoked"

    asyncio.run(scenario())


def test_transient_question_provider_failure_defers_to_a_question_only_retry():
    from app.modules.content.application.region_questions import RegionQuestionGenerationService
    from app.platform.llm.port import LLMProviderError
    from tests.content.test_region_questions import SENTENCES

    provider = Mock()
    provider.generate.side_effect = LLMProviderError("fixture rate limit", http_status=429)
    writer, defer = Mock(), Mock()
    generator = RegionQuestionGenerationService(provider=provider, writer=writer, defer=defer)

    assert generator.generate(sentences=SENTENCES, source_language="en", support_language="vi") == "failed"
    provider.generate.assert_called_once()
    defer.assert_called_once_with()
    writer.write.assert_not_called()


def test_companion_rechecks_shortlisted_forms_before_loading_meanings():
    from tests.learning.test_companion import OWNER
    from tests.learning.test_l2_speaking import FIRST, SECOND, catalog

    reader = catalog()
    reader.matching_forms = Mock(return_value=[
        {"concept_id": SECOND, "canonical_text": "travel", "variants": ["travelling"]},
        {"concept_id": FIRST, "canonical_text": "airport", "variants": []},
    ])
    reader.targets.list_for_user.side_effect = AssertionError("full saved word records must not be loaded")
    reader.concepts.list_by_ids.side_effect = (
        lambda ids: [row for row in reader.concepts.list_by_ids.return_value if row.id in ids]
    )
    reader.occurrences.sentences_for.return_value = {
        SECOND: SimpleNamespace(target_form="travelled", meaning="đi lại"),
    }

    assert reader.saved_items(
        OWNER, language_code="en", support_language_code="vi", utterances=["I am travelling."],
    ) == []
    reader.matching_forms.assert_called_once_with(OWNER, "en")
    reader.concepts.list_by_ids.assert_called_once_with([SECOND])
    reader.meanings.for_senses.assert_not_called()


def test_failed_text_reply_without_external_writes_keeps_the_original_ticket(monkeypatch):
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_companion import ITEM_ID, USER, turn_output

    service = _text_service("memory", (turn_output(), turn_output(), turn_output()))
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)
    with monkeypatch.context() as patch:
        patch.setattr(service, "_respond", Mock(side_effect=ValueError("fixture invalid response")))
        with pytest.raises(ValueError, match="fixture invalid response"):
            service.turn(USER, first.session_ticket, text="I like travelling.")

    assert service.load(USER, first.session_ticket).turn == 0
    assert service.turn(USER, first.session_ticket, text="I like travelling.").turn == 1


def test_companion_keeps_progress_after_model_fails_following_an_external_write(monkeypatch):
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_agent_conversation_state import EXPIRED
    from tests.learning.test_companion import ITEM_ID, USER, error_of, turn_output

    service = _text_service("memory", (turn_output(),))
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)

    def unsafe_retry(session, **kwargs):
        session.turn_write_started = True
        session.turn_action_events.append({"type": "study_request", "kind": "grammar_redo",
                                           "item": "en.use-example", "title": "Fixture"})
        raise RuntimeError("fixture provider failure after a database action")

    model_turn = Mock(side_effect=unsafe_retry)
    monkeypatch.setattr(service, "_model_turn", model_turn)
    view = service.turn(USER, first.session_ticket, text="Add a task today.")
    assert view.turn == 1 and view.session_ticket != first.session_ticket
    assert view.study_request.item == "en.use-example"
    assert service.turn(USER, first.session_ticket, text="Add a task today.") == view
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="Remove a task today.")) == EXPIRED
    model_turn.assert_called_once()


def test_plan_wording_is_coalesced_and_changes_language_without_resetting_the_plan():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    from app.modules.learning.domain.study_plan import PlanItemStatus
    from tests.learning.test_study_plan import TODAY, USER, make_service

    entered, resume = Event(), Event()
    lock = Lock()
    claimed, cache = set(), {}

    def claim(*key):
        with lock:
            if key in claimed:
                return None
            claimed.add(key)
            return "lease"

    def store(user, plan, support, token, intro, reasons):
        assert token == "lease"
        cache[user, plan, support] = (intro, reasons)

    def generate(prompt, response_model, **kwargs):
        text = "请选择今天的学习任务。" if "Chinese with correct spelling" in prompt else "Mời bạn chọn việc hôm nay."
        entered.set()
        assert resume.wait(3)
        return response_model(intro=text, reasons=[{"index": index, "reason": text} for index in range(3)])

    model = Mock()
    model.generate_structured.side_effect = generate
    service = make_service(model=model)
    service.wording_cache = SimpleNamespace(get=lambda *key: cache.get(key), claim=claim, store=store)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.today, USER, TODAY)
        try:
            assert entered.wait(3)
            concurrent = service.today(USER, TODAY)
        finally:
            resume.set()
        vietnamese = first.result(timeout=3)
    assert vietnamese.plan_id == concurrent.plan_id
    assert vietnamese.intro == "Mời bạn chọn việc hôm nay."
    model.generate_structured.assert_called_once()

    item_id = vietnamese.items[0].id
    service.decide(USER, item_id, PlanItemStatus.ACCEPTED)
    service.preferences.get_profile_for_user.return_value.support_language_code = "zh"
    chinese = service.today(USER, TODAY)
    assert chinese.intro == "请选择今天的学习任务。"
    assert chinese.plan_id == vietnamese.plan_id
    assert chinese.items[0].id == item_id and chinese.items[0].status is PlanItemStatus.ACCEPTED
    assert service.today(USER, TODAY) == chinese
    assert model.generate_structured.call_count == 2


@pytest.mark.parametrize("checked_index, expected_status", [(None, "none"), (1, "none"), (0, "ready")])
def test_region_question_requires_the_cited_quote_to_support_the_answer(checked_index, expected_status):
    import json

    from app.modules.content.application.region_questions import RegionQuestionGenerationService
    from app.modules.content.domain.region_questions import LLMRegionQuestionChecks
    from tests.content.test_region_questions import SENTENCES, proposed, question_set

    writer, provider = Mock(), Mock()
    provider.generate.return_value = question_set(proposed(correct_index=0))

    def check(prompt):
        question, = json.loads(prompt.split("\n", 1)[1])
        assert set(question) == {"question_index", "question", "options", "quote"}
        return LLMRegionQuestionChecks(answers=[{"question_index": 0, "answer_index": checked_index}])

    generator = RegionQuestionGenerationService(provider=provider, writer=writer, check_answers=check)
    assert generator.generate(sentences=SENTENCES, source_language="en", support_language="vi") == expected_status
    assert writer.write.call_args.kwargs["status"] == expected_status
    assert bool(writer.write.call_args.kwargs["questions"]) == (expected_status == "ready")


def test_a_transient_region_answer_check_error_uses_the_existing_retry():
    from app.modules.content.application.region_questions import RegionQuestionGenerationService
    from app.platform.llm.port import LLMProviderError
    from tests.content.test_region_questions import SENTENCES, proposed, question_set

    writer, provider, defer = Mock(), Mock(), Mock()
    provider.generate.return_value = question_set(proposed())
    check = Mock(side_effect=LLMProviderError("fixture outage", http_status=503))
    generator = RegionQuestionGenerationService(
        provider=provider, writer=writer, check_answers=check, defer=defer,
    )
    assert generator.generate(sentences=SENTENCES, source_language="en", support_language="vi") == "failed"
    defer.assert_called_once_with()
    writer.write.assert_not_called()


def test_library_only_advertises_practice_ready_for_the_learners_support_language():
    from tests.content.test_library import USER_A, USER_B, make_service, user

    service, videos, library, transcripts, _ = make_service()
    video = videos.create("audit000023")
    videos.by_id[video.id] = video.model_copy(update={
        "processing_status": "transcript_ready", "learning_status": "ready",
        "learning_prepared_language_code": "vi", "learning_object_count": 18,
    })
    transcripts.ready_video_ids.add(video.id)
    first_item = library.upsert_for_user(user_id=USER_A, video_id=video.id)
    second_item = library.upsert_for_user(user_id=USER_B, video_id=video.id)
    profiles = {
        USER_A: SimpleNamespace(language_code="ja", support_language_code="vi"),
        USER_B: SimpleNamespace(language_code="ja", support_language_code="en"),
    }
    service.preferences = SimpleNamespace(list_for_user=lambda owner: [profiles[owner]],
                                          get_by_language_for_user=lambda *, user_id, language_code: profiles[user_id])

    ready, = service.list_videos(user(USER_A))
    limited, = service.list_videos(user(USER_B))
    assert ready.library_item_id == first_item.id and ready.learning_status == "ready"
    assert ready.learning_object_count == 18
    assert limited.library_item_id == second_item.id and limited.processing_status == "ready"
    assert limited.learning_status == "not_started" and limited.learning_object_count == 0
    detail = service.get_video(user(USER_B), second_item.id)
    assert detail.transcript_available and detail.learning_status == "not_started"


def test_agent_keeps_the_same_action_receipt_identity_within_one_learner_turn():
    from app.modules.learning.application.agent.tools import _operation_id

    session = SimpleNamespace(id=uuid4(), token_id="first-ticket")
    first = _operation_id(session, "plan_edit", "remove", "my_words")
    assert _operation_id(session, "plan_edit", "remove", "my_words") == first
    assert _operation_id(session, "plan_edit", "add", "my_words") != first
    session.token_id = "next-ticket"
    assert _operation_id(session, "plan_edit", "remove", "my_words") != first


def test_plan_editor_recovers_a_committed_receipt_after_losing_the_write_response(monkeypatch):
    from tests.learning.test_study_plan import TODAY, USER, make_service

    service = make_service()
    plan = service.today(USER, TODAY)
    item = plan.items[0]
    edit_id = uuid4()
    service.read_edit_receipt = Mock(side_effect=[None, (item.id, edit_id)])
    edit_before = Mock(side_effect=ConnectionError("fixture lost write response"))
    monkeypatch.setattr(service, "edit_before", edit_before)

    result = service.edit_with_receipt(
        USER, TODAY, change="remove", kind=item.kind.value, library_item_id=None,
        deadline=datetime.now(UTC), operation_id=uuid4(),
    )
    assert result.item_id == item.id and result.edit_id == edit_id and result.change == "removed"
    edit_before.assert_called_once()
    assert service.read_edit_receipt.call_args_list[0] == service.read_edit_receipt.call_args_list[1]


def test_live_streams_immediately_then_interrupts_and_requests_a_valid_replacement():
    from tests.learning.test_realtime_companion import (
        AudioOut, FakeChannel, FakeVoice, TranscriptPiece, TurnComplete, auth, service, start,
    )

    async def scenario():
        voice = FakeVoice()
        relay = service(voice=voice)
        channel = FakeChannel([auth(), start()])
        task = asyncio.create_task(relay.run(channel))

        async def until(predicate):
            async with asyncio.timeout(2):
                while not predicate():
                    await asyncio.sleep(0.01)

        try:
            await until(lambda: "ready" in channel.types())
            await voice.connection.events_queue.put(AudioOut(pcm=b"\x00\x00", sample_rate=24000))
            await until(lambda: bool(channel.audio))
            assert "interrupted" not in channel.types()
            await voice.connection.events_queue.put(TranscriptPiece("companion", "你今天想做什么？"))
            await voice.connection.events_queue.put(TurnComplete())
            await until(lambda: bool(voice.connection.texts))
            assert any(event == {"type": "interrupted", "reason": "language_policy"} for event in channel.json)
            assert "Say it again" in voice.connection.texts[-1]
            await voice.connection.events_queue.put(TranscriptPiece("companion", "What would you like to do?"))
            await voice.connection.events_queue.put(TurnComplete())
            await until(lambda: channel.types().count("turn_complete") == 2)
            await channel.inbound.put(("text", '{"type":"end"}'))
            await asyncio.wait_for(task, 2)
            assert channel.types().count("interrupted") == 1
            assert channel.json[-1]["reason"] == "learner_ended"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_audio_turn_replays_after_losing_commit_ack_without_audio_in_the_receipt(monkeypatch):
    from app.modules.learning.application.agent.ports import SessionStoreUnavailable
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_agent_conversation_state import UNAVAILABLE
    from tests.learning.test_companion import ITEM_ID, USER, error_of, speech, turn_output

    service = _text_service("redis", (turn_output(), turn_output()))
    service.transcriber.transcribe = Mock(wraps=service.transcriber.transcribe)
    service.transcriber.texts = ["I like flying."]
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    original = service.sessions.commit_turn
    receipts = []

    def lose_ack(conversation_id, user_id, previous_token_id, state, *, ttl_seconds):
        assert original(conversation_id, user_id, previous_token_id, state, ttl_seconds=ttl_seconds)
        receipts.append(state["voice_turn_receipt"])
        raise SessionStoreUnavailable("fixture lost acknowledgement")

    with monkeypatch.context() as fixture:
        fixture.setattr(service.sessions, "commit_turn", lose_ack)
        assert error_of(lambda: service.turn(USER, first.session_ticket, speech(), speak=False)) == UNAVAILABLE

    replay = service.turn(USER, first.session_ticket, speech(), speak=False)
    assert replay.learner_transcript == "I like flying."
    assert len(receipts) == 2 and receipts[0] == receipts[1]
    assert receipts[0]["view"]["audio"] is None
    service.transcriber.transcribe.assert_called_once()
    assert len(service.model.calls) == 2

    service.consent = SimpleNamespace(has_consent=lambda _: False)
    assert error_of(lambda: service.turn(USER, first.session_ticket, speech(), speak=False))[1] == "voice_consent_required"


def test_final_turn_lost_ack_replays_only_a_content_free_closure(monkeypatch):
    from app.modules.learning.application.agent.ports import SessionStoreUnavailable
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_agent_conversation_state import EXPIRED, UNAVAILABLE
    from tests.learning.test_companion import ITEM_ID, USER, Turn, error_of, turn_output

    service = _text_service("redis", (turn_output(), Turn("See you next time.", end=True)))
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)
    session = service.load(USER, first.session_ticket)
    original = service.sessions.commit_turn

    def lose_ack(conversation_id, user_id, previous_token_id, state, *, ttl_seconds):
        assert set(state) == {"token", "closure"}
        assert 0 < ttl_seconds <= 120
        assert original(conversation_id, user_id, previous_token_id, state, ttl_seconds=ttl_seconds)
        raise SessionStoreUnavailable("fixture lost closure acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(service.sessions, "commit_turn", lose_ack)
        assert error_of(lambda: service.turn(USER, first.session_ticket, text="I enjoyed our chat.")) == UNAVAILABLE

    assert service.sessions.get(session.id, USER.id) is None
    replay = service.turn(USER, first.session_ticket, text="I enjoyed our chat.")
    assert replay.finished and replay.session_ticket is None
    assert replay.reply == "" and replay.learner_transcript is None and replay.audio is None
    assert len(service.model.calls) == 2
    assert error_of(lambda: service.turn(USER, first.session_ticket, text="Something else.")) == EXPIRED

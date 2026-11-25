import asyncio
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest


@pytest.mark.parametrize("active", [False, True])
def test_saved_id_queries_are_scoped_and_use_groups_of_at_most_100(active):
    from app.modules.learner.infrastructure.saved_concepts import SavedConceptRepository

    ids = [uuid4() for _ in range(207)]
    user = uuid4()
    client, query = Mock(), Mock()
    client.schema.return_value.table.return_value = query
    query.select.return_value = query.eq.return_value = query
    query.in_.return_value = query
    query.execute.side_effect = lambda: SimpleNamespace(
        data=[{"concept_id": concept} for concept in query.in_.call_args.args[1]])
    store = SavedConceptRepository(client)
    found = store.active_ids(user, ids, "en") if active else store.concept_ids_for(user, ids)
    assert found == set(ids)
    assert [len(call.args[1]) for call in query.in_.call_args_list] == [100, 100, 7]
    assert query.eq.call_args_list.count((("user_id", str(user)), {})) == 3


def test_exact_saved_word_count_does_not_load_notebook_or_concepts():
    from tests.learner.test_my_words import me, service

    words, _ = service()
    words.saved = Mock()
    words.saved.list_for_user.return_value = []
    words.saved.count_for_language.return_value = 2012
    words.concepts = Mock()
    assert words.saved_to_practise(me(), language_code=" EN ") == 2012
    words.saved.count_for_language.assert_called_once_with(me().id, "en")
    words.saved.list_for_user.assert_not_called()
    words.concepts.list_by_ids.assert_not_called()


def test_video_link_failure_preserves_the_saved_word_and_validates_region_source():
    from app.modules.learner.application.my_words import SaveFromLookup
    from tests.learner.test_my_words import ITEM, me, service

    words, concept = service()
    words.video_words = Mock()
    words.video_words.add.side_effect = ConnectionError("fixture video link unavailable")
    words.is_region_source = Mock(return_value=False)
    words.learning_log = Mock()
    region = f"{uuid4()}_{uuid4()}"
    selected = SaveFromLookup(source="lookup", library_item_id=ITEM, segment_id=uuid4(),
                              start_codepoint=0, end_codepoint=7, region_id=region)

    assert words.save(me(), selected).concept_id == concept.id
    words.is_region_source.assert_called_once_with(me(), ITEM, region, segment_id=selected.segment_id,
                                                  learning_object_id=None)
    assert concept.id in words.saved.rows


def test_region_worker_uses_bounded_segment_and_occurrence_reads():
    from tests.content.test_region_preparation import SEGMENTS, TRANSCRIPT_ID, VIDEO_ID, claim_for, occurrence, region, service

    target = region(5, 7)
    item = occurrence(6)
    worker, _, enrichment = service(target)
    worker.read_segment_range = Mock(return_value=SEGMENTS[3:8])
    worker.read_region_objects = Mock(return_value=[item, occurrence(4)])
    assert worker.prepare_claimed(claim_for(target)).usable_count == 1
    worker.read_segment_range.assert_called_once_with(TRANSCRIPT_ID, 4, 8)
    worker.read_region_objects.assert_called_once_with(VIDEO_ID, {row.id for row in SEGMENTS[4:7]})
    worker.segments.list_for_transcript.assert_not_called()
    worker.learning_objects.list_for_video.assert_not_called()
    assert enrichment.calls == [(item.id, "vi")]


def test_enrichment_from_before_context_hash_is_reused_and_updated_without_model():
    from tests.content.test_learning_object_enrichment import LO_ID, make_service

    service, objects, provider = make_service()
    first = service.enrich(LO_ID, target_language_code="vi")
    old = objects.row.raw_ai_diagnostics
    old["enrichment"].pop("source_context_hash", None)
    old["enrichments"]["vi"].pop("source_context_hash", None)

    second = service.enrich(LO_ID, target_language_code="vi")
    assert second.status == "reused" and first.contextual_meaning == second.contextual_meaning
    assert provider.calls == 1
    assert objects.row.raw_ai_diagnostics["enrichments"]["vi"]["source_context_hash"]


@pytest.mark.parametrize("dictionary_band", ["HSK7", "HSK8-9"])
def test_curated_hsk_dictionary_band_overrides_ai(dictionary_band):
    from app.modules.content.application.enrichment import _difficulty_with_word_list_level
    from app.modules.content.domain.knowledge import EnrichmentDifficulty

    current = EnrichmentDifficulty(framework="HSK", level="HSK2", score=0.35, confidence=0.7, provenance="ai")
    changed = _difficulty_with_word_list_level(current, SimpleNamespace(provider_metadata={"hsk": dictionary_band}))
    assert changed.level == "HSK7" and changed.provenance == "hsk_headword"


def test_live_pronunciation_labels_are_grounded_in_each_learner_turn():
    from app.modules.learning.application.speaking_activity import record_pronunciation
    from tests.learning.test_pronunciation_progress import result

    scores = Mock()
    record_pronunciation(scores, uuid4(), source="conversation", language_code="en",
                         results=[result(80, ["wrong", "Harbour"]), result(70, ["cross-turn"])],
                         reference_texts=["The harbour.", "A different line."])
    assert scores.record.call_args.kwargs["weak_words"] == ["harbour"]


@pytest.mark.parametrize("spent, code", [(1.0, "ai_budget_exhausted"), (float("inf"), "ai_budget_unavailable")])
def test_gemini_budget_refusal_is_local_and_never_reaches_http(monkeypatch, spent, code):
    from app.modules.content.application.ports import ContentProviderFailure
    from app.modules.content.infrastructure import gemini_transcription
    from tests.content.test_gemini_transcription import transcriber

    budget = Mock()
    budget.reserve.return_value, budget.spent.return_value = None, spent
    monkeypatch.setattr(gemini_transcription, "daily_budget", lambda: budget)
    http = Mock(side_effect=AssertionError("provider must not be called"))
    with pytest.raises(ContentProviderFailure) as failed:
        transcriber(http).transcribe("audit000001", 10)
    assert failed.value.code == code and failed.value.transient
    budget.reserve.assert_called_once()
    http.assert_not_called()


def test_agent_loop_cuts_off_an_80ms_tool_at_the_30ms_turn_deadline(monkeypatch):
    from app.modules.learning.application.agent.core import AgentCore
    from app.modules.learning.application.agent.loop import AgentLoop, AgentLoopError
    from app.modules.learning.application.agent.tools import ToolRegistry, ToolSpec
    from app.platform.llm.port import ChatReply, ToolCall
    from tests.learning.test_agent_actions import session_for

    async def scenario():
        reached, completed = [], []

        async def slow_tool(*args):
            reached.append(True)
            await asyncio.sleep(.080)
            completed.append(True)
            return []

        monkeypatch.setattr(AgentCore, "run_calls", slow_tool)
        model = Mock()
        model.generate_with_tools.return_value = ChatReply(text=None, tool_calls=(ToolCall("tool", "fixture", {}),))
        loop = AgentLoop(model, ToolRegistry(), max_seconds=.030)
        with pytest.raises(AgentLoopError) as raised:
            await loop.run(session_for(), "fixture", [], [ToolSpec("fixture", "read", "fixture")])
        assert raised.value.reason == "timeout" and reached and not completed
        model.generate_with_tools.assert_called_once()
        assert 0 < model.generate_with_tools.call_args.kwargs["timeout"] <= .030

    asyncio.run(scenario())


def test_notebook_detail_reads_member_older_than_the_newest_2000():
    from app.modules.content.domain.knowledge import Concept, ConceptType
    from tests.learner.test_word_lists import USER, make, new_list

    ctx = make()
    group = new_list(ctx)
    member = Concept(id=uuid4(), language_code="en", type=ConceptType.VOCABULARY,
                     canonical_text="harbour", normalized_text="harbour", sense_key="port")
    old = ctx.env.targets.save(USER.id, concept_id=member.id, save_source="manual", language_code="en")
    ctx.service.concepts = SimpleNamespace(list_by_ids=lambda ids: [member] if member.id in ids else [])
    saved_id = type(member.id)(old["id"])
    ctx.items.add(group.id, saved_id)
    ctx.env.targets.list_for_user = Mock(return_value=[{"id": str(uuid4())} for _ in range(2000)])
    ctx.env.targets.list_by_saved_ids = Mock(return_value=[old])

    detail = ctx.service.detail(USER, group.id)
    assert detail.word_count == 1 and detail.words[0].text == "harbour"
    ctx.env.targets.list_by_saved_ids.assert_called_once_with(USER.id, [saved_id], language_code="en")
    ctx.env.targets.list_for_user.assert_not_called()


def test_listening_does_not_build_meaning_pool_unless_it_uses_fallback():
    from tests.practice.fakes import USER, make_review, word

    words = [word("harbour", meaning="bến cảng"), word("port", meaning="cảng")]
    service = make_review(words).service
    service.cards.meaning_pool = Mock()
    assert service.due(USER, "en", mode="listening")["cards"][0]["exercise"]["type"] == "listening"
    service.cards.meaning_pool.assert_not_called()


def test_lookup_reuses_cached_translation_without_calling_model():
    from tests.content.test_word_concepts import GIVE, OWNER, words

    service, _, _ = words("I give it back.", GIVE)
    service.lookup.translations = Mock()
    senses = [sense["sense_id"] for sense in GIVE.definitions if sense.get("sense_id")]
    service.lookup.translations.for_senses.return_value = {(GIVE.id, key): {"meaning": "cho"} for key in senses}
    service.lookup.provider = Mock()

    found = service.search(language_code="en", query="give", user=SimpleNamespace(id=OWNER))
    assert found[0].senses and all(sense.meaning == "cho" for sense in found[0].senses)
    service.lookup.translations.for_senses.assert_called_once_with([(GIVE.id, key) for key in senses],
                                                                    support_language_code="vi")
    service.lookup.provider.generate_structured.assert_not_called()


def test_lookup_occurrence_reader_paginates_and_segment_reader_chunks():
    from app.modules.content.infrastructure.repositories.learning_objects import LearningObjectRepository
    from tests.content.test_region_preparation import TRANSCRIPT_ID, VIDEO_ID, occurrence

    client, query = Mock(), Mock()
    client.schema.return_value.table.return_value = query
    query.select.return_value = query.eq.return_value = query.order.return_value = query
    query.in_.return_value = query.range.return_value = query
    row = occurrence(1).model_dump()
    query.execute.side_effect = [SimpleNamespace(data=[row] * 1000), SimpleNamespace(data=[row])]
    repository = LearningObjectRepository(client)

    assert len(repository.for_lookup(VIDEO_ID, TRANSCRIPT_ID, "en", "ended up")) == 1001
    assert [call.args for call in query.range.call_args_list] == [(0, 999), (1000, 1999)]
    query.execute.side_effect = [SimpleNamespace(data=[]), SimpleNamespace(data=[])]
    repository.in_segments(VIDEO_ID, {uuid4() for _ in range(150)})
    assert [len(call.args[1]) for call in query.in_.call_args_list] == [100, 50]


def test_grammar_repository_reads_selected_row_and_bounded_neighbours():
    from app.modules.content.infrastructure.repositories.playback_transcripts import PlaybackTranscriptRepository

    client, query = Mock(), Mock()
    client.schema.return_value.table.return_value = query
    for method in ("select", "eq", "limit", "lt", "gt", "order"):
        getattr(query, method).return_value = query
    ids = [str(uuid4()) for _ in range(3)]
    rows = [{"id": key, "sequence_number": index, "text": "Fixture phrase"} for index, key in enumerate(ids, 1)]
    query.execute.side_effect = [SimpleNamespace(data=[row]) for row in (rows[1], rows[0], rows[2])]

    track = uuid4()
    assert PlaybackTranscriptRepository(client).grammar_window(track, ids[1], 5) == rows
    query.lt.assert_called_once_with("sequence_number", 2)
    query.gt.assert_called_once_with("sequence_number", 2)


def test_export_keeps_the_owners_study_region_with_caption_ids():
    from tests.learner.test_data_export import USER, database, exporter

    db = database()
    track, start, end = map(str, (uuid4(), uuid4(), uuid4()))
    db.tables["learner_video_workspaces"][0].update(
        region_transcript_id=track, region_start_segment_id=start, region_end_segment_id=end)
    assert exporter(db).export(USER)["library"][0]["study_region"] == {
        "transcript_id": track, "start_segment_id": start, "end_segment_id": end,
    }


def test_live_internal_errors_are_distinct_from_provider_disconnects():
    from tests.learning.test_agent_harness import resuming_session
    from app.modules.learning.application.agent.realtime_port import RealtimeUnavailable

    _, internal = resuming_session([ValueError("fixture internal error")])
    _, provider = resuming_session([RealtimeUnavailable("fixture provider closed")])
    assert internal.json[-1]["reason"] == "internal_error"
    assert provider.json[-1]["reason"] == "provider_closed"


def test_speaking_ticket_requires_its_dedicated_key(monkeypatch, caplog):
    from app.bootstrap.wiring import speaking

    monkeypatch.setattr(speaking.settings, "SPEAKING_TICKET_SECRET", "")
    monkeypatch.setattr(speaking.settings, "SUPABASE_SERVICE_ROLE_KEY", "fixture-service-key")
    warning = getattr(speaking, "_warn_missing_speaking_ticket_secret", None)
    if warning is not None:
        warning.cache_clear()
    try:
        assert speaking.speaking_ticket_secret() is None
        assert "SPEAKING_TICKET_SECRET is missing" in caplog.text and "fixture-service-key" not in caplog.text
    finally:
        if warning is not None:
            warning.cache_clear()


def test_export_retains_quotes_already_stored_in_owned_usage_evidence():
    from tests.learner.test_data_export import CONCEPT, OTHER, USER, database, exporter

    db = database()
    db.tables["target_events"] = [
        {"user_id": USER, "concept_id": CONCEPT, "quote": "A stored example", "kind": "framed_use"},
        {"user_id": OTHER, "concept_id": CONCEPT, "quote": "Other learner", "kind": "framed_use"},
    ]
    assert [row["quote"] for row in exporter(db).export(USER)["learner"]["target_events"]] == ["A stored example"]


def test_refresh_rung_persists_the_demotion_computed_from_real_event_history():
    from datetime import UTC, datetime, timedelta

    from tests.learner.test_word_targets import USER_ID, build, save_words

    env = build()
    word = save_words(env, 1)[0]
    now = datetime.now(UTC)
    for context, offset in (("first-topic", 4), ("second-topic", 0)):
        env.events.record(USER_ID, concept_id=word.id, kind="spontaneous_use", outcome="correct",
                          event_key=context, occurred_at=now - timedelta(days=offset), context_key=context)
    env.service.refresh_rung(USER_ID, word.id, strict=True)
    assert env.targets.rows[word.id]["rung"] == 5
    env.events.record(USER_ID, concept_id=word.id, kind="spontaneous_use", outcome="incorrect",
                      event_key="failed-use", occurred_at=now + timedelta(seconds=1), context_key="third-topic")
    env.service.refresh_rung(USER_ID, word.id, strict=True)
    assert env.targets.rows[word.id]["rung"] == 4


@pytest.mark.parametrize("stale_case", ["track", "span", "missing_selector"])
def test_saving_a_prepared_occurrence_rejects_stale_track_or_span(stale_case):
    from app.modules.content.application.word_concepts import WordConceptError
    from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
    from tests.content.test_word_concepts import ITEM, OWNER, VIDEO, words

    concept = Concept(id=uuid4(), language_code="en", type=ConceptType.VOCABULARY,
                      canonical_text="harbour", normalized_text="harbour", sense_key="port")
    objects = []
    service, segment, _ = words("The harbour.", objects=objects, concepts=[concept])
    item = LearningObject(id=uuid4(), concept_id=concept.id, video_id=VIDEO, transcript_segment_id=segment.id,
                          evidence_text="harbour", start_codepoint=4, end_codepoint=11, start_ms=0, end_ms=1000)
    objects.append(item)
    user = SimpleNamespace(id=OWNER)
    assert service.from_occurrence(user, ITEM, item.id).id == concept.id
    if stale_case == "track":
        service.lookup.selected_track = lambda *_: SimpleNamespace(id=uuid4())
    elif stale_case == "missing_selector":
        service.lookup.selected_track = None
    else:
        item.end_codepoint = 9
    with pytest.raises(WordConceptError) as error:
        service.from_occurrence(user, ITEM, item.id)
    assert error.value.status_code == 404


def test_interrupted_chat_after_a_committed_action_replies_in_support_language(monkeypatch):
    from app.modules.learning.domain.companion import CompanionEntry
    from tests.learning.test_companion import ITEM_ID, USER, turn_output
    from tests.test_backend_audit_regressions import _text_service

    service = _text_service("memory", (turn_output(),))
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)

    def interrupted(session, **kwargs):
        session.turn_write_started = True
        raise ConnectionError("fixture interrupted after an action")

    monkeypatch.setattr(service, "_model_turn", interrupted)
    response = service.turn(USER, first.session_ticket, text="Let's continue.")
    assert response.language_code == "en" and response.support_language_code == "vi"
    assert response.reply == response.reply_support == "Câu trả lời bị gián đoạn. Mình có thể tiếp tục nhé."


def test_whole_video_worker_selects_current_track_and_reads_only_needed_segments():
    from tests.content.test_learning_content_preparation import (
        SEGMENT_1, SEGMENT_2, TRANSCRIPT_ID, VIDEO_ID, make_service, object_for,
    )

    item = object_for(SEGMENT_1, 0, 4)
    worker, _, resolution, enrichment = make_service()
    current = worker.transcripts.list_for_video(VIDEO_ID)[0]
    worker.transcripts.list_for_video = Mock(return_value=[current.model_copy(update={
        "id": uuid4(), "is_current": False,
    }), current])
    worker.max_segments = 1
    worker.read_segment_head = Mock(return_value=[SEGMENT_1, SEGMENT_2])
    worker.read_region_objects = Mock(return_value=[item])
    worker.segments.list_for_transcript = Mock(side_effect=AssertionError("bounded reads are configured"))
    worker.segments.get_by_id = Mock(side_effect=AssertionError("occurrences use already-loaded segments"))
    worker.learning_objects.list_for_video = Mock(side_effect=AssertionError("read only selected segments"))

    assert worker.prepare_claimed(VIDEO_ID).usable_count == 1
    worker.read_segment_head.assert_called_once_with(TRANSCRIPT_ID, limit=2)
    worker.read_region_objects.assert_called_once_with(VIDEO_ID, {SEGMENT_1.id})
    assert resolution.calls == [(SEGMENT_1.id, {"previous_context": None, "next_context": SEGMENT_2.text})]
    assert enrichment.calls == [(item.id, "vi")]

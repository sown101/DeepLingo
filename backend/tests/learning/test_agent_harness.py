"""The agent harness (plan phases 1-2): one core behind both channels, and how tool calls run."""
import asyncio
from types import SimpleNamespace

from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.agent.core import MAX_SESSION_TOOL_CALLS, MAX_TOOL_CALLS, AgentCore
from app.modules.learning.application.agent.tools import TOOL_SPECS, ToolRegistry
from app.modules.learning.application.agent.voice import ToolCall, VoiceSession
from tests.learning.test_realtime_companion import OWNER, FakeChannel, FakeConnection, service


def voice_session():
    ticket = SimpleNamespace(items=[], language_code="en", support_language_code="vi", scenario_id=None,
                             region_lines=(), excerpt=None, region_id=None)
    return VoiceSession(user=CurrentUser(id=OWNER), prepared=SimpleNamespace(ticket=ticket))


def voice_call(relay, session, call, connection=None):
    connection = connection or FakeConnection()
    asyncio.run(relay._tool_call(FakeChannel([]), connection, session, call))
    return connection.tool_responses[-1][2]


# --- Phase 1: the voice channel obeys the text channel's tool rules -------------------------

def test_voice_refuses_a_function_it_was_never_offered():
    # suggest_practice exists in the registry for the text channel only; Live was not declared it.
    response = voice_call(service(), voice_session(), ToolCall("1", "suggest_practice", {"tool": "dictation"}))
    assert response == {"error": "unknown function"}


def test_voice_limits_the_calls_of_one_agent_turn_and_a_new_turn_starts_again():
    relay, session = service(), voice_session()
    responses = [voice_call(relay, session, ToolCall(str(n), "offer_activity", {"kind": "review"}))
                 for n in range(MAX_TOOL_CALLS + 1)]
    assert responses[-1] == {"error": "too many calls"} and responses[0] == {"shown": True}
    AgentCore.begin_turn(session)
    assert voice_call(relay, session, ToolCall("x", "offer_activity", {"kind": "review"})) == {"shown": True}


def test_a_whole_conversation_has_a_call_budget():
    relay, session = service(), voice_session()
    session.tool_calls = MAX_SESSION_TOOL_CALLS
    assert voice_call(relay, session, ToolCall("1", "offer_activity", {"kind": "review"})) == {
        "error": "too many calls"}


def test_both_channels_check_replies_with_one_rule():
    session = voice_session()
    assert AgentCore.voice_reply(session, "Great job, you scored 9 out of 10!").breach == "grading_claim"
    assert AgentCore.text_reply_note(session, "Great job, you scored 9 out of 10!").startswith("(Never give")


def test_the_core_offers_only_its_specs():
    core = AgentCore(ToolRegistry(), [spec for spec in TOOL_SPECS if spec.name == "offer_activity"])
    result = asyncio.run(core.call(voice_session(), "show_tasks", {}))
    assert result.response == {"error": "unknown function"}


# --- Phase 2: how calls run ------------------------------------------------------------------

class SlowRegistry:
    """A registry whose calls take a while and record when they ran."""

    def __init__(self, delay=0.2, hang=()):
        self.delay, self.hang, self.started, self.calls = delay, set(hang), [], []

    async def call(self, session, name, args):
        self.calls.append(name)
        self.started.append(asyncio.get_running_loop().time())
        await asyncio.sleep(60 if name in self.hang else self.delay)
        from app.modules.learning.application.agent.tools import ToolResult
        return ToolResult({"found": True, "name": name}, [{"type": "x", "name": name}])


def specs(*names):
    return [spec for spec in TOOL_SPECS if spec.name in names]


def test_reads_of_one_batch_run_at_once():
    registry = SlowRegistry(delay=0.2)
    core = AgentCore(registry, specs("get_region", "get_due_cards", "get_study_requests"))

    async def batch():
        loop = asyncio.get_running_loop()
        began = loop.time()
        results = await core.run_calls(voice_session(), [("get_region", {}), ("get_due_cards", {}),
                                                         ("get_study_requests", {})])
        return results, loop.time() - began

    results, took = asyncio.run(batch())
    assert [result.response["name"] for result in results] == ["get_region", "get_due_cards", "get_study_requests"]
    assert took < 0.45  # three 0.2 s reads together, not one after another


def test_a_repeated_call_in_a_batch_runs_once_and_shows_nothing_again():
    registry = SlowRegistry(delay=0)
    session = voice_session()
    core = AgentCore(registry, specs("get_region"))
    results = asyncio.run(core.run_calls(session, [("get_region", {}), ("get_region", {})]))
    assert registry.calls == ["get_region"]
    assert results[1].response == results[0].response and results[1].events == []
    assert session.tool_calls == 2  # the repeat still counts against the limits


def test_a_read_that_misses_its_deadline_is_tried_once_more_and_an_action_never():
    registry = SlowRegistry(hang={"get_region", "edit_today"})
    core = AgentCore(registry, specs("get_region", "edit_today"))
    core.timeout_s = 0.05
    session = voice_session()
    read = asyncio.run(core.call(session, "get_region", {}))
    action = asyncio.run(core.call(session, "edit_today", {"change": "add", "kind": "review"}))
    assert registry.calls == ["get_region", "get_region", "edit_today"]
    assert read.response["error"] == "timeout" and action.response["error"] == "timeout"


def test_a_call_refused_for_a_missing_argument_says_which_one_and_its_shape():
    core = AgentCore(ToolRegistry(), specs("create_study_request"))
    result = asyncio.run(core.call(voice_session(), "create_study_request", {"kind": "word_review"}))
    assert result.response["created"] is False  # the tool's own answer is kept
    assert result.response["missing"] == ["item"] and "item" in result.response["expected"]
    assert "again" in result.response["note"]


def test_a_tool_that_gives_its_own_reason_is_left_as_it_is():
    core = AgentCore(ToolRegistry(), specs("show_hint"))
    result = asyncio.run(core.call(voice_session(), "show_hint", {"words": []}))
    assert result.response == {"shown": False, "reason": "question is required"}


# --- Phase 3: a Live session outlives one provider connection --------------------------------

from app.modules.learning.application.agent.realtime_port import (  # noqa: E402
    GoAway, RealtimeUnavailable, ResumptionUpdate, TranscriptPiece, TurnComplete,
)
from app.modules.learning.infrastructure.speech.gemini_live import parse_server_message  # noqa: E402
from tests.learning.test_realtime_companion import auth, start  # noqa: E402


class ResumingVoice:
    """Opens a new fake connection each time; remembers the handle each was opened with."""
    model_name = "fake-live"

    def __init__(self, fail_resume=False):
        self.connections, self.handles, self.fail_resume = [], [], fail_resume

    async def open(self, *, language_code, instruction, silence_ms, resume_handle=None):
        if resume_handle and self.fail_resume:
            raise RealtimeUnavailable("down")
        connection = FakeConnection()
        self.connections.append(connection)
        self.handles.append(resume_handle)
        return connection


def resuming_session(steps, voice=None):
    """A conversation whose provider sends `steps`: events, or ("next", event) for the newest connection."""
    voice = voice or ResumingVoice()
    relay = service(voice=voice)
    channel = FakeChannel([auth(), start()])

    async def scenario():
        task = asyncio.create_task(relay.run(channel))
        await asyncio.sleep(0.05)
        for step in steps:
            target = voice.connections[-1]
            await target.events_queue.put(step)
            await asyncio.sleep(0.05)
        if not task.done():
            await channel.inbound.put(("text", '{"type": "end"}'))
        await asyncio.wait_for(task, 3)

    asyncio.run(scenario())
    return voice, channel


def test_the_provider_messages_for_resuming_are_read():
    events = parse_server_message({"sessionResumptionUpdate": {"newHandle": "h-1", "resumable": True},
                                   "goAway": {"timeLeft": "9.5s"}})
    assert events == [ResumptionUpdate(handle="h-1", resumable=True), GoAway(time_left_ms=9500)]


def test_go_away_continues_the_same_session_on_a_new_connection():
    voice, channel = resuming_session([
        ResumptionUpdate(handle="h-1", resumable=True),
        GoAway(time_left_ms=5000),
        TranscriptPiece("companion", "Where were we? You like flying."), TurnComplete(),
    ])
    assert voice.handles == [None, "h-1"] and voice.connections[0].closed
    assert "resumed" in channel.types()
    lines = [message["text"] for message in channel.json if message["type"] == "transcript"]
    assert lines == ["Where were we? You like flying."]
    assert channel.json[-1]["type"] == "ended" and channel.json[-1]["reason"] == "learner_ended"


def test_a_dropped_connection_is_resumed_with_the_latest_handle():
    voice, channel = resuming_session([
        ResumptionUpdate(handle="h-1", resumable=True), ResumptionUpdate(handle="h-2", resumable=True),
        ResumptionUpdate(handle=None, resumable=False),  # mid-turn: the last good handle is kept
        RealtimeUnavailable("network"),
    ])
    assert voice.handles == [None, "h-2"] and channel.json[-1]["reason"] == "learner_ended"


def test_without_a_handle_or_when_resuming_fails_the_session_ends_as_before():
    _, channel = resuming_session([RealtimeUnavailable("network")])
    assert channel.json[-1]["reason"] == "provider_closed"
    _, channel = resuming_session([ResumptionUpdate(handle="h-1", resumable=True), GoAway()],
                                  voice=ResumingVoice(fail_resume=True))
    assert channel.json[-1]["reason"] == "provider_closed"


# --- Phase 3: the learner's socket can drop and come back --------------------------------------

import json  # noqa: E402

from app.modules.learning.application.agent import client_resume  # noqa: E402
from tests.learning.test_realtime_companion import FakeVoice  # noqa: E402


def resume_message(session_id, last_seq):
    return ("text", json.dumps({"type": "resume", "session_id": session_id, "last_seq": last_seq}))


def test_a_dropped_socket_is_taken_over_by_a_new_one_with_the_missed_events():
    voice = FakeVoice()
    relay = service(voice=voice)
    first = FakeChannel([auth(), start()])

    async def scenario():
        task = asyncio.create_task(relay.run(first))
        await asyncio.sleep(0.05)
        session_id = first.json[0]["session_id"]
        seen = len(first.json)
        await first.inbound.put(("closed", None))  # the network drops the learner's socket
        await asyncio.sleep(0.02)
        await voice.connection.events_queue.put(TranscriptPiece("companion", "Are you still there?"))
        await asyncio.sleep(0.05)
        second = FakeChannel([auth(), resume_message(session_id, seen)])
        reattached = asyncio.create_task(relay.run(second))
        await asyncio.sleep(0.05)
        await voice.connection.events_queue.put(TurnComplete())
        await asyncio.sleep(0.05)
        await second.inbound.put(("text", '{"type": "end"}'))
        await asyncio.wait_for(task, 3)
        await asyncio.wait_for(reattached, 3)
        return second

    second = asyncio.run(scenario())
    assert second.json[0] == {"type": "transcript", "role": "companion", "text": "Are you still there?"}
    assert second.types()[-1] == "ended" and second.json[-1]["reason"] == "learner_ended"


def test_only_the_same_learner_can_take_over_a_running_session():
    relay = service()
    channel = FakeChannel([auth(), resume_message(str(OWNER), 0)])
    asyncio.run(relay.run(channel))
    assert channel.closed == 4404 and channel.json[-1]["code"] == "realtime_session_gone"


def test_without_a_new_socket_the_session_ends_after_the_grace_period(monkeypatch):
    monkeypatch.setattr(client_resume, "REATTACH_GRACE_S", 0.1)
    relay = service()
    channel = FakeChannel([auth(), start(), ("closed", None)])

    async def scenario():
        await asyncio.wait_for(relay.run(channel), 3)

    asyncio.run(scenario())
    assert relay.live == {}


# --- Phase 4: the text turn is sent as soon as the agent answers; its speech follows ------------

from fastapi.testclient import TestClient  # noqa: E402

from app.bootstrap.wiring.identity import get_jwt_verifier  # noqa: E402
from app.bootstrap.wiring.speaking import get_companion_service, get_speaking_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.learning.application.agent.text import speech_parts  # noqa: E402
from app.modules.learning.domain.companion import CompanionEntry  # noqa: E402
from app.platform.rate_limit import SlidingWindowLimiter  # noqa: E402
from tests.learning.test_companion import ITEM_ID, USER, make_service, turn_output  # noqa: E402


def test_a_reply_is_spoken_in_natural_parts():
    assert speech_parts("Yes! I went to the market yesterday. What did you buy there?", "en") == [
        "Yes! I went to the market yesterday.", "What did you buy there?"]
    assert speech_parts("好！我昨天去了市场。你买了什么？", "zh") == ["好！我昨天去了市场。", "你买了什么？"]
    assert speech_parts("Hello there", "en") == ["Hello there"]
    assert speech_parts("Hi. Ok.", "en") == ["Hi. Ok."]  # too short to cut


def test_the_stream_sends_the_turn_first_then_each_sentence_of_speech():
    reply = "That sounds great. Where did you fly last year?"
    service = make_service(outputs=(turn_output(), turn_output(reply=reply)))
    app.dependency_overrides[get_companion_service] = lambda: service
    app.dependency_overrides[get_jwt_verifier] = lambda: SimpleNamespace(verify=lambda token: CurrentUser(id=OWNER))
    app.dependency_overrides[get_speaking_rate_limiter] = lambda: SlidingWindowLimiter({"companion_turn": (100, 60.0)})
    try:
        ticket = service.start(USER, CompanionEntry.VIDEO, ITEM_ID).session_ticket
        service.synthesizer.calls.clear()
        response = TestClient(app).post("/api/v1/v3/learner/me/companion/turns/stream",
                                        data={"session_ticket": ticket, "text": "I love flying"},
                                        headers={"Authorization": "Bearer a.b.c"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in response.text.splitlines()]
    assert [line["type"] for line in lines] == ["turn", "audio", "audio", "done"]
    turn = lines[0]["turn"]
    assert turn["reply"] == reply and turn["audio"] is None and turn["audio_status"] == "streaming"
    assert [call[0] for call in service.synthesizer.calls] == ["That sounds great.", "Where did you fly last year?"]
    assert lines[1]["audio"]["mime_type"] == "audio/mpeg" and lines[1]["index"] == 0


def test_a_failed_stream_turn_is_an_ordinary_error():
    service = make_service(outputs=(turn_output(),))
    app.dependency_overrides[get_companion_service] = lambda: service
    app.dependency_overrides[get_jwt_verifier] = lambda: SimpleNamespace(verify=lambda token: CurrentUser(id=OWNER))
    app.dependency_overrides[get_speaking_rate_limiter] = lambda: SlidingWindowLimiter({"companion_turn": (100, 60.0)})
    try:
        response = TestClient(app).post("/api/v1/v3/learner/me/companion/turns/stream",
                                        data={"session_ticket": "not-a-ticket", "text": "hi"},
                                        headers={"Authorization": "Bearer a.b.c"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code in (409, 410, 422) and response.json()["detail"]["code"]

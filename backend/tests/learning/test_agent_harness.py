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

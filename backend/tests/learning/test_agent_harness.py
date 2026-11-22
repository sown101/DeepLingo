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

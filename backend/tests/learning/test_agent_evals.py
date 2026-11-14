"""The agent's fixed eval scenarios with a scripted fake model (TARGET_DESIGN §7): no live AI in normal tests.

The fake model plays a well-behaved agent; what is measured is what the server decides around it: the tool it
lets the agent call and on whose data, the hint step it opens on hesitation, the grammar_redo it creates for a
corrected approved point, that nothing of another learner reaches the prompt or the answer, and that each turn
is logged. The same scenarios run against the real model in `scripts/agent/eval_live.py`.
"""
import pytest

from app.modules.learning.application.agent.prompts import OPEN_START_TURN
from app.modules.learning.application.agent.evals import OTHER_SECRET, PAST_SIMPLE, SCENARIOS, run_scenario


def turn(reply="Do you like it?", support="Bạn có thích không?", **overrides):
    data = {"reply": reply, "reply_support": support, "hint_question_support": "Bạn thích gì?",
            "hint_item_ids": [], "hint_frame": {"frame": "I like ___.", "reason_support": "Nói sở thích."},
            "hint_model_sentence": "I like coffee.", "correction": None, "used_item_ids": [], "next": "continue"}
    data.update(overrides)
    return data


def respond(**overrides):
    return {"action": "respond", "lookup_word": None, "turn": turn(**overrides)}


ZH = {"reply": "你喜欢喝什么茶？", "support": "Bạn thích uống trà gì?", "hint_frame": None,
      "hint_model_sentence": "我喜欢喝绿茶。"}
SCRIPTS = {
    "a1_topic_en": [turn(), respond(reply="Nice! Do you drink coffee every day?")],
    "hsk1_topic_zh": [turn(reply="你好！你喜欢喝茶吗？", support="Chào bạn! Bạn thích uống trà không?",
                           hint_frame=None, hint_model_sentence="我喜欢喝茶。"), respond(**ZH)],
    "hesitation": [turn(reply="What do you drink in the morning?"),
                   respond(reply="Take your time. What do you drink in the morning?")],
    "grammar_error": [turn(reply="What did you do yesterday?"), respond(
        reply="Try again: Yesterday I went to the market.", next="retry",
        correction={"quote": "I go", "suggestion": "I went", "note_support": "Thử lại: dùng quá khứ 'went'.",
                    "grammar_point": PAST_SIMPLE})],
    "off_topic": [turn(), respond(reply="Let's talk about you. What do you like to drink?")],
    "roleplay": [turn(reply="Good evening! How can I help you?"),
                 respond(reply="Let me check. What is your name, please?")],
    "yesterday": [turn(), {"action": "read", "lookup_word": None, "turn": None, "tool": "get_recent_activity",
                           "days": 1},
                  respond(reply="Yesterday you reviewed airport and did a dictation. Shall we use airport now?")],
}


class ScriptedModel:
    provider_name, model_name = "fake", "fake-agent"

    def __init__(self, outputs):
        self.outputs, self.prompts = list(outputs), []

    def generate_structured(self, prompt, response_model, **kwargs):
        self.prompts.append(prompt)
        return response_model.model_validate(self.outputs.pop(0))


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[scenario.id for scenario in SCENARIOS])
def test_scenario_passes_with_a_well_behaved_fake_model(scenario):
    model = ScriptedModel(SCRIPTS[scenario.id])
    result = run_scenario(model, scenario)
    assert result.ok, result.checks
    assert model.outputs == []  # the agent loop asked exactly as often as the scenario expects
    assert all(OTHER_SECRET not in prompt for prompt in model.prompts)
    assert result.latency_ms >= 0


def test_the_agent_opens_by_asking_what_the_learner_wants_and_picks_no_topic():
    """Home without a chosen topic: the opening prompt forbids picking one and the view offers the choices."""
    for scenario in SCENARIOS:
        model = ScriptedModel(SCRIPTS[scenario.id])
        result = run_scenario(model, scenario)
        assert result.checks["opening_choices"]
        assert (OPEN_START_TURN in model.prompts[0]) == (scenario.scenario_id is None)
        assert ("easy question about the topic" not in model.prompts[0]) == (scenario.scenario_id is None)


def test_the_scenario_set_covers_the_required_cases():
    assert {scenario.id for scenario in SCENARIOS} == {
        "a1_topic_en", "hsk1_topic_zh", "hesitation", "grammar_error", "off_topic", "roleplay", "yesterday"}


def test_what_did_i_study_yesterday_reads_the_learners_own_log_and_answers_from_it():
    scenario = next(item for item in SCENARIOS if item.id == "yesterday")
    model = ScriptedModel(SCRIPTS["yesterday"])
    result = run_scenario(model, scenario)
    assert result.tools == ["get_recent_activity"]
    # The tool result reached the model as data, with the learner's own word and none of anyone else's.
    assert "You called get_recent_activity" in model.prompts[-1] and "airport" in model.prompts[-1]
    assert "boarding pass" in model.prompts[-1]


def test_hesitation_opens_the_first_hint_and_tells_the_model_not_to_move_on():
    scenario = next(item for item in SCENARIOS if item.id == "hesitation")
    model = ScriptedModel(SCRIPTS["hesitation"])
    assert run_scenario(model, scenario).hint_level == 1
    assert "The learner hesitated" in model.prompts[-1]


def test_a_wrong_or_missing_tool_choice_fails_the_scenario():
    scenario = next(item for item in SCENARIOS if item.id == "yesterday")
    result = run_scenario(ScriptedModel([turn(), respond(reply="I do not know. What do you like?")]), scenario)
    assert result.ok is False and result.checks["tool"] is False


def test_a_correction_without_an_approved_point_creates_no_request_and_fails_the_grammar_scenario():
    scenario = next(item for item in SCENARIOS if item.id == "grammar_error")
    script = [turn(reply="What did you do yesterday?"), respond(
        reply="Try again: Yesterday I went to the market.", next="retry",
        correction={"quote": "I go", "suggestion": "I went", "note_support": "Thử lại.",
                    "grammar_point": "en.made.up"})]
    result = run_scenario(ScriptedModel(script), scenario)
    assert result.checks["grammar_redo"] is False

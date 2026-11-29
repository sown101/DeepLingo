"""Unit tests for scripts/agent/eval_live.py (--repeat, --json, --compare, --judge, --cap-usd)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.platform.llm.port import ChatReply  # noqa: E402
from scripts.agent.eval_live import Meter, format_comparison, main  # noqa: E402
from tests.learning.test_agent_evals import SCRIPTS  # noqa: E402
from tests.learning.test_companion import FakeModel  # noqa: E402


def test_eval_live_repeat_json_compare_and_judge(tmp_path, monkeypatch, capsys):
    judge_json = (
        '{"level_fit":{"pass":true,"reason":"ok"},'
        '"one_question":{"pass":true,"reason":"ok"},'
        '"support_explanation":{"pass":true,"reason":"ok"},'
        '"warm_no_grading":{"pass":true,"reason":"ok"}}'
    )
    script = list(SCRIPTS["a1_topic_en"]) + [ChatReply(judge_json)] + list(SCRIPTS["a1_topic_en"]) + [ChatReply(judge_json)]
    fake_model = FakeModel(script)
    fake_model.model_name = "fake-eval-model"
    monkeypatch.setattr("scripts.agent.eval_live._build_provider", lambda: fake_model)

    old_path = tmp_path / "old.json"
    old_path.write_text(json.dumps({"scenarios": [{"id": "a1_topic_en", "pass_rate": 0.5}]}), encoding="utf-8")
    out_path = tmp_path / "new.json"

    rc = main(["--only", "a1_topic_en", "--repeat", "2", "--judge", "--json", str(out_path), "--compare", str(old_path)])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert "a1_topic_en" in stdout
    assert "+0.50" in stdout

    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["model"] == "fake-eval-model"
    assert data["repeat"] == 2
    assert data["scenarios"][0]["pass_rate"] == 1.0
    assert data["scenarios"][0]["judge_passed"] == 2
    assert data["scenarios"][0]["judge_scored"] == 2


def test_eval_live_cap_usd_stops_repeats(monkeypatch, capsys):
    fake_model = FakeModel(list(SCRIPTS["a1_topic_en"]) * 3)
    fake_model.model_name = "fake-eval-model"
    monkeypatch.setattr("scripts.agent.eval_live._build_provider", lambda: fake_model)

    # Start with cap already below PER_SCENARIO_GUARD_USD so it stops before running any repeat.
    rc = main(["--only", "a1_topic_en", "--repeat", "3", "--cap-usd", "0.05"])
    assert rc == 1
    assert "stopped before a1_topic_en" in capsys.readouterr().out
    assert Meter(0.5, 3.0).usd == 0.0

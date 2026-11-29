"""Tests for scripts/agent/voice_trial_report.py using a sample journal log file."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.agent.voice_trial_report import main, parse_log_text, summarize  # noqa: E402

SAMPLE_LOG = """\
Nov 19 13:00:00 vm python[101]: INFO app.voice agent_voice_trace entry=home mode=open language=en
Nov 19 13:01:00 vm python[101]: INFO app.voice voice_session_summary session=11111111-1111-4111-8111-111111111111 language=en mode=open end_reason=learner_ended breach=None seconds=120.5 learner_turns=6 agent_turns=6 interruptions=1 stalls=2 hints_shown=1 language_slips=0 tools=show_hint:1,get_due_cards:2 tool_ms_max=15 tools_rejected=0 reply_p50_ms=420 reply_p90_ms=680 reply_max_ms=710 interrupt_p50_ms=110 interrupt_max_ms=110 provider_closed=false audio_out_seconds=45.2
Nov 19 13:05:00 vm python[101]: INFO app.voice voice_session_summary session=22222222-2222-4222-8222-222222222222 language=zh mode=roleplay end_reason=provider_closed breach=None seconds=90.0 learner_turns=4 agent_turns=4 interruptions=2 stalls=0 hints_shown=0 language_slips=1 tools=show_correction:1,get_due_cards:1 tool_ms_max=20 tools_rejected=1 reply_p50_ms=500 reply_p90_ms=800 reply_max_ms=820 interrupt_p50_ms=null interrupt_max_ms=null provider_closed=true audio_out_seconds=30.0
"""


def test_parse_and_summarize_sample_log(tmp_path, capsys):
    log_path = tmp_path / "journal.log"
    out_path = tmp_path / "out.json"
    log_path.write_text(SAMPLE_LOG, encoding="utf-8")

    rc = main([str(log_path), "--json", str(out_path)])
    assert rc == 0

    stdout = capsys.readouterr().out
    assert "sessions=2" in stdout
    assert "total_interruptions=3" in stdout
    assert "11111111-1111-4111-8111-111111111111" in stdout
    assert "22222222-2222-4222-8222-222222222222" in stdout

    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert len(data["sessions"]) == 2
    assert data["summary"]["sessions_count"] == 2
    assert data["summary"]["reply_p50_ms"] == 420
    assert data["summary"]["reply_p90_ms"] == 800
    assert data["summary"]["total_interruptions"] == 3
    assert data["summary"]["end_reasons"] == {"learner_ended": 1, "provider_closed": 1}
    assert data["summary"]["top_tools"] == {"get_due_cards": 3, "show_hint": 1, "show_correction": 1}
    assert data["sessions"][1]["interrupt_p50_ms"] is None
    assert data["sessions"][1]["provider_closed"] is True


def test_empty_log_returns_clean_message(tmp_path, capsys):
    log_path = tmp_path / "empty.log"
    log_path.write_text("unrelated line\n", encoding="utf-8")
    assert parse_log_text("unrelated line\n") == []
    assert summarize([])["sessions_count"] == 0
    assert main([str(log_path)]) == 0
    assert "No voice_session_summary" in capsys.readouterr().out

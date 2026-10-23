"""M1 acceptance budget and runtime report, offline: the arithmetic of the two planned runs, the proposed caps, and the
fallback chains of the runtime report on a configuration built here. No provider, no database, no real configuration."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from scripts.platform import acceptance_budget as budget
from scripts.platform import acceptance_runtime_report as report


def test_the_unit_costs_match_the_official_prices_and_the_code_bounds():
    assert budget.text_request_usd() == Decimal("0.0074")  # 8000 x 0.30 + 2000 x 2.50, per million
    assert budget.stt_request_usd() == Decimal("0.00143")  # 600 audio tokens x 0.30 + 500 x 2.50, per million
    assert budget.tts_call_usd() == Decimal("0.009")  # 600 characters x 15 per million
    assert budget.pa_call_usd(60, prosody=True) == pytest.approx(Decimal("60") * Decimal("1.30") / 3600)
    assert budget.pa_call_usd(60, prosody=False) == pytest.approx(Decimal("60") / 3600)


def test_the_en_run_is_the_sum_of_its_paths_and_is_below_its_proposed_cap():
    plan = budget.run_plan("en")
    assert sum(plan["by_path_usd"].values()) == plan["worst_case_usd"]
    assert plan["by_path_usd"]["region_preparation"] == Decimal("0.0296")
    assert plan["by_path_usd"]["companion_opening"] == Decimal("0.0148")
    assert plan["counts"] == {"text_requests": 12, "stt_requests": 2, "tts_calls": 4, "assessment_calls": 4,
                              "assessment_seconds": 150, "tts_chars_max": 2400}
    assert plan["worst_case_usd"] <= plan["proposed_run_cap_usd"]


def test_the_zh_run_has_no_prosody_so_it_is_cheaper_on_assessment_only():
    en, zh = budget.run_plan("en"), budget.run_plan("zh")
    assert zh["prosody"] is False and en["prosody"] is True
    assert zh["worst_case_usd"] < en["worst_case_usd"]
    assert zh["by_path_usd"]["region_preparation"] == en["by_path_usd"]["region_preparation"]
    assert zh["proposed_run_cap_usd"] <= Decimal("0.26") and en["proposed_run_cap_usd"] == Decimal("0.28")


def test_the_cap_is_the_worst_case_with_headroom_rounded_up_to_the_cent():
    assert budget.ceiling_cap(Decimal("0.1818267")) == Decimal("0.28")
    assert budget.ceiling_cap(Decimal("0.1")) == Decimal("0.15")


def test_an_unknown_language_is_refused():
    with pytest.raises(ValueError):
        budget.run_plan("vi")


def _settings(**overrides):
    base = dict(AI_PROVIDER="gemini", AI_MODEL_NAME="fallback-model", AI_EXTRACTION_MODEL="", COMPANION_MODEL="",
                SPEAKING_COACH_MODEL="", SPEAKING_TRANSCRIPTION_MODEL="", AZURE_SPEECH_KEY="k", AZURE_SPEECH_REGION="eastasia",
                COMPANION_TTS_PROVIDER="azure", CONTENT_TRANSCRIPT_SOURCE="caption_track", COMPANION_REALTIME_ENABLED=False,
                COMPANION_REALTIME_MODEL="rt", AI_TRANSCRIPTION_MODEL="", GEMINI_API_KEY="g", AI_COST_LEDGER_MODE="off",
                ai_runtime_api_key="secret-value", ai_runtime_base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
    base.update(overrides)
    return SimpleNamespace(**base)


def _row(rows, name):
    return next(r for r in rows if r["client"] == name)


def test_an_empty_override_takes_the_fallback_and_says_so():
    rows = report.resolve(_settings())
    assert _row(rows, "region preparation questions and enrichment")["model"] == "fallback-model"
    assert _row(rows, "region preparation questions and enrichment")["source"] == "AI_MODEL_NAME"
    assert _row(rows, "companion and jam speech-to-text")["source"] == "AI_MODEL_NAME"


def test_a_set_override_wins_over_the_fallback():
    rows = report.resolve(_settings(COMPANION_MODEL="coach-model", SPEAKING_COACH_MODEL="other"))
    row = _row(rows, "companion turn and opening")
    assert row["model"] == "coach-model" and row["source"] == "COMPANION_MODEL"


def test_the_report_never_prints_a_key_and_shows_only_host_and_path():
    text = report.json.dumps(report.resolve(_settings()), default=str)
    assert "secret-value" not in text
    assert "generativelanguage.googleapis.com" in text and "/v1beta/openai/" in text
    assert "?" not in text and "@" not in text


def test_azure_is_reported_disabled_without_a_region():
    rows = report.resolve(_settings(AZURE_SPEECH_REGION=""))
    assert _row(rows, "shadowing pronunciation assessment")["enabled"] is False
    assert _row(rows, "companion text to speech")["enabled"] is False

"""M1 acceptance budget and runtime report, offline: the arithmetic of the two planned runs with the measured bounds, the
proposed caps, and the fallback chains of the runtime report on a configuration built here. No provider, no database,
no real configuration."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.platform.llm.cost_recording import reservation_usd
from app.platform.llm.pricing import ModelBound, ModelPrice
from scripts.platform import acceptance_budget as budget
from scripts.platform import acceptance_runtime_report as report


def test_the_unit_costs_follow_the_measured_bounds_and_the_official_prices():
    assert budget.text_request_usd(1500) == Decimal("0.00855")  # 16000 x 0.30 + 1500 x 2.50, per million
    assert budget.text_request_usd(1600) == Decimal("0.0088")
    assert budget.stt_request_usd() == Decimal("0.00855")
    assert budget.tts_call_usd() == Decimal("0.0108")  # 720 billed characters x 15 per million
    assert budget.pa_call_usd(60, prosody=True) == Decimal("0.02166667")
    assert budget.pa_call_usd(60, prosody=False) == Decimal("0.01666667")


def test_each_reservation_is_at_least_the_production_reservation_for_the_same_body():
    """The acceptance table's bound is the one the production reservation uses: the two must agree."""
    bound = ModelBound(ModelPrice("gemini-3.5-flash-lite", 0.30, 2.50, "gemini-2026-10-20"), budget.INPUT_BOUND_TOKENS,
                       budget.OUTPUT_BOUND_TOKENS)
    for output in (budget.COMPANION_OUTPUT_TOKENS, budget.REGION_OUTPUT_TOKENS):
        body = {"model": "gemini-3.5-flash-lite", "max_tokens": output, "messages": []}
        assert reservation_usd(bound, body) == pytest.approx(float(budget.text_request_usd(output)), abs=1e-8)


def test_the_en_run_is_the_sum_of_its_paths_and_is_below_its_cap():
    plan = budget.run_plan("en")
    assert sum(plan["by_path_usd"].values()) == plan["worst_case_usd"]
    assert plan["by_path_usd"]["region_preparation"] == Decimal("0.0352")
    assert plan["by_path_usd"]["companion_opening"] == Decimal("0.0171")
    assert plan["counts"] == {"text_requests": 12, "stt_requests": 2, "tts_calls": 4, "assessment_calls": 4,
                              "assessment_seconds": 150, "tts_billed_chars_max": 2880}
    assert plan["worst_case_usd"] == Decimal("0.21806668")
    assert plan["proposed_run_cap_usd"] == Decimal("0.33")
    assert plan["worst_case_usd"] <= plan["proposed_run_cap_usd"]


def test_the_zh_run_has_no_prosody_so_it_is_cheaper_on_assessment_only():
    en, zh = budget.run_plan("en"), budget.run_plan("zh")
    assert zh["prosody"] is False and en["prosody"] is True
    assert zh["worst_case_usd"] == Decimal("0.20556668")
    assert zh["proposed_run_cap_usd"] == Decimal("0.31")
    assert zh["by_path_usd"]["region_preparation"] == en["by_path_usd"]["region_preparation"]
    assert zh["by_path_usd"]["companion_turns"] < en["by_path_usd"]["companion_turns"]


def test_the_cap_is_the_worst_case_with_headroom_rounded_up_to_the_cent():
    assert budget.ceiling_cap(Decimal("0.21806668")) == Decimal("0.33")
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

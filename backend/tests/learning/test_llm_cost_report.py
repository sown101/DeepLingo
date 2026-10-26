"""Offline LLM cost report from fake `llm_usage` log lines: grouping, unpriced and missing counts, outputs."""
import csv
import json

import pytest

from scripts.learning import llm_cost_report
from scripts.learning.pilot.cost_report import cost_report
from scripts.learning.pilot.usage_log import Price, UsageLine, parse_line, read_usage

ITEM = "11111111-1111-1111-1111-111111111111"
REGION = "22222222-2222-2222-2222-222222222222"


def usage_line(model, task, prompt, completion, scope, at, prefix="2026-10-20 07:00:00 - app - INFO - "):
    tail = f" scope={scope} at={at}" if scope else ""
    return (f"{prefix}llm_usage provider=openai_compatible model={model} response_model={task} "
            f"prompt_tokens={prompt} completion_tokens={completion} reasoning_tokens=None{tail}")


FAKE_LOG = "\n".join([
    # Logger prefix in local time (+07): the UTC day comes from `at`, not from the prefix.
    usage_line("gemini-x", "CompanionTurnOutput", 1000, 200, f"companion:{ITEM}", "2026-10-19T23:59:30Z",
               prefix="2026-10-20 06:59:30 - app - INFO - "),
    usage_line("gemini-x", "CompanionTurnOutput", 2000, 100, f"companion:{ITEM}", "2026-10-20T00:00:10Z"),
    usage_line("gemini-x", "CompanionTurnOutput", 3000, 300, f"companion:{ITEM}", "2026-10-20T01:00:00Z"),
    usage_line("gemini-x", "CompanionTurnOutput", "None", 50, f"companion:{ITEM}", "2026-10-20T02:00:00Z"),
    usage_line("other-model", "RegionQuestions", 500, 50, f"region_preparation:{REGION}", "2026-10-20T03:00:00Z"),
    usage_line("gemini-x", "WordSense", 400, 40, None, None),      # written before S7: no scope, no time
    "2026-10-20 07:00:00 - app - INFO - companion_trace phase=turn outcome=ok",
    "",
])
PRICES = {"gemini-x": Price(0.30, 2.50)}


def rows_by(report):
    return {(r["day"], r["model"], r["task"], r["scope"]): r for r in report["rows"]}


@pytest.fixture
def fake_log(tmp_path):
    path = tmp_path / "app.log"
    path.write_text(FAKE_LOG, encoding="utf-8")
    return path


def test_parser_keeps_which_billed_counts_were_missing():
    assert parse_line(usage_line("m", "R", "None", 5, None, None)).missing_tokens == ("prompt_tokens",)
    assert parse_line(usage_line("m", "R", 5, "None", None, None)).missing_tokens == ("completion_tokens",)
    assert parse_line(usage_line("m", "R", 5, 5, None, None)).missing_tokens == ()


def test_groups_by_utc_day_model_task_and_scope(fake_log):
    report = cost_report(read_usage([fake_log]), PRICES)
    rows = rows_by(report)
    assert list(rows) == [
        ("2026-10-19", "gemini-x", "CompanionTurnOutput", "companion"),
        ("2026-10-20", "gemini-x", "CompanionTurnOutput", "companion"),
        ("2026-10-20", "other-model", "RegionQuestions", "region_preparation"),
        (None, "gemini-x", "WordSense", "none"),
    ]
    day19 = rows[("2026-10-19", "gemini-x", "CompanionTurnOutput", "companion")]
    assert day19["status"] == "complete" and day19["calls"] == 1
    assert day19["cost_usd"] == pytest.approx((1000 * 0.30 + 200 * 2.50) / 1_000_000)
    old = rows[(None, "gemini-x", "WordSense", "none")]
    assert old["status"] == "complete" and old["cost_usd"] == pytest.approx((400 * 0.30 + 40 * 2.50) / 1_000_000)
    assert report["totals"]["lines_without_time"] == 1


def test_missing_tokens_make_a_group_partial_not_cheaper(fake_log):
    row = rows_by(cost_report(read_usage([fake_log]), PRICES))[
        ("2026-10-20", "gemini-x", "CompanionTurnOutput", "companion")]
    assert row["calls"] == 3 and row["calls_missing_tokens"] == 1 and row["uncomputed_calls"] == 1
    assert (row["prompt_tokens"], row["completion_tokens"]) == (5000, 400)  # the incomplete call is not summed
    assert row["status"] == "partial" and row["cost_usd"] is None
    assert row["cost_usd_computed"] == pytest.approx((5000 * 0.30 + 400 * 2.50) / 1_000_000)


def test_a_model_without_price_is_not_computed_and_never_zero(fake_log):
    report = cost_report(read_usage([fake_log]), PRICES)
    row = rows_by(report)[("2026-10-20", "other-model", "RegionQuestions", "region_preparation")]
    assert row["status"] == "not_computed" and row["calls_missing_price"] == 1
    assert row["cost_usd"] is None and row["cost_usd_computed"] is None
    totals = report["totals"]
    assert totals["calls"] == 6 and totals["uncomputed_calls"] == 2 and totals["status"] == "partial"
    assert totals["cost_usd"] is None and totals["models_without_price"] == ["other-model"]


def test_without_any_price_nothing_is_computed(fake_log):
    totals = cost_report(read_usage([fake_log]), {})["totals"]
    assert totals["status"] == "not_computed" and totals["cost_usd"] is None and totals["cost_usd_computed"] is None
    assert totals["models_without_price"] == ["gemini-x", "other-model"]


def test_a_wildcard_price_covers_other_models_and_a_zero_price_is_a_real_zero(fake_log):
    lines = [line for line in read_usage([fake_log]) if not line.missing_tokens]
    report = cost_report(lines, {**PRICES, "*": Price(0.0, 0.0)})
    assert report["totals"]["status"] == "complete" and report["totals"]["models_without_price"] == []
    row = rows_by(report)[("2026-10-20", "other-model", "RegionQuestions", "region_preparation")]
    assert row["status"] == "complete" and row["cost_usd"] == 0.0


def test_cli_writes_json_and_csv_with_empty_cells_for_uncomputed(fake_log, tmp_path, capsys):
    out_json, out_csv = tmp_path / "cost.json", tmp_path / "cost.csv"
    assert llm_cost_report.main(["--usage-log", str(fake_log), "--price", "gemini-x=0.30,2.50",
                                 "--json", str(out_json), "--csv", str(out_csv)]) == 0
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["sources"] == ["app.log"] and len(report["rows"]) == 4
    assert report["prices_usd_per_1m_tokens"] == {"gemini-x": {"input": 0.30, "output": 2.50}}
    with out_csv.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["status"] for r in rows] == ["complete", "partial", "not_computed", "complete"]
    unpriced = rows[2]
    assert unpriced["cost_usd"] == "" and unpriced["cost_usd_computed"] == "" and unpriced["calls_missing_price"] == "1"
    assert rows[3]["day"] == ""
    assert capsys.readouterr().out == ""  # files were asked for: nothing on stdout


def test_cli_prints_json_without_output_files(fake_log, capsys):
    assert llm_cost_report.main(["--usage-log", str(fake_log)]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["status"] == "not_computed"


@pytest.mark.parametrize("price", ["gemini-x", "gemini-x=0.3", "gemini-x=a,b", "=1,1", "gemini-x=-1,1",
                                   "gemini-x=nan,1"])
def test_cli_rejects_malformed_or_negative_prices(fake_log, price):
    with pytest.raises(SystemExit) as exit_info:
        llm_cost_report.main(["--usage-log", str(fake_log), "--price", price])
    assert exit_info.value.code == 2


def test_cli_rejects_a_missing_log_file(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        llm_cost_report.main(["--usage-log", str(tmp_path / "absent.log")])
    assert exit_info.value.code == 2


def test_parse_line_rejects_negative_or_non_integer_tokens_and_keeps_valid_zero():
    # Valid zero tokens: not missing, not rejected
    zero_line = usage_line("m", "R", 0, 0, None, None)
    parsed = parse_line(zero_line)
    assert parsed is not None
    assert parsed.prompt_tokens == 0 and parsed.completion_tokens == 0
    assert parsed.missing_tokens == ()
    assert parsed.invalid_tokens == ()

    # Negative tokens: kept as uncomputed/invalid UsageLine, not dropped as None
    neg_prompt = parse_line(usage_line("m", "R", -5, 10, None, None))
    assert neg_prompt is not None
    assert neg_prompt.prompt_tokens == 0 and neg_prompt.completion_tokens == 10
    assert neg_prompt.missing_tokens == ("prompt_tokens",)
    assert neg_prompt.invalid_tokens == ("prompt_tokens",)

    neg_comp = parse_line(usage_line("m", "R", 10, -1, None, None))
    assert neg_comp is not None
    assert neg_comp.prompt_tokens == 10 and neg_comp.completion_tokens == 0
    assert neg_comp.missing_tokens == ("completion_tokens",)
    assert neg_comp.invalid_tokens == ("completion_tokens",)

    # Empty token count: kept as uncomputed UsageLine with missing_tokens
    empty_token = parse_line(
        "2026-10-20 07:00:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=R "
        "prompt_tokens= completion_tokens=50 reasoning_tokens=None"
    )
    assert empty_token is not None
    assert empty_token.prompt_tokens == 0 and empty_token.completion_tokens == 50
    assert empty_token.missing_tokens == ("prompt_tokens",)
    assert empty_token.invalid_tokens == ()

    # Non-integer / NaN tokens: kept as uncomputed/invalid UsageLine
    nan_prompt = parse_line(usage_line("m", "R", "nan", 10, None, None))
    assert nan_prompt is not None
    assert nan_prompt.prompt_tokens == 0 and nan_prompt.completion_tokens == 10
    assert nan_prompt.missing_tokens == ("prompt_tokens",)
    assert nan_prompt.invalid_tokens == ("prompt_tokens",)

    str_comp = parse_line(usage_line("m", "R", 10, "abc", None, None))
    assert str_comp is not None
    assert str_comp.missing_tokens == ("completion_tokens",)
    assert str_comp.invalid_tokens == ("completion_tokens",)

    float_prompt = parse_line(usage_line("m", "R", "1.5", 10, None, None))
    assert float_prompt is not None
    assert float_prompt.missing_tokens == ("prompt_tokens",)
    assert float_prompt.invalid_tokens == ("prompt_tokens",)

    # Completely corrupted line without model or scope returns None
    assert parse_line("2026-10-20 07:00:00 - app - INFO - llm_usage corrupted_data_no_model_or_scope") is None


def test_cost_distinguishes_missing_tokens_from_valid_zero():
    prices = {"m": Price(1.0, 2.0), "free": Price(0.0, 0.0)}

    # Missing tokens -> cost is None
    missing_prompt = UsageLine("m", "R", 0, 100, "none", None, None, missing_tokens=("prompt_tokens",))
    assert llm_cost_report.cost_report([missing_prompt], prices)["rows"][0]["cost_usd"] is None

    # Valid zero tokens -> cost is 0.0
    valid_zero = UsageLine("m", "R", 0, 0, "none", None, None, missing_tokens=())
    assert llm_cost_report.cost_report([valid_zero], prices)["rows"][0]["cost_usd"] == 0.0

    # Model priced at 0.0 -> valid 0 cost
    free_call = UsageLine("free", "R", 1000, 500, "none", None, None, missing_tokens=())
    assert llm_cost_report.cost_report([free_call], prices)["rows"][0]["cost_usd"] == 0.0


def test_offline_tool_cannot_detect_calls_absent_from_log(tmp_path):
    """Limitation note: offline log parsing only processes lines present in the file;
    unlogged calls produce no usage entries and cannot be detected."""
    empty_log = tmp_path / "empty.log"
    empty_log.write_text("", encoding="utf-8")
    report = cost_report(read_usage([empty_log]), PRICES)
    assert report["totals"]["calls"] == 0
    assert report["totals"]["cost_usd"] is None


def test_end_to_end_log_file_with_mixed_valid_and_corrupted_and_empty_tokens(tmp_path):
    """File -> parser -> cost_report: handles mixed valid, empty, negative, NaN tokens and unparseable lines."""
    log_content = "\n".join([
        # Valid call: 1000 prompt, 200 completion ($0.30/2.50) -> 0.0008 USD
        usage_line("gemini-x", "CompanionTurnOutput", 1000, 200, f"companion:{ITEM}", "2026-10-20T01:00:00Z"),
        # Empty prompt tokens: prompt_tokens= 
        "2026-10-20 07:00:00 - app - INFO - llm_usage provider=openai_compatible model=gemini-x "
        f"response_model=CompanionTurnOutput prompt_tokens= completion_tokens=100 reasoning_tokens=None scope=companion:{ITEM} at=2026-10-20T02:00:00Z",
        # Negative tokens: prompt_tokens=-50
        usage_line("gemini-x", "CompanionTurnOutput", -50, 100, f"companion:{ITEM}", "2026-10-20T03:00:00Z"),
        # NaN tokens: completion_tokens=nan
        usage_line("gemini-x", "CompanionTurnOutput", 500, "nan", f"companion:{ITEM}", "2026-10-20T04:00:00Z"),
        # Completely corrupted llm_usage line without identifiable model or scope
        "2026-10-20 07:00:00 - app - INFO - llm_usage corrupted_gibberish_without_model_or_scope",
        # Non-usage log line (ignored completely)
        "2026-10-20 07:00:00 - app - INFO - companion_trace phase=turn outcome=ok",
        "",
    ])
    log_path = tmp_path / "mixed.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    assert len(batch) == 4  # 4 classified lines
    assert batch.malformed_lines == 1  # 1 unclassified llm_usage line

    report = cost_report(batch, PRICES)
    totals = report["totals"]

    assert totals["calls"] == 4
    assert totals["calls_missing_tokens"] == 3
    assert totals["calls_invalid_tokens"] == 2  # negative and nan
    assert totals["malformed_llm_usage_lines"] == 1
    assert totals["uncomputed_calls"] == 4  # 3 incomplete calls + 1 malformed line
    assert totals["status"] == "partial"
    assert totals["cost_usd"] is None
    assert totals["cost_usd_computed"] == pytest.approx(0.0008)


def test_end_to_end_log_file_with_only_corrupted_lines(tmp_path):
    """File -> parser -> cost_report: file with only unparseable llm_usage lines is marked not_computed."""
    log_content = "\n".join([
        "2026-10-20 07:00:00 - app - INFO - llm_usage unparseable_line_1",
        "2026-10-20 07:00:00 - app - INFO - llm_usage unparseable_line_2",
        "",
    ])
    log_path = tmp_path / "corrupted_only.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    assert len(batch) == 0
    assert batch.malformed_lines == 2

    report = cost_report(batch, PRICES)
    totals = report["totals"]

    assert totals["calls"] == 0
    assert totals["malformed_llm_usage_lines"] == 2
    assert totals["uncomputed_calls"] == 2
    assert totals["status"] == "not_computed"
    assert totals["cost_usd"] is None
    assert totals["cost_usd_computed"] is None


def test_missing_model_with_wildcard_price_cannot_be_computed_in_json_and_csv(tmp_path):
    """Missing model cannot be priced even if wildcard * is given; wildcard works for valid named models."""
    log_content = "\n".join([
        # Call with missing model (has scope and valid tokens)
        "2026-10-20 07:00:00 - app - INFO - llm_usage provider=openai_compatible response_model=CompanionTurnOutput "
        f"prompt_tokens=1000 completion_tokens=200 reasoning_tokens=None scope=companion:{ITEM} at=2026-10-20T01:00:00Z",
        # Call with valid named model that relies on wildcard *
        "2026-10-20 07:00:00 - app - INFO - llm_usage provider=openai_compatible model=named-model response_model=CompanionTurnOutput "
        f"prompt_tokens=2000 completion_tokens=100 reasoning_tokens=None scope=companion:{ITEM} at=2026-10-20T02:00:00Z",
        "",
    ])
    log_path = tmp_path / "wildcard.log"
    log_path.write_text(log_content, encoding="utf-8")

    out_json, out_csv = tmp_path / "out.json", tmp_path / "out.csv"
    ret = llm_cost_report.main([
        "--usage-log", str(log_path),
        "--price", "*=0.50,2.00",
        "--json", str(out_json),
        "--csv", str(out_csv),
    ])
    assert ret == 0

    # JSON report check
    report = json.loads(out_json.read_text(encoding="utf-8"))
    totals = report["totals"]
    assert totals["calls"] == 2
    assert totals["uncomputed_calls"] == 1  # only unknown model is uncomputed
    assert totals["calls_missing_price"] == 1
    assert totals["calls_invalid_tokens"] == 1
    assert totals["models_without_price"] == ["unknown"]
    assert totals["status"] == "partial"
    assert totals["cost_usd"] is None
    # named-model is priced via wildcard: (2000 * 0.50 + 100 * 2.00) / 1_000_000 = 0.0012
    assert totals["cost_usd_computed"] == pytest.approx(0.0012)

    rows = report["rows"]
    assert len(rows) == 2
    row_unknown = next(r for r in rows if r["model"] == "unknown")
    assert row_unknown["status"] == "not_computed"
    assert row_unknown["cost_usd"] is None
    assert row_unknown["calls_missing_price"] == 1

    row_named = next(r for r in rows if r["model"] == "named-model")
    assert row_named["status"] == "complete"
    assert row_named["cost_usd"] == pytest.approx(0.0012)

    # CSV report check: verify consistency between JSON and CSV
    with out_csv.open(encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert len(csv_rows) == 2
    csv_unknown = next(r for r in csv_rows if r["model"] == "unknown")
    assert csv_unknown["status"] == "not_computed"
    assert csv_unknown["cost_usd"] == ""
    assert csv_unknown["calls_missing_price"] == "1"

    csv_named = next(r for r in csv_rows if r["model"] == "named-model")
    assert csv_named["status"] == "complete"
    assert float(csv_named["cost_usd"]) == pytest.approx(0.0012)


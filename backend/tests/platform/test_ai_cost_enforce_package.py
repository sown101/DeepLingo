"""M2.3c enforce package, offline: the figures the handover quotes, the input bound and its guard, the bound check in
accounting, the preflight refusals for a configuration that differs from the package, and the `package` command.
Nothing here connects to a database, a provider or the configuration the live run reads."""
import argparse
import json
from uuid import uuid4

import pytest

from scripts.platform import ai_cost_enforce_accounting as acc
from scripts.platform import ai_cost_enforce_package as package
from scripts.platform import ai_cost_enforce_runner as runner
from scripts.platform import smoke_ai_cost_enforce_run as cli
from scripts.platform.ai_cost_enforce_journal import Caps, Journal


def _args(**overrides):
    values = {"run_id": "m23c-package-check", "out": "unused", "expected_host": "db.example.test",
              "project_ref": "abcdefghijklmnopqrst", "model": package.MODEL, "price_version": package.PRICE_VERSION,
              "ai_base_url": package.BASE_URL, "max_requests": package.RUN_MAX_REQUESTS, "max_usd": package.RUN_MAX_USD}
    values.update(overrides)
    return argparse.Namespace(**values)


def _settings(**overrides):
    values = {"model": package.MODEL, "provider": package.PROVIDER, "priced_models": [package.MODEL],
              "price_version": package.PRICE_VERSION,
              "prices": {package.MODEL: {**package.reviewed_identity()["price"], "price_version": package.PRICE_VERSION}},
              "base_url": package.BASE_URL, "supabase_url": None}
    values.update(overrides)
    return values


def _failed(checks):
    return {c["check"] for c in checks if not c["ok"]}


# --- the figures ---------------------------------------------------------------------------------------------------

def test_the_historical_bound_makes_eight_intents_exceed_the_run_cap():
    historical = package.reservation_per_request(package.HISTORICAL_MAX_INPUT_TOKENS) * package.RUN_MAX_REQUESTS
    assert historical == pytest.approx(0.0968, abs=1e-9)
    assert historical > package.RUN_MAX_USD


def test_the_narrowed_bound_makes_eight_intents_fit_the_run_cap_with_the_figures_quoted():
    per_request = package.reservation_per_request()
    assert per_request == pytest.approx(0.0025768, abs=1e-9)
    total = per_request * package.RUN_MAX_REQUESTS
    assert total == pytest.approx(0.0206144, abs=1e-9)
    assert total <= package.RUN_MAX_USD


def test_verify_reports_every_rule_true_and_the_package_values():
    report = package.verify()
    assert all(report["rules"].values()), report["rules"]
    assert report["model"] == package.MODEL and report["price_version"] == package.PRICE_VERSION
    assert report["base_url"] == package.BASE_URL
    assert report["max_input_tokens"] == package.MAX_INPUT_TOKENS and report["intents"] == package.RUN_MAX_REQUESTS
    assert report["historical_bound_intent_total_usd"] == pytest.approx(0.0968, abs=1e-8)


def test_the_request_body_the_package_prices_is_the_one_the_runner_sends():
    assert runner.MAX_OUTPUT_TOKENS == package.REQUEST_MAX_TOKENS
    assert runner.messages() == package.messages() == [{"role": "user", "content": "hi"}]


def test_the_price_table_the_run_uses_parses_and_names_the_bound():
    from app.platform.llm.pricing import parse_price_table

    table = parse_price_table(package.price_table_json())
    bound = table[package.MODEL]
    assert bound.price.price_version == package.PRICE_VERSION
    assert bound.max_input_tokens == package.MAX_INPUT_TOKENS
    assert bound.max_output_tokens == package.MAX_OUTPUT_TOKENS


# --- the input bound and its guard ---------------------------------------------------------------------------------

def test_the_bound_guard_accepts_the_package_prompt():
    assert package.assert_prompt_within_bound() == package.MAX_INPUT_TOKENS


def test_the_bound_guard_refuses_a_prompt_that_cannot_fit(monkeypatch):
    monkeypatch.setattr(package, "PROMPT", "x" * 300)
    with pytest.raises(SystemExit, match="exceeds the package input bound"):
        package.assert_prompt_within_bound()


def test_the_runner_refuses_an_oversize_prompt_before_the_journal_or_the_ledger_is_touched(monkeypatch, tmp_path):
    monkeypatch.setattr(package, "PROMPT", "x" * 300)
    journal_path = tmp_path / "journal.jsonl"
    journal = Journal(journal_path, "m23c-oversize-check")
    case = runner.CASES[0]
    with pytest.raises(SystemExit, match="exceeds the package input bound"):
        runner.run_case(case, key=str(uuid4()), client=None, inner=None, journal=journal,
                        caps=Caps(max_requests=8, max_usd=0.05), ai_base_url=package.BASE_URL, model=package.MODEL,
                        prices={}, provider=package.PROVIDER)
    assert not journal_path.exists() or journal_path.read_text(encoding="utf-8") == ""


# --- the bound check in accounting ---------------------------------------------------------------------------------

def _one_settled_call(prompt, output, *, bound):
    """A run of one case with one settled call whose settle sent `prompt` and `output` tokens, priced with `bound`."""
    key, scope, cid = str(uuid4()), str(uuid4()), str(uuid4())
    total = prompt + output
    cost = (prompt * 0.30 + output * 2.50) / 1_000_000
    events = [
        {"event": "case_start", "case": "sufficient", "key": key, "seq": 1},
        {"event": "rpc_reserve_begin", "case": "sufficient", "key": key, "seq": 2, "rpc": "reserve_ai_budget", "p_id": cid,
         "p_scope_id": scope, "p_kind": "region_preparation", "p_provider": package.PROVIDER, "p_model": package.MODEL,
         "p_price_version": package.PRICE_VERSION, "p_amount_usd": "0.0025768", "p_work_key": key},
        {"event": "rpc_reserve_ok", "case": "sufficient", "key": key, "seq": 3, "id": cid, "scope_id": scope,
         "state": "reserved", "reserved_usd": 0.0025768},
        {"event": "provider_attempt", "case": "sufficient", "key": key, "seq": 4, "call_id": cid},
        {"event": "provider_answer", "case": "sufficient", "key": key, "seq": 5, "call_id": cid, "status": 200,
         "usage": {"prompt_tokens": prompt, "total_tokens": total}},
        {"event": "rpc_settle_begin", "case": "sufficient", "key": key, "seq": 6, "rpc": "settle_ai_budget", "p_id": cid,
         "p_actual_usd": str(cost), "p_http_status": "200", "p_prompt_tokens": str(prompt),
         "p_output_tokens": str(output), "p_total_tokens": str(total)},
        {"event": "rpc_settle_ok", "case": "sufficient", "key": key, "seq": 7, "id": cid, "state": "settled",
         "actual_usd": cost},
        {"event": "case_end", "case": "sufficient", "key": key, "seq": 8},
        {"event": "run_end", "stopped_run": None, "seq": 9},
    ]
    row = {"id": cid, "work_key": key, "scope_id": scope, "kind": "region_preparation", "provider": package.PROVIDER,
           "model": package.MODEL, "price_version": package.PRICE_VERSION, "state": "settled", "reserved_usd": 0.0025768,
           "charged_usd": cost, "actual_usd": cost, "late_actual_usd": None, "bound_violation": False,
           "settle_conflict": False, "prompt_tokens": prompt, "output_tokens": output, "total_tokens": total,
           "http_status": 200}
    manifest = {"cases": ["sufficient"], "case_keys": {"sufficient": key}, "price_version": package.PRICE_VERSION,
                "prices": {package.MODEL: {"input_usd_per_million": 0.30, "output_usd_per_million": 2.50,
                                           "price_version": package.PRICE_VERSION, "max_input_tokens": bound,
                                           "max_output_tokens": package.MAX_OUTPUT_TOKENS}}}
    return acc.account(manifest, events, [row])


def test_accounting_flags_a_prompt_longer_than_the_bound_the_run_was_priced_with():
    report = _one_settled_call(prompt=300, output=60, bound=256)
    codes = [i["code"] for i in report["issues"] if i["class"] == acc.DEFINITE]
    assert "input_bound_exceeded" in codes
    assert report["status"] == "failed" and report["exit_code"] == 5


def test_accounting_accepts_a_prompt_within_the_bound():
    report = _one_settled_call(prompt=200, output=60, bound=256)
    assert all(i["code"] != "input_bound_exceeded" for i in report["issues"])
    assert report["status"] == "completed"


# --- the CLI: preflight refusals and the package command ------------------------------------------------------------

def test_preflight_passes_when_settings_and_arguments_are_the_reviewed_package():
    checks = cli.preflight_checks(env={}, settings=_settings(), conn_info=None, args=_args())
    assert not _failed(checks) - {"connection and client configuration present"}


@pytest.mark.parametrize("overrides, failing", [
    ({"model": "some-other-model"}, "arguments are the reviewed package"),
    ({"price_version": "gemini-other"}, "arguments are the reviewed package"),
    ({"ai_base_url": "https://example.test/v1/"}, "arguments are the reviewed package"),
    ({"max_usd": 0.5}, "caps within the package ceilings"),
    ({"max_requests": 9}, "caps within the package ceilings"),
])
def test_preflight_refuses_arguments_that_differ_from_the_package(overrides, failing):
    checks = cli.preflight_checks(env={}, settings=_settings(), conn_info=None, args=_args(**overrides))
    assert failing in _failed(checks)


def test_preflight_refuses_a_configured_bound_that_is_the_historical_one():
    prices = {package.MODEL: {**package.reviewed_identity()["price"], "max_input_tokens": package.HISTORICAL_MAX_INPUT_TOKENS,
                              "price_version": package.PRICE_VERSION}}
    checks = cli.preflight_checks(env={}, settings=_settings(prices=prices), conn_info=None, args=_args())
    assert "unit prices and both bounds are the reviewed ones" in _failed(checks)


# --- the configuration read through the app's own settings object, not a dict helper -------------------------------

def _real_settings_facts(monkeypatch, *, prices_raw=None, provider=None):
    """Sets the app's settings object to a fake configuration and reads it through the CLI's own reader."""
    from app.platform.config import settings

    monkeypatch.setattr(settings, "AI_EXTRACTION_MODEL", package.MODEL)
    monkeypatch.setattr(settings, "AI_PROVIDER", provider or package.PROVIDER)
    monkeypatch.setattr(settings, "AI_BASE_URL", package.BASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "AI_COST_PRICES", package.price_table_json() if prices_raw is None else prices_raw)
    return cli._settings_facts()


def _priced(**changes):
    table = json.loads(package.price_table_json())
    table["models"][package.MODEL].update(changes)
    return json.dumps(table)


def test_the_real_settings_path_passes_the_reviewed_configuration(monkeypatch):
    facts = _real_settings_facts(monkeypatch)
    checks = cli.preflight_checks(env={}, settings=facts, conn_info=None, args=_args())
    assert "unit prices and both bounds are the reviewed ones" not in _failed(checks)
    assert "provider is the reviewed one" not in _failed(checks)


@pytest.mark.parametrize("changes, provider, failing", [
    ({"max_output_tokens": 1}, None, "unit prices and both bounds are the reviewed ones"),  # the output bound of one
    ({"max_input_tokens": 32000}, None, "unit prices and both bounds are the reviewed ones"),
    ({"input_usd_per_million": 0.9}, None, "unit prices and both bounds are the reviewed ones"),
    ({"output_usd_per_million": 9.0}, None, "unit prices and both bounds are the reviewed ones"),
    ({}, "openai", "provider is the reviewed one"),
])
def test_the_real_settings_path_refuses_any_price_bound_or_provider_that_differs(monkeypatch, changes, provider, failing):
    facts = _real_settings_facts(monkeypatch, prices_raw=_priced(**changes), provider=provider)
    checks = cli.preflight_checks(env={}, settings=facts, conn_info=None, args=_args())
    assert failing in _failed(checks)


def test_the_package_command_prints_the_price_table_the_process_environment_takes(capsys):
    assert cli.main(["package", "--price-table"]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed) == json.loads(package.price_table_json())
    assert json.loads(printed)["models"][package.MODEL]["max_input_tokens"] == package.MAX_INPUT_TOKENS


def test_the_package_command_prints_its_figures_and_exits_zero_without_connecting(capsys):
    assert cli.main(["package"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rules"] and all(report["rules"].values())
    assert report["model"] == package.MODEL

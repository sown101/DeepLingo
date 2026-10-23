"""M2.3c enforce runner, offline units: the four cases over a PostgREST-style simulator on the reference ledger; the journal's
order and fail-closed behaviour; the run's own caps; the run stopping at an unclear outcome; the accounting statuses; the
preflight checks; the project guard; and the run's refusals. The CLI and the real SDK/PostgREST clients are covered in
test_ai_cost_enforce_cli_wire.py.
"""
import dataclasses
from uuid import UUID, uuid4

import httpx
import openai
import pytest

from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetIdConflict,
    AIBudgetScopeLocked,
    Reservation,
    Settlement,
)
from scripts.platform import ai_cost_enforce_runner as runner
from scripts.platform import smoke_ai_cost_enforce_run as run_cli
from scripts.platform.ai_cost_enforce_journal import CapExceeded, Caps, Journal, JournalError
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger

_CODES = {AIBudgetExhausted: "DL101", AIBudgetIdConflict: "DL102", AIBudgetScopeLocked: "DL103"}


class _Coded(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class PostgrestSimulator:
    """A PostgREST-style client answered by the reference ledger: the cap and state rules are the reference ledger's."""

    def __init__(self):
        self.ledger = ReferenceLedger()

    def schema(self, name):
        assert name == "v3"
        return self

    def rpc(self, name, params):
        try:
            return _Result(self._dispatch(name, params))
        except tuple(_CODES) as exc:
            raise _Coded(_CODES[type(exc)]) from exc

    def _dispatch(self, name, params):
        if name == "ensure_ai_budget_scope":
            return {"id": str(self.ledger.ensure_scope(params["p_kind"], UUID(params["p_scope_key"]), params["p_cap_usd"]))}
        if name == "reserve_ai_budget":
            call = self.ledger.reserve(Reservation(
                id=UUID(params["p_id"]), scope_id=UUID(params["p_scope_id"]) if params["p_scope_id"] else None,
                kind=params["p_kind"], provider=params["p_provider"], model=params["p_model"],
                price_version=params["p_price_version"], amount_usd=params["p_amount_usd"],
                ttl_seconds=params["p_ttl_seconds"], work_key=UUID(params["p_work_key"]) if params["p_work_key"] else None))
            return self._row(call)
        if name == "settle_ai_budget":
            call = self.ledger.settle(UUID(params["p_id"]), Settlement(
                actual_usd=params["p_actual_usd"], http_status=params["p_http_status"],
                prompt_tokens=params["p_prompt_tokens"], output_tokens=params["p_output_tokens"],
                total_tokens=params["p_total_tokens"]))
            return self._row(call)
        raise AssertionError(f"unexpected RPC {name}")

    @staticmethod
    def _row(call):
        return {k: (str(v) if isinstance(v, UUID) else v) for k, v in dataclasses.asdict(call).items()}


def _keys():
    return {case.name: str(uuid4()) for case in runner.CASES}


def _run(tmp_path, *, cases=runner.CASES, client=None, caps=None, keys=None, host=None):
    host = host or rec.FakeHost(rec.completion())
    journal = Journal(tmp_path / "journal.jsonl", "m23c-offline-run")
    result = runner.run_cases(
        client=client or PostgrestSimulator(), inner=httpx.MockTransport(host), journal=journal,
        caps=caps or Caps(max_requests=8, max_usd=0.05), ai_base_url=rec.BASE_URL, ai_host=rec.HOST, model=rec.MODEL,
        prices={rec.MODEL: rec.BOUND}, provider="gemini", keys=keys or _keys(), cases=cases)
    return result, host, journal


def test_the_four_cases_behave_as_required_through_the_application_path(tmp_path):
    result, host, _ = _run(tmp_path)
    assert result["problems"] == [] and result["stopped_run"] is None
    by_name = {o["case"]: o for o in result["observed"]}
    assert by_name["sufficient"]["sent"] == 3 and by_name["sufficient"]["budget_stop"] is None
    assert by_name["insufficient"]["sent"] == 0 and by_name["insufficient"]["refusals"] == ["AIBudgetExhausted"]
    assert by_name["mid_run"]["sent"] == 1 and by_name["mid_run"]["budget_stop"] == "exhausted"
    assert by_name["ledger_failure"]["sent"] == 0 and by_name["ledger_failure"]["budget_stop"] == "unavailable"
    assert len(host.requests) == 4  # 3 + 0 + 1 + 0: nothing refused was attempted


def test_an_attempt_is_journaled_before_the_request_is_forwarded(tmp_path):
    _, _, journal = _run(tmp_path, cases=(runner.CASES[0], runner.CASES[1]))
    events = journal.read()
    sufficient = [e["event"] for e in events if e.get("case") == "sufficient"]
    assert sufficient[:4] == ["case_start", "intent", "provider_attempt", "provider_answer"]
    refused = [e["event"] for e in events if e.get("case") == "insufficient"]
    assert "provider_attempt" not in refused and "refused" in refused
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_a_journal_that_cannot_record_the_attempt_stops_the_request_and_reports_the_outcome_unknown(tmp_path, monkeypatch):
    host = rec.FakeHost(rec.completion())
    journal = Journal(tmp_path / "journal.jsonl", "m23c-offline-run")
    original = journal.write

    def failing_for_attempts(event, **fields):
        if event == "provider_attempt":
            raise JournalError("disk full")
        return original(event, **fields)

    monkeypatch.setattr(journal, "write", failing_for_attempts)
    result = runner.run_cases(
        client=PostgrestSimulator(), inner=httpx.MockTransport(host), journal=journal, caps=Caps(max_requests=8, max_usd=0.05),
        ai_base_url=rec.BASE_URL, ai_host=rec.HOST, model=rec.MODEL, prices={rec.MODEL: rec.BOUND}, provider="gemini",
        keys=_keys(), cases=(runner.CASES[0],))
    assert host.requests == []  # the provider never received the request
    observed = result["observed"][0]
    assert observed["unknown_outcome"] is not None and observed["sent"] == 0
    assert any("the outcome is not clear" in p for p in result["problems"])


def test_an_unclear_outcome_stops_the_whole_run_and_no_later_case_is_started(tmp_path):
    host = rec.FakeHost(rec.completion())
    host.answers = [ConnectionError("reset"), rec.completion()]  # the first attempt fails after it was attempted
    result, _, journal = _run(tmp_path, cases=(runner.CASES[0], runner.CASES[1]), host=host)
    assert result["stopped_run"] == "sufficient"
    assert not any(e.get("case") == "insufficient" for e in journal.read())  # the second case never started
    assert any("the run stopped at sufficient" in p for p in result["problems"])


def test_the_runs_own_request_cap_stops_the_case_and_is_reported(tmp_path):
    result, host, journal = _run(tmp_path, caps=Caps(max_requests=2, max_usd=0.05), cases=(runner.CASES[0],))
    assert len(host.requests) == 2 and result["observed"][0]["sent"] == 2
    assert sum(1 for e in journal.read() if e["event"] == "intent") == 2
    assert "request cap" in result["observed"][0]["harness_stop"]


def test_the_runs_own_usd_cap_refuses_the_request_that_would_exceed_it():
    caps = Caps(max_requests=10, max_usd=0.005)  # one worst-case request is 0.0028: a second would be 0.0056
    caps.admit(0.0028)
    with pytest.raises(CapExceeded, match="USD cap"):
        caps.admit(0.0028)
    assert caps.requests == 1


def test_a_journal_that_fails_writes_nothing_partial_and_raises(tmp_path):
    journal = Journal(tmp_path / "missing-dir" / "journal.jsonl", "m23c-offline-run")
    with pytest.raises(JournalError):
        journal.write("intent", case="x")
    assert journal.read() == []


def test_the_budget_stop_depends_on_a_positive_cost_not_on_a_fixed_token_count():
    prices = {rec.MODEL: rec.BOUND}
    case = next(c for c in runner.CASES if c.name == "mid_run")
    cap = runner.cap_for(case, prices, rec.MODEL)
    worst = runner.reservation_usd(rec.BOUND, {"model": rec.MODEL, "max_tokens": 1000, "messages": []})
    assert cap == pytest.approx(worst + runner.ONE_RESERVATION_MARGIN)


# --- accounting ----------------------------------------------------------------------------------------------------

def _events(case="c", attempts=1, answered=1, key="K", ended=True):
    out = [{"event": "case_start", "case": case, "key": key, "seq": 0},
           {"event": "intent", "case": case, "key": key, "seq": 1}]
    out += [{"event": "provider_attempt", "case": case, "key": key, "seq": 2 + i} for i in range(attempts)]
    out += [{"event": "provider_answer", "case": case, "key": key, "usage": {"total_tokens": 360}, "seq": 20 + i}
            for i in range(answered)]
    if ended:
        out.append({"event": "case_end", "case": case, "key": key, "seq": 99})
    return out


def _row(state="settled", actual=0.0006, **extra):
    row = {"id": "call", "work_key": "K", "state": state, "reserved_usd": 0.0028, "actual_usd": actual,
           "charged_usd": actual if actual is not None else 0.0028, "late_actual_usd": None, "bound_violation": False,
           "settle_conflict": False, "total_tokens": 360, "price_version": "v1"}
    row.update(extra)
    return row


def test_a_consistent_run_is_completed_with_known_totals():
    report = run_cli.account(_events(), [_row()], price_version="v1")
    assert report["status"] == "completed" and report["issues"] == []
    assert report["totals"]["actual_total_usd"] == 0.0006


def test_an_attempt_without_a_ledger_call_is_failed_not_completed():
    report = run_cli.account(_events(attempts=2, answered=2), [_row()], price_version="v1")
    assert report["status"] == "failed"
    assert any("2 provider attempts but 1 ledger calls" in i for i in report["issues"])


def test_an_unknown_cost_keeps_the_total_null_and_needs_reconciliation():
    report = run_cli.account(_events(), [_row(actual=None)], price_version="v1")
    assert report["status"] == "needs_reconciliation"
    assert report["totals"]["actual_total_usd"] is None and report["totals"]["charged_usd"] == 0.0028


def test_an_overrun_fails_a_conflict_needs_reconciliation_and_a_price_mismatch_fails():
    assert run_cli.account(_events(), [_row(bound_violation=True, actual=0.004)], price_version="v1")["status"] == "failed"
    assert run_cli.account(_events(), [_row(settle_conflict=True)], price_version="v1")["status"] == "needs_reconciliation"
    assert run_cli.account(_events(), [_row(price_version="other")], price_version="v1")["status"] == "failed"


def test_an_interrupted_case_is_named_and_needs_reconciliation():
    report = run_cli.account(_events(ended=False), [_row()], price_version="v1")
    assert report["interrupted_cases"] == ["c"] and report["status"] == "needs_reconciliation"


def test_a_ledger_row_under_an_unrecorded_key_is_an_issue():
    report = run_cli.account(_events(), [_row(work_key="stranger")], price_version="v1")
    assert any("under a key this run did not record" in i for i in report["issues"])


# --- preflight and the project guard -------------------------------------------------------------------------------

PROJECT = "sqlcckgdfxyrepqawahn"


def _args(**over):
    base = dict(run_id="m23c-dev-one", out="x", expected_host="h", project_ref=PROJECT, model="m", price_version="v1",
                ai_base_url="https://ai.example/v1", max_requests=7, max_usd=0.02, confirm_run_id="m23c-dev-one")
    base.update(over)
    return type("Args", (), base)


def _settings(**over):
    base = {"model": "m", "priced_models": ["m"], "price_version": "v1", "base_url": "https://ai.example/v1",
            "supabase_url": f"https://{PROJECT}.supabase.co"}
    base.update(over)
    return base


def _conn(**over):
    base = {"host": "h", "rpcs": list(run_cli.RPCS), "has_work_key": True, "open_intents": 0}
    base.update(over)
    return base


ENV = {run_cli.cleanup_cli.DSN_ENV: f"host=db.{PROJECT}.supabase.co dbname=postgres user=postgres"}


def _failed(checks):
    return [c["check"] for c in checks if not c["ok"]]


def test_a_clean_preflight_passes_every_check(monkeypatch):
    monkeypatch.setattr(run_cli, "same_project", lambda *a: None)
    checks = run_cli.preflight_checks(env=ENV, settings=_settings(), conn_info=_conn(), args=_args())
    assert _failed(checks) == []


@pytest.mark.parametrize("settings_over, conn_over, args_over, failed", [
    ({"model": "other"}, {}, {}, "model is the one the app uses"),
    ({"price_version": "v9"}, {}, {}, "price table names the model and version"),
    ({"base_url": "https://elsewhere/v1"}, {}, {}, "AI base URL is the one the package names"),
    ({}, {"open_intents": 2}, {}, "no open work intents on the project"),
    ({}, {"rpcs": ["reserve_ai_budget"]}, {}, "budget RPCs present"),
    ({}, {"host": "other-host"}, {}, "connected to the expected host"),
    ({}, {}, {"max_requests": 50}, "caps within the package ceilings"),
    ({}, {}, {"max_usd": 5.0}, "caps within the package ceilings"),
    ({}, {}, {"run_id": "bad id"}, "run id"),
])
def test_each_preflight_check_refuses_on_its_own_condition(monkeypatch, settings_over, conn_over, args_over, failed):
    monkeypatch.setattr(run_cli, "same_project", lambda *a: None)
    checks = run_cli.preflight_checks(env=ENV, settings=_settings(**settings_over), conn_info=_conn(**conn_over),
                                      args=_args(**args_over))
    assert failed in _failed(checks)


def test_the_project_guard_refuses_a_client_that_names_another_project_before_any_connection():
    with pytest.raises(SystemExit, match="PostgREST"):
        run_cli.guard_project(client_url="https://zzzzzzzzzzzzzzzzzzzz.supabase.co",
                              dsn=ENV[run_cli.cleanup_cli.DSN_ENV], project_ref=PROJECT, env_url=None)


def test_the_project_guard_refuses_an_environment_url_that_differs_from_the_client_url():
    with pytest.raises(SystemExit, match="differs from the SUPABASE_URL"):
        run_cli.guard_project(client_url=f"https://{PROJECT}.supabase.co", dsn=ENV[run_cli.cleanup_cli.DSN_ENV],
                              project_ref=PROJECT, env_url="https://other.supabase.co")


def test_the_run_refuses_without_the_matching_confirmation(tmp_path):
    with pytest.raises(SystemExit, match="must equal --run-id"):
        run_cli.main(["run", "--run-id", "m23c-dev-one", "--confirm-run-id", "m23c-dev-two", "--out", str(tmp_path),
                      "--expected-host", "h", "--project-ref", PROJECT, "--model", "m", "--price-version", "v1",
                      "--ai-base-url", "https://ai.example/v1", "--max-requests", "7", "--max-usd", "0.02"])


def test_the_run_directory_must_be_outside_the_repository():
    with pytest.raises(SystemExit, match="outside the repository"):
        run_cli._run_dir(str(run_cli.cleanup_cli.REPO_ROOT / "scratch"), "m23c-dev-one")


def test_a_case_without_a_saved_key_is_never_run(tmp_path):
    with pytest.raises(SystemExit, match="no key was saved"):
        _run(tmp_path, keys={"sufficient": str(uuid4())})

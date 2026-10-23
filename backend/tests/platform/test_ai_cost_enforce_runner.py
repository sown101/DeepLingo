"""M2.3c enforce runner, offline: the four cases run through the app's recording client (enforce mode), the OpenAI SDK and
the application's ledger adapter, with the ledger behind a PostgREST-style client. The client simulator sits on the
in-memory reference ledger, so the cap and state rules are the reference ledger's (as in test_ai_cost_ledger.py). The
journal, the run's own caps, the accounting and the preflight are tested here too. The same runner runs on real RPCs in
tests/integration/test_ai_cost_enforce_runner_pg.py.
"""
import dataclasses
import json
from uuid import UUID

import httpx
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
    """A PostgREST-style client: `schema("v3").rpc(name, params).execute().data`, answered by the reference ledger."""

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
            sid = self.ledger.ensure_scope(params["p_kind"], UUID(params["p_scope_key"]), params["p_cap_usd"])
            return {"id": str(sid)}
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


def _run(tmp_path, *, cases=runner.CASES, client=None, caps=None):
    host = rec.FakeHost(rec.completion())
    journal = Journal(tmp_path / "journal.jsonl", "m23c-offline-run")
    result = runner.run_cases(
        client=client or PostgrestSimulator(), inner=httpx.MockTransport(host), journal=journal,
        caps=caps or Caps(max_requests=8, max_usd=0.05), ai_base_url=rec.BASE_URL, ai_host=rec.HOST, model=rec.MODEL,
        prices={rec.MODEL: rec.BOUND}, provider="gemini", cases=cases)
    return result, host, journal


def test_the_four_cases_behave_as_required_through_the_application_path(tmp_path):
    result, host, journal = _run(tmp_path)
    assert result["problems"] == []
    by_name = {o["case"]: o for o in result["observed"]}
    assert by_name["sufficient"]["sent"] == 3 and by_name["sufficient"]["budget_stop"] is None
    assert by_name["insufficient"]["sent"] == 0 and by_name["insufficient"]["refusals"] == ["AIBudgetExhausted"]
    assert by_name["mid_run"]["sent"] == 1 and by_name["mid_run"]["budget_stop"] == "exhausted"
    assert by_name["ledger_failure"]["sent"] == 0 and by_name["ledger_failure"]["budget_stop"] == "unavailable"
    assert len(host.requests) == 4  # 3 + 0 + 1 + 0: nothing refused was sent
    assert len(result["keys"]["region_ids"]) == 3 and len(result["keys"]["video_ids"]) == 1


def test_a_send_is_journaled_before_it_leaves_and_a_refusal_has_no_send(tmp_path):
    _, _, journal = _run(tmp_path, cases=(runner.CASES[0], runner.CASES[1]))
    events = journal.read()
    sufficient = [e["event"] for e in events if e.get("case") == "sufficient"]
    assert sufficient[:3] == ["intent", "provider_send", "provider_answer"]  # the send is recorded before its answer
    refused = [e["event"] for e in events if e.get("case") == "insufficient"]
    assert "provider_send" not in refused and "refused" in refused  # refused before anything left the process
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_a_journal_that_cannot_be_written_stops_the_send_and_the_outcome_is_reported_unknown(tmp_path, monkeypatch):
    host = rec.FakeHost(rec.completion())
    journal = Journal(tmp_path / "journal.jsonl", "m23c-offline-run")
    original = journal.write

    def failing_for_sends(event, **fields):
        if event == "provider_send":
            raise JournalError("disk full")
        return original(event, **fields)

    monkeypatch.setattr(journal, "write", failing_for_sends)
    result = runner.run_cases(
        client=PostgrestSimulator(), inner=httpx.MockTransport(host), journal=journal, caps=Caps(max_requests=8, max_usd=0.05),
        ai_base_url=rec.BASE_URL, ai_host=rec.HOST, model=rec.MODEL, prices={rec.MODEL: rec.BOUND}, provider="gemini",
        cases=(runner.CASES[0],))
    assert host.requests == []  # the provider never received the request
    observed = result["observed"][0]
    assert observed["stopped_unknown"] is True and observed["sent"] == 0
    assert any("outcome is unknown" in p for p in result["problems"])


def test_the_runs_own_request_cap_stops_before_the_first_request_past_it(tmp_path):
    result, host, journal = _run(tmp_path, caps=Caps(max_requests=2, max_usd=0.05),
                                 cases=(runner.CASES[0],))
    assert len(host.requests) == 2  # the third was stopped by the harness, before its intent was journaled
    assert sum(1 for e in journal.read() if e["event"] == "intent") == 2
    assert result["observed"][0]["sent"] == 2
    assert "request cap" in result["observed"][0]["harness_stop"]
    assert any("the run's own cap stopped the case" in p for p in result["problems"])


def test_the_runs_own_usd_cap_stops_before_the_request_that_would_exceed_it():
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


# --- accounting: the journal and the ledger rows, reported apart from the verdict -----------------------------------

def _events(case="c", sends=1, answered=1, key="K"):
    out = [{"event": "intent", "case": case, "key": key, "seq": 1}]
    out += [{"event": "provider_send", "case": case, "key": key, "seq": 2 + i} for i in range(sends)]
    out += [{"event": "provider_answer", "case": case, "key": key, "usage": {"total_tokens": 360}, "seq": 20 + i}
            for i in range(answered)]
    out.append({"event": "case_end", "case": case, "key": key, "seq": 99})
    return out


def _row(state="settled", actual=0.0006, charged=None, **extra):
    row = {"id": "call", "work_key": "K", "state": state, "reserved_usd": 0.0028, "actual_usd": actual,
           "charged_usd": charged if charged is not None else (actual if actual is not None else 0.0028),
           "late_actual_usd": None, "bound_violation": False, "settle_conflict": False, "total_tokens": 360,
           "price_version": "v1"}
    row.update(extra)
    return row


def test_a_consistent_run_has_no_accounting_issues():
    report = run_cli.account(_events(), [_row()], price_version="v1")
    assert report["issues"] == []
    assert report["by_case"]["c"]["provider_sends"] == report["by_case"]["c"]["calls"] == 1


def test_a_send_without_a_ledger_call_is_an_accounting_issue():
    report = run_cli.account(_events(sends=2, answered=2), [_row()], price_version="v1")
    assert any("2 provider sends but 1 ledger calls" in i for i in report["issues"])


def test_unknown_cost_overrun_conflict_and_price_are_reported_not_folded_into_a_pass():
    rows = [_row(actual=None), _row(bound_violation=True, actual=0.004), _row(settle_conflict=True),
            _row(price_version="other")]
    report = run_cli.account(_events(sends=4, answered=4), rows, price_version="v1")
    bucket = report["by_case"]["c"]
    assert bucket["unknown_cost_calls"] == 1 and bucket["overruns"] == 1 and bucket["settle_conflicts"] == 1
    assert any("priced with 'other'" in i for i in report["issues"])
    assert None in [r["actual_usd"] for r in rows]  # the null stayed null: never turned into zero


def test_a_ledger_row_under_an_unrecorded_key_is_an_issue():
    report = run_cli.account(_events(), [_row(work_key="stranger")], price_version="v1")
    assert any("under a key this run did not record" in i for i in report["issues"])


# --- preflight: refusals name the check that failed; nothing is run ------------------------------------------------

def _args(**over):
    base = dict(run_id="m23c-dev-one", out="x", expected_host="h", project_ref="ref", model="m", price_version="v1",
                ai_base_url="https://ai.example/v1", max_requests=7, max_usd=0.02, confirm_run_id="m23c-dev-one")
    base.update(over)
    return type("Args", (), base)


def _settings(**over):
    base = {"model": "m", "priced_models": ["m"], "price_version": "v1", "base_url": "https://ai.example/v1"}
    base.update(over)
    return base


def _conn(**over):
    base = {"host": "h", "rpcs": list(run_cli.RPCS), "has_work_key": True, "open_intents": 0}
    base.update(over)
    return base


ENV = {run_cli.cleanup_cli.URL_ENV: "https://ref.supabase.co", run_cli.cleanup_cli.DSN_ENV: "host=db.ref.supabase.co"}


def _failed(checks):
    return [c["check"] for c in checks if not c["ok"]]


def test_a_clean_preflight_passes_every_check(monkeypatch):
    monkeypatch.setattr(run_cli, "same_project", lambda *a: None)
    checks = run_cli.preflight_checks(env=ENV, settings=_settings(), rows=None, conn_info=_conn(), args=_args())
    assert _failed(checks) == []


@pytest.mark.parametrize("override, failed", [
    ({"settings": _settings(model="other")}, "model is the one the app uses"),
    ({"settings": _settings(price_version="v9")}, "price table names the model and version"),
    ({"settings": _settings(base_url="https://elsewhere/v1")}, "AI base URL is the one the package names"),
    ({"conn": _conn(open_intents=2)}, "no open work intents on the project"),
    ({"conn": _conn(rpcs=["reserve_ai_budget"])}, "budget RPCs present"),
    ({"conn": _conn(host="other-host")}, "connected to the expected host"),
    ({"args": _args(max_requests=50)}, "caps within the package ceilings"),
    ({"args": _args(max_usd=5.0)}, "caps within the package ceilings"),
    ({"args": _args(run_id="bad id")}, "run id"),
])
def test_each_preflight_check_refuses_on_its_own_condition(monkeypatch, override, failed):
    monkeypatch.setattr(run_cli, "same_project", lambda *a: None)
    kwargs = dict(env=ENV, settings=_settings(), rows=None, conn_info=_conn(), args=_args())
    kwargs.update({("conn_info" if key == "conn" else key): value for key, value in override.items()})
    assert failed in _failed(run_cli.preflight_checks(**kwargs))


def test_a_project_mismatch_stops_the_preflight_before_any_database_check(monkeypatch):
    def refuse(url, dsn, ref):
        raise SystemExit("the PostgREST URL is for project 'x', expected 'ref'")

    monkeypatch.setattr(run_cli, "same_project", refuse)
    checks = run_cli.preflight_checks(env=ENV, settings=_settings(), rows=None, conn_info=_conn(), args=_args())
    assert _failed(checks) == ["both channels name the project"]
    assert not any(c["check"] == "budget RPCs present" for c in checks)


def test_the_run_refuses_without_the_matching_confirmation(tmp_path):
    with pytest.raises(SystemExit, match="must equal --run-id"):
        run_cli.main(["run", "--run-id", "m23c-dev-one", "--confirm-run-id", "m23c-dev-two", "--out", str(tmp_path),
                      "--expected-host", "h", "--project-ref", "ref", "--model", "m", "--price-version", "v1",
                      "--ai-base-url", "https://ai.example/v1", "--max-requests", "7", "--max-usd", "0.02"])


def test_the_run_directory_must_be_outside_the_repository():
    with pytest.raises(SystemExit, match="outside the repository"):
        run_cli._run_dir(str(run_cli.cleanup_cli.REPO_ROOT / "scratch"), "m23c-dev-one")

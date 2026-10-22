"""M2.3c enforce runner, offline: the four cases run through the application's own `SupabaseAICostLedger` and
`BudgetedTransport`, with the ledger behind a PostgREST-style client. The client simulator sits on the in-memory reference
ledger (the cap rule and the state rules are the reference ledger's, as in test_ai_cost_ledger.py). The same runner runs
against the real RPCs on PostgreSQL in tests/integration/test_ai_cost_enforce_runner_pg.py.
"""
import dataclasses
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
    """A PostgREST-style client: `schema("v3").rpc(name, params).execute().data`, answered by the reference ledger. A
    refusal leaves as an error with the code the database would send, so the application maps it the same way."""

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


def _host():
    host = rec.FakeHost(rec.completion())
    return host, httpx.MockTransport(host)


def _run(cases=runner.CASES, client=None):
    host, inner = _host()
    result = runner.run_cases(client=client or PostgrestSimulator(), inner=inner, ai_host=rec.HOST, model=rec.MODEL,
                              prices={rec.MODEL: rec.BOUND}, provider="gemini", cases=cases)
    return result, host


def test_the_four_cases_behave_as_required_through_the_application_ledger_path():
    result, host = _run()
    assert result["problems"] == []
    by_name = {o["case"]: o for o in result["observed"]}
    assert by_name["sufficient"]["sent"] == 3 and by_name["sufficient"]["budget_stop"] is None
    assert by_name["insufficient"]["sent"] == 0 and by_name["insufficient"]["refusals"] == ["AIBudgetExhausted"]
    assert by_name["mid_run"]["sent"] == 1 and by_name["mid_run"]["budget_stop"] == "exhausted"
    assert by_name["ledger_failure"]["sent"] == 0 and by_name["ledger_failure"]["budget_stop"] == "unavailable"
    assert len(host.requests) == 4  # 3 + 0 + 1 + 0: nothing refused was sent
    assert len(result["keys"]["region_ids"]) == 3 and len(result["keys"]["video_ids"]) == 1


def test_a_sufficient_case_reserves_before_each_send_and_settles_after_it():
    client = PostgrestSimulator()
    result, host = _run(cases=(runner.CASES[0],), client=client)
    assert result["problems"] == []
    rpcs = result["observed"][0]["rpcs"]
    assert rpcs.count("reserve_ai_budget") == 3 and rpcs.count("settle_ai_budget") == 3
    assert rpcs.index("reserve_ai_budget") < rpcs.index("settle_ai_budget")
    calls = list(client.ledger.calls.values())
    assert len(calls) == 3 and all(c["state"] == "settled" for c in calls)


def test_the_ledger_failure_case_sends_nothing_and_reports_the_task_as_unavailable():
    result, host = _run(cases=(runner.CASES[3],))
    observed = result["observed"][0]
    assert observed["sent"] == 0 and observed["budget_stop"] == "unavailable"
    assert observed["rpcs"].count("reserve_ai_budget") == 3  # the three attempts, then a release that is also unknown
    assert host.requests == []


def test_a_wrong_expectation_is_reported_not_passed():
    wrong = runner.Case("sufficient", "region_preparation", 0.001, 3, 3, None, ())  # the cap is too small for it
    result, host = _run(cases=(wrong,))
    assert result["problems"] and any("sent 0 requests, expected 3" in p for p in result["problems"])


def test_a_request_sent_without_a_reservation_is_reported():
    observed = {"case": "sufficient", "sent": 1, "refusals": [], "budget_stop": None, "rpcs": []}
    case = runner.Case("sufficient", "region_preparation", 0.10, 1, 1, None, ())
    assert runner.verdict(case, observed) == ["sufficient: a request was sent without a reservation"]

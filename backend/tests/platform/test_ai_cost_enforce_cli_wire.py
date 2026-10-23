"""M2.3c enforce run through the CLI's own `run_package`, with the application's real clients: the Supabase PostgREST client
and the OpenAI SDK over the app's recording client, both built by the production factories. Only the two HTTP boundaries
are fakes, and they are the ones the PostgREST contract test already replaces (`wired`, `Wire`, `error`). Reused, not
copied: that fixture and its scripted replies are imported from `test_ai_cost_enforce_postgrest_contract`.

What these tests do not prove: that PostgREST or the provider accepts these calls over the network. They prove the
application path, the CLI's order of steps, the journal, the caps, the manifest and the accounting, given the replies.
"""
import argparse
import json
from uuid import uuid4

import httpx
import pytest

from app.platform import supabase as platform_supabase
from app.platform.llm.pricing import parse_price_table
from scripts.platform import ai_cost_enforce_runner as runner
from scripts.platform import ai_cost_enforce_accounting as acc
from scripts.platform import smoke_ai_cost_enforce_run as cli
from scripts.platform.ai_cost_enforce_journal import Caps, Journal
# The PostgREST contract test is the wiring this file reuses. It is a required integration dependency: it must be
# committed with this file. It is imported directly; a missing file is an error, never a skip.
from tests.platform import test_ai_cost_enforce_postgrest_contract as contract
from tests.platform.test_ai_cost_enforce_postgrest_contract import AI_HOST, MODEL, PRICES, Wire, error, wired  # noqa: F401

PROJECT = "sqlcckgdfxyrepqawahn"
CLIENT_URL = f"https://{PROJECT}.supabase.co"
DSN = f"host=db.{PROJECT}.supabase.co port=5432 dbname=postgres user=postgres"
BASE = f"https://{AI_HOST}/v1"
RPCS = cli.RPCS


@pytest.fixture
def project_wire(monkeypatch, request):
    """The contract's wired clients, with the database host named like the project (the project check reads it)."""
    monkeypatch.setattr(contract, "DB_HOST", f"{PROJECT}.supabase.co")
    monkeypatch.setattr(contract.settings, "AI_BASE_URL", BASE)
    monkeypatch.setattr(contract.settings, "AI_EXTRACTION_MODEL", MODEL)
    monkeypatch.setattr(contract.settings, "AI_API_KEY", "offline-ai-key")
    monkeypatch.setattr(contract.settings, "GEMINI_API_KEY", "")
    return request.getfixturevalue("wired")


def _args(tmp_path, run_id="m23c-offline-run", **over):
    base = dict(run_id=run_id, out=str(tmp_path / "runs"), expected_host="db-host", project_ref=PROJECT, model=MODEL,
                price_version="offline-contract-v1", ai_base_url=BASE, max_requests=8, max_usd=0.05,
                confirm_run_id=run_id)
    base.update(over)
    return argparse.Namespace(**base)


# The synthetic identity this file runs under (the contract's own model and price table). It stands in for the package's
# reviewed identity, which the run's default check uses; a production run never passes it.
_CONTRACT_BOUND = parse_price_table(PRICES)[MODEL]
_CONTRACT_PRICE = {"input_usd_per_million": _CONTRACT_BOUND.price.input_usd_per_million,
                   "output_usd_per_million": _CONTRACT_BOUND.price.output_usd_per_million,
                   "max_input_tokens": _CONTRACT_BOUND.max_input_tokens,
                   "max_output_tokens": _CONTRACT_BOUND.max_output_tokens}
REVIEWED = {"model": MODEL, "provider": "gemini", "price_version": "offline-contract-v1", "base_url": BASE,
            "price": _CONTRACT_PRICE}


def _settings(**over):
    base = {"model": MODEL, "provider": "gemini", "priced_models": [MODEL], "price_version": "offline-contract-v1",
            "prices": {MODEL: {**_CONTRACT_PRICE, "price_version": "offline-contract-v1"}}, "base_url": BASE,
            "supabase_url": CLIENT_URL}
    base.update(over)
    return base


def _run(wire, tmp_path, monkeypatch, *, args=None, settings=None, env=None, transport=None, connect_calls=None,
         **kw):
    connect_calls = [] if connect_calls is None else connect_calls

    class _Conn:
        def rollback(self):
            pass

        def close(self):
            pass

    def connect(expected_host, project_ref):
        connect_calls.append(expected_host)
        return _Conn()

    args = args or _args(tmp_path)
    env = {cli.cleanup_cli.DSN_ENV: DSN} if env is None else env
    return cli.run_package(
        args, settings=settings or _settings(), env=env,
        conn_info_of=lambda dsn: {"host": "db-host", "rpcs": list(RPCS), "has_work_key": True, "open_intents": 0},
        connect=connect, snapshot_of=lambda conn: {"scopes": {}}, client=platform_supabase.supabase_service,
        transport=transport or httpx.HTTPTransport(), api_key="offline-ai-key",
        prices=parse_price_table(PRICES), provider="gemini", reviewed=kw.pop("reviewed", REVIEWED), **kw)


def _journal(manifest):
    return Journal(__import__("pathlib").Path(manifest["journal"]), manifest["run_id"]).read()


def _accepted_reserve(wire, accepted):
    def reply(payload):
        accepted.append(payload)
        return wire.row(payload)

    wire.expect("reserve_ai_budget", reply)


def _rows(wire, accepted):
    """The ledger's rows as the database would hold them: accepted reserves, settled with what the settle recorded."""
    rows = {}
    for payload in accepted:
        rows[payload["p_id"]] = {**wire.row(payload), "work_key": payload["p_work_key"], "total_tokens": None,
                                 "prompt_tokens": None, "output_tokens": None,
                                 "price_version": payload["p_price_version"], "model": payload["p_model"],
                                 "provider": payload["p_provider"], "kind": payload["p_kind"], "http_status": None}
    for name, payload in wire.events:
        if name == "settle_ai_budget" and payload["p_id"] in rows:
            rows[payload["p_id"]].update(wire.row(payload, state="settled"), total_tokens=payload["p_total_tokens"],
                                         prompt_tokens=payload["p_prompt_tokens"], output_tokens=payload["p_output_tokens"],
                                         http_status=payload["p_http_status"])
    return list(rows.values())


def _script_full_run(wire, accepted):
    wire.ensure()  # sufficient: ensure once, then reserve/settle for each of three requests
    for _ in range(3):
        _accepted_reserve(wire, accepted)
        wire.settle()
    wire.ensure()  # insufficient: the first reserve is refused by the ledger, nothing is attempted
    wire.expect("reserve_ai_budget", error("DL101"))
    wire.ensure()  # mid_run: one request settles; the second reserve is refused; the third makes no ledger call
    _accepted_reserve(wire, accepted)
    wire.settle()
    wire.expect("reserve_ai_budget", error("DL101"))
    wire.ensure()  # ledger_failure: reserve and release are injected to fail at the client; only the ensure reaches HTTP


def test_the_run_through_the_real_clients_completes_and_reconciles(project_wire, tmp_path, monkeypatch):
    wire, _client = project_wire
    accepted = []
    _script_full_run(wire, accepted)
    manifest_path = tmp_path / "runs" / "m23c-offline-run" / "manifest.json"
    seen_before_first_rpc = []
    first = wire.script[0]

    def ensure_checks_the_identity(payload):
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        seen_before_first_rpc.append((saved["state"], bool(saved["keys"]["region_ids"]), len(saved["case_keys"])))
        return {"id": wire.scope_id}

    wire.script[0] = (first[0], ensure_checks_the_identity)
    manifest = _run(wire, tmp_path, monkeypatch)
    # The keys were saved before the first database call; the read-only snapshot may come first.
    assert seen_before_first_rpc == [("snapshot_taken", True, 4)]
    assert manifest["state"] == "ran" and manifest["verdict"]["problems"] == []
    assert not wire.script  # every scripted reply was used: the run did exactly what the cases require
    rows = _rows(wire, accepted)
    accounting = acc.account(manifest, _journal(manifest), rows)
    # The ledger_failure case injects its reserve failure at the client, so whether the reserve reached the database is
    # not known: the run needs reconciliation, and that is the only open item.
    assert accounting["status"] == "needs_reconciliation" and accounting["exit_code"] == 3
    assert sorted((i["code"], i["case"]) for i in accounting["issues"]) == [
        ("release_outcome_unknown", "ledger_failure"), ("reserve_failed_unknown", "ledger_failure")]
    assert accounting["totals"]["calls"] == 4
    assert accounting["totals"]["actual_total_usd"] == pytest.approx(4 * contract.ACTUAL)


def test_a_project_mismatch_is_refused_before_any_connection_and_nothing_is_written(tmp_path, monkeypatch):
    connected = []
    with pytest.raises(SystemExit, match="SUPABASE_URL|PostgREST|DSN|client"):
        _run(None, tmp_path, monkeypatch, settings=_settings(supabase_url="https://zzzzzzzzzzzzzzzzzzzz.supabase.co"),
             connect_calls=connected)
    assert connected == []  # no connection was made
    assert not (tmp_path / "runs" / "m23c-offline-run" / "manifest.json").exists()  # no identity, no creation


def test_a_provider_error_is_an_unknown_outcome_and_no_later_case_starts(project_wire, tmp_path, monkeypatch):
    wire, _client = project_wire
    wire.ensure()
    accepted = []
    _accepted_reserve(wire, accepted)
    wire.settle()  # the settle is recorded with the cost unknown: no usage in the answer
    monkeypatch.setattr(wire, "ai", lambda request: httpx.Response(500, json={"error": "upstream"}))
    manifest = _run(wire, tmp_path, monkeypatch)
    events = _journal(manifest)
    assert [e["event"] for e in events if e.get("case") == "sufficient"][-2:] == ["unknown_outcome", "case_end"]
    assert not any(e.get("case") != "sufficient" for e in events if e["event"] in ("case_start", "intent", "provider_attempt"))
    assert manifest["verdict"]["stopped_run"] == "sufficient"
    assert any("the run stopped at sufficient" in p for p in manifest["verdict"]["problems"])
    accounting = acc.account(manifest, events, _rows(wire, accepted))
    assert accounting["status"] == "needs_reconciliation"
    assert accounting["totals"]["actual_total_usd"] is None  # the unknown cost stays null, never zero
    assert accounting["totals"]["charged_confirmed_usd"] > 0  # charged its reservation, as the ledger charges an unknown cost


def test_an_interrupted_run_keeps_its_identity_and_reconciles_as_needing_reconciliation(project_wire, tmp_path, monkeypatch):
    wire, _client = project_wire
    wire.ensure()
    accepted = []
    _accepted_reserve(wire, accepted)
    monkeypatch.setattr(wire, "ai", lambda request: (_ for _ in ()).throw(KeyboardInterrupt()))  # the process stops here
    with pytest.raises(KeyboardInterrupt):
        _run(wire, tmp_path, monkeypatch)
    manifest = json.loads((tmp_path / "runs" / "m23c-offline-run" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["state"] == "interrupted" and manifest["interrupted_by"] == "KeyboardInterrupt"
    assert len(manifest["keys"]["region_ids"]) == 3 and len(manifest["keys"]["video_ids"]) == 1  # recoverable identity
    accounting = acc.account(manifest, _journal(manifest), _rows(wire, accepted))
    assert accounting["case_states"]["sufficient"] == "interrupted"
    assert accounting["status"] == "interrupted" and accounting["exit_code"] == 3
    with pytest.raises(SystemExit, match="already used"):  # a rerun of the same run ID is refused, not repeated
        _run(wire, tmp_path, monkeypatch)


def test_a_very_small_answer_is_accounted_for_call_by_call(project_wire, tmp_path, monkeypatch):
    wire, _client = project_wire
    wire.usage = {"prompt_tokens": 1, "completion_tokens": 0, "total_tokens": 1}
    accepted = []
    _script_full_run(wire, accepted)
    manifest = _run(wire, tmp_path, monkeypatch)
    accounting = acc.account(manifest, _journal(manifest), _rows(wire, accepted))
    assert accounting["status"] == "needs_reconciliation"  # only the ledger_failure reserve is unknown, as above
    assert sorted({i["code"] for i in accounting["issues"]}) == ["release_outcome_unknown", "reserve_failed_unknown"]
    assert accounting["totals"]["actual_total_usd"] == pytest.approx(4 * 1 * 0.30 / 1_000_000)  # one token priced


def test_an_http_failure_on_reserve_is_unavailable_and_nothing_is_attempted(project_wire, tmp_path):
    wire, _client = project_wire
    wire.ensure()
    for _ in range(3):  # the reserve never answers with a definite reply: three attempts, then a release that also fails
        wire.expect("reserve_ai_budget", httpx.Response(503, json={"message": "unavailable"}))
    wire.expect("release_ai_budget", httpx.Response(503, json={"message": "unavailable"}))
    case = runner.Case("http_failure", "region_preparation", 0.10, 1, 0, "unavailable", ("AIBudgetUnavailable",))
    journal = Journal(tmp_path / "http.jsonl", "m23c-offline-run")
    result = runner.run_cases(client=platform_supabase.supabase_service, inner=httpx.HTTPTransport(),
                              journal=journal, caps=Caps(max_requests=8, max_usd=0.05), ai_base_url=BASE, ai_host=AI_HOST,
                              model=MODEL, prices=parse_price_table(PRICES), provider="gemini",
                              keys={"http_failure": str(uuid4())}, api_key="offline-ai-key", cases=(case,))
    assert result["problems"] == []
    assert result["observed"][0]["sent"] == 0 and not wire.script


def test_the_budget_stop_depends_on_a_positive_cost_not_on_a_fixed_token_count():
    case = next(c for c in runner.CASES if c.name == "mid_run")
    body = {"model": MODEL, "max_tokens": 1000, "messages": []}
    cap = runner.cap_for(case, parse_price_table(PRICES), MODEL)
    worst = runner.reservation_usd(parse_price_table(PRICES)[MODEL], body)
    assert cap == pytest.approx(worst + runner.ONE_RESERVATION_MARGIN)  # one reservation fits; a second cannot, once any cost is positive

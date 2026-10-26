"""Enforce's production client wiring, with only the HTTP boundaries replaced.

The application Supabase client, PostgREST serialization/error parser, ledger adapter,
OpenAI client factory and budget transport all run. Scripted RPC replies describe
protocol outcomes; they do not emulate SQL or prove database locking/cap arithmetic.
No credentials, network, model or database are used.
"""
from collections import deque
import json
from uuid import uuid4

import httpx
import openai
import pytest

from app.platform import supabase as platform_supabase
from app.platform.config import settings
from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
)
from app.platform.llm.openai_compatible import create_openai_compatible_client


MODEL = "contract-model"
AI_HOST = "enforce-ai.example.test"
DB_HOST = "enforce-db.example.test"
TEST_KEY = "offline-contract-key"
RESERVED = 0.0028
ACTUAL = 0.00062  # (400 input * 0.30 + (600 total - 400 input) * 2.50) / 1e6
PRICES = json.dumps({
    "price_version": "offline-contract-v1",
    "models": {MODEL: {"input_usd_per_million": 0.30, "output_usd_per_million": 2.50,
                       "max_input_tokens": 1000, "max_output_tokens": 1000}},
})


class Wire:
    """Strict ordered RPC replies, observed outgoing payloads and a fake AI response."""

    def __init__(self):
        self.script = deque()
        self.events = []
        self.reservations = {}
        self.scope_id = str(uuid4())
        self.usage = {"prompt_tokens": 400, "completion_tokens": 100, "total_tokens": 600}

    def expect(self, name, reply):
        self.script.append((name, reply))

    def ensure(self):
        self.expect("ensure_ai_budget_scope", {"id": self.scope_id})

    def row(self, payload, *, state="reserved"):
        call_id = payload["p_id"]
        reservation = self.reservations[call_id]
        actual = payload.get("p_actual_usd") if state == "settled" else None
        charged = (actual if actual is not None else reservation["p_amount_usd"]) if state == "settled" else 0
        return {"id": call_id, "scope_id": reservation["p_scope_id"], "state": state,
                "reserved_usd": reservation["p_amount_usd"], "charged_usd": charged,
                "actual_usd": actual, "late_actual_usd": None,
                "bound_violation": False, "settle_conflict": False}

    def reserve(self):
        self.expect("reserve_ai_budget", self.row)

    def settle(self):
        self.expect("settle_ai_budget", lambda p: self.row(p, state="settled"))

    def rpc(self, request):
        assert request.url.host == DB_HOST and request.method == "POST"
        assert request.headers["content-profile"] == "v3"
        assert request.headers["apikey"] == TEST_KEY
        assert request.headers["authorization"] == f"Bearer {TEST_KEY}"
        name = request.url.path.removeprefix("/rest/v1/rpc/")
        payload = json.loads(request.content)
        self.events.append((name, payload))
        assert self.script, f"unexpected RPC: {name}"
        expected, reply = self.script.popleft()
        assert name == expected
        if name == "reserve_ai_budget":
            self.reservations[payload["p_id"]] = payload
        if isinstance(reply, Exception):
            raise reply
        answer = reply(payload) if callable(reply) else reply
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    def ai(self, request):
        assert request.url.host == AI_HOST and request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer offline-ai-key"
        self.events.append(("send_ai", json.loads(request.content)))
        body = {"id": "completion-offline", "object": "chat.completion", "created": 0, "model": MODEL,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "{}"}}]}
        if self.usage is not None:
            body["usage"] = self.usage
        return httpx.Response(200, json=body)

    def payloads(self, name):
        return [payload for event, payload in self.events if event == name]


@pytest.fixture
def wired(monkeypatch):
    wire = Wire()
    # The only HTTPTransport allowed is the synthetic AI endpoint. PostgREST uses
    # MockTransport below. Any accidental third host fails before opening a socket.
    def ai_only(_transport, request):
        return wire.ai(request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", ai_only)
    for key, value in {
        "SUPABASE_URL": f"https://{DB_HOST}", "SUPABASE_SERVICE_ROLE_KEY": TEST_KEY,
        "AI_COST_LEDGER_MODE": "enforce", "AI_COST_PRICES": PRICES, "AI_PROVIDER": "gemini",
        "AI_BUDGET_REGION_CAP_USD": 0.10, "AI_BUDGET_VIDEO_CAP_USD": 0.10,
    }.items():
        monkeypatch.setattr(settings, key, value)
    db_http = httpx.Client(transport=httpx.MockTransport(wire.rpc), trust_env=False)
    monkeypatch.setattr(platform_supabase, "_http1_client", lambda: db_http)
    service = platform_supabase._build_client(service=True)
    monkeypatch.setattr(platform_supabase, "supabase_service", service)
    # No replacement of _cost_ledger, SupabaseAICostLedger, or BudgetedTransport.
    client = create_openai_compatible_client(
        api_key="offline-ai-key", base_url=f"https://{AI_HOST}/v1", timeout_seconds=30,
    )
    try:
        yield wire, client
    finally:
        client.close()
        platform_supabase._close_client(service)
        db_http.close()


def ask(client):
    return client.chat.completions.create(
        model=MODEL, messages=[{"role": "user", "content": "offline fixture"}], max_tokens=1000,
    )


@pytest.fixture(params=["region_preparation", "video_preparation"])
def kind(request):
    return request.param


def error(code):
    return httpx.Response(400, json={"code": code, "message": "offline refusal", "details": None, "hint": None})


def assert_refused(client, expected):
    with pytest.raises(openai.APIConnectionError) as exc:
        ask(client)
    assert isinstance(exc.value.__cause__, expected), repr(exc.value.__cause__)


def test_production_clients_send_only_after_reserving_the_correct_scope(wired, kind):
    wire, client = wired
    key = uuid4()
    wire.ensure()
    for _ in range(2):
        wire.reserve()
        wire.settle()
    with ledger_scope(kind, key) as budget:
        assert ask(client).choices
        assert ask(client).choices
    assert budget.stop is None and not wire.script
    assert [e for e, _ in wire.events] == ["ensure_ai_budget_scope"] + ["reserve_ai_budget", "send_ai", "settle_ai_budget"] * 2
    assert wire.payloads("ensure_ai_budget_scope") == [{"p_kind": kind, "p_scope_key": str(key), "p_cap_usd": 0.10}]
    reserves = wire.payloads("reserve_ai_budget")
    assert len({p["p_id"] for p in reserves}) == 2
    for reserve, settled in zip(reserves, wire.payloads("settle_ai_budget")):
        assert reserve["p_scope_id"] == wire.scope_id and reserve["p_work_key"] == str(key)
        assert reserve["p_kind"] == kind and reserve["p_amount_usd"] == pytest.approx(RESERVED)
        assert reserve["p_provider"] == "gemini" and reserve["p_model"] == MODEL
        assert reserve["p_price_version"] == "offline-contract-v1"
        assert settled["p_id"] == reserve["p_id"] and settled["p_actual_usd"] == pytest.approx(ACTUAL)
        assert (settled["p_prompt_tokens"], settled["p_output_tokens"], settled["p_total_tokens"]) == (400, 200, 600)


def test_reusing_the_client_does_not_reuse_another_tasks_scope(wired):
    wire, client = wired
    tasks = [("region_preparation", uuid4(), str(uuid4())), ("video_preparation", uuid4(), str(uuid4()))]
    for task_kind, key, scope_id in tasks:
        wire.expect("ensure_ai_budget_scope", {"id": scope_id})
        wire.reserve()
        wire.settle()
        with ledger_scope(task_kind, key):
            assert ask(client).choices
    reserves = wire.payloads("reserve_ai_budget")
    assert len(reserves) == 2 and reserves[0]["p_id"] != reserves[1]["p_id"]
    assert [(p["p_kind"], p["p_work_key"], p["p_scope_id"]) for p in reserves] == [
        (task_kind, str(key), scope_id) for task_kind, key, scope_id in tasks
    ]
    assert len(wire.payloads("ensure_ai_budget_scope")) == 2 and not wire.script


@pytest.mark.parametrize("code,expected,stop", [
    ("DL101", AIBudgetExhausted, "exhausted"),
    ("DL103", AIBudgetScopeLocked, "locked"),
    ("42501", AIBudgetUnavailable, "unavailable"),
    ("PGRST202", AIBudgetUnavailable, "unavailable"),
])
def test_postgrest_errors_refuse_before_send_and_stop_later_work(wired, kind, code, expected, stop):
    wire, client = wired
    wire.ensure()
    wire.expect("reserve_ai_budget", error(code))
    with ledger_scope(kind, uuid4()) as budget:
        assert_refused(client, expected)
        assert [name for name, _ in wire.events] == ["ensure_ai_budget_scope", "reserve_ai_budget"]
        events = list(wire.events)
        assert_refused(client, expected)
        assert wire.events == events
    assert budget.stop == stop and not wire.script
    assert not wire.payloads("send_ai") and not wire.payloads("settle_ai_budget")


def test_exhaustion_after_a_success_sends_no_additional_request(wired, kind):
    wire, client = wired
    wire.ensure()
    wire.reserve()
    wire.settle()
    wire.expect("reserve_ai_budget", error("DL101"))
    with ledger_scope(kind, uuid4()) as budget:
        first = ask(client)
        assert_refused(client, AIBudgetExhausted)
        after = list(wire.events)
        assert_refused(client, AIBudgetExhausted)
    assert first.choices and budget.stop == "exhausted" and wire.events == after
    assert len(wire.payloads("send_ai")) == len(wire.payloads("settle_ai_budget")) == 1
    assert not wire.script


def test_a_lost_reserve_reply_reuses_one_id_before_sending(wired, kind):
    wire, client = wired
    wire.ensure()
    wire.expect("reserve_ai_budget", httpx.ReadTimeout("offline lost reply"))
    wire.reserve()
    wire.settle()
    with ledger_scope(kind, uuid4()):
        assert ask(client).choices
    reserves = wire.payloads("reserve_ai_budget")
    assert len(reserves) == 2 and reserves[0] == reserves[1]
    assert [e for e, _ in wire.events] == ["ensure_ai_budget_scope", "reserve_ai_budget", "reserve_ai_budget", "send_ai", "settle_ai_budget"]
    assert not wire.script


def test_unknown_reserve_releases_the_original_id_and_never_sends(wired, kind):
    wire, client = wired
    wire.ensure()
    for _ in range(3):
        wire.expect("reserve_ai_budget", httpx.ReadTimeout("offline lost reply"))
    wire.expect("release_ai_budget", lambda p: wire.row(p, state="released"))
    with ledger_scope(kind, uuid4()) as budget:
        assert_refused(client, AIBudgetUnavailable)
        events = list(wire.events)
        assert_refused(client, AIBudgetUnavailable)
        assert wire.events == events
    reserves = wire.payloads("reserve_ai_budget")
    assert len(reserves) == 3 and reserves[0] == reserves[1] == reserves[2]
    assert wire.payloads("release_ai_budget") == [{"p_id": reserves[0]["p_id"]}]
    assert budget.stop == "unavailable" and not wire.payloads("send_ai") and not wire.script


@pytest.mark.parametrize("recovered", [True, False])
def test_settle_retry_preserves_id_amount_and_successful_ai_result(wired, kind, recovered, caplog):
    wire, client = wired
    wire.ensure()
    wire.reserve()
    for _ in range(1 if recovered else 3):
        wire.expect("settle_ai_budget", httpx.ReadTimeout("offline lost settle reply"))
    if recovered:
        wire.settle()
    with ledger_scope(kind, uuid4()) as budget:
        assert ask(client).choices
    settles = wire.payloads("settle_ai_budget")
    assert len(settles) == (2 if recovered else 3) and all(s == settles[0] for s in settles)
    assert settles[0]["p_id"] == wire.payloads("reserve_ai_budget")[0]["p_id"]
    assert settles[0]["p_actual_usd"] == pytest.approx(ACTUAL)
    assert len(wire.payloads("send_ai")) == 1 and not wire.payloads("release_ai_budget")
    assert budget.stop is None and not wire.script
    if not recovered:
        assert "ai_cost_settle_unconfirmed" in caplog.text


def test_missing_usage_is_sent_as_null_through_postgrest(wired, kind):
    wire, client = wired
    wire.usage = None
    wire.ensure()
    wire.reserve()
    wire.settle()
    with ledger_scope(kind, uuid4()):
        assert ask(client).choices
    (settle,) = wire.payloads("settle_ai_budget")
    assert settle["p_actual_usd"] is None
    assert settle["p_prompt_tokens"] is None and settle["p_output_tokens"] is None and settle["p_total_tokens"] is None
    assert len(wire.payloads("send_ai")) == 1 and not wire.script

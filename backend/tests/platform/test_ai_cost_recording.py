"""M2.3b: the cost-recording transport, with a fake AI host (httpx.MockTransport) and the in-memory reference ledger.

Every HTTP attempt is its own ledger call; failures of the network, of usage or of the ledger itself never block or
fail the request, and an unknown cost is charged as the full reservation. Nothing here calls a model or a database.
"""
import gzip
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import openai
import pytest
from pydantic import ValidationError

from app.platform.config import Settings, settings
from app.platform.llm import cost_recording, openai_compatible
from app.platform.llm.cost_context import current_ledger_scope, ledger_scope
from app.platform.llm.cost_recording import BudgetedTransport
from app.platform.llm.pricing import ModelBound, ModelPrice, parse_price_table
from tests.platform.test_ai_cost_ledger import ReferenceLedger

HOST = "ai.example.test"
BASE_URL = f"https://{HOST}/v1"
MODEL = "flash-lite"
# 0.30 / 2.50 USD per million; reserved at 1000 input + 1000 output tokens = 0.0028 USD.
BOUND = ModelBound(ModelPrice(MODEL, 0.30, 2.50, "test-2026-10-21"), 1000, 1000)
RESERVED = BOUND.reservation_usd
REGION = uuid4()
USAGE = {"prompt_tokens": 400, "completion_tokens": 100, "total_tokens": 600}  # output billed as 600 - 400 = 200
COST = (400 * 0.30 + 200 * 2.50) / 1_000_000


def completion(usage=USAGE, status=200):
    body = {"id": "c1", "object": "chat.completion", "created": 0, "model": MODEL,
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "{}"}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(status, json=body)


class FakeHost:
    """The AI host: answers with the queued responses (or raises queued exceptions), counting every attempt."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request):
        self.requests.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer()
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)  # fresh per attempt


def recorder(host, ledger, prices=None, ledger_factory=None):
    return BudgetedTransport(httpx.MockTransport(host), ai_host=HOST, prices={MODEL: BOUND} if prices is None else prices,
                             ledger=ledger_factory or (lambda: ledger), provider="gemini", timeout_seconds=30)


def client(transport, max_retries=0):
    return openai.OpenAI(api_key="k", base_url=BASE_URL, max_retries=max_retries,
                         http_client=httpx.Client(mounts={f"all://{HOST}": transport}))


def ask(c):
    return c.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": "hi"}])


def rows(ledger):
    return list(ledger.calls.values())


# --- every HTTP attempt -----------------------------------------------------------------------------------------

def test_each_http_attempt_is_its_own_ledger_call(monkeypatch):
    monkeypatch.setattr(openai._base_client.time, "sleep", lambda _: None)
    ledger = ReferenceLedger()
    host = FakeHost(httpx.Response(503, json={"error": {"message": "busy"}}),
                    httpx.Response(500, json={"error": {"message": "oops"}}), completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, ledger), max_retries=2))
    calls = rows(ledger)
    assert len(host.requests) == 3 and len(calls) == 3 and len({c["id"] for c in calls}) == 3
    failed, ok = calls[:2], calls[2]
    for call in failed:  # no usage on an error answer: unknown cost, charged in full
        assert call["state"] == "settled" and call["actual"] is None and call["charged"] == pytest.approx(RESERVED)
    assert ok["state"] == "settled" and ok["actual"] == pytest.approx(COST) and ok["charged"] == pytest.approx(COST)
    assert all(c["kind"] == "region_preparation" and c["scope_id"] is None for c in calls)


def test_a_service_retry_is_a_new_call_with_a_new_id():
    ledger = ReferenceLedger()
    c = client(recorder(FakeHost(completion()), ledger))
    with ledger_scope("video_preparation", REGION):
        ask(c)
        ask(c)
    assert len(rows(ledger)) == 2 and all(r["state"] == "settled" for r in rows(ledger))


# --- network errors ---------------------------------------------------------------------------------------------

def test_a_network_error_is_an_unknown_cost_and_still_raises():
    ledger = ReferenceLedger()
    host = FakeHost(httpx.ConnectError("refused"))
    with ledger_scope("region_preparation", REGION), pytest.raises(openai.APIConnectionError):
        ask(client(recorder(host, ledger)))
    (call,) = rows(ledger)
    assert call["state"] == "settled" and call["actual"] is None and call["charged"] == pytest.approx(RESERVED)


def test_a_timeout_is_an_unknown_cost_and_still_raises():
    ledger = ReferenceLedger()
    with ledger_scope("region_preparation", REGION), pytest.raises(openai.APITimeoutError):
        ask(client(recorder(FakeHost(httpx.ReadTimeout("slow")), ledger)))
    (call,) = rows(ledger)
    assert call["actual"] is None and call["charged"] == pytest.approx(RESERVED)


def test_a_body_that_breaks_while_reading_is_an_unknown_cost():
    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield b'{"id": '
            raise httpx.ReadError("connection reset")

    ledger = ReferenceLedger()
    host = FakeHost(lambda: httpx.Response(200, headers={"content-type": "application/json"}, stream=Broken()))
    with ledger_scope("region_preparation", REGION), pytest.raises(openai.APIConnectionError):
        ask(client(recorder(host, ledger)))
    (call,) = rows(ledger)
    assert call["actual"] is None and call["charged"] == pytest.approx(RESERVED)


# --- usage --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("usage", [
    None,
    {"prompt_tokens": 400, "completion_tokens": 100},  # no total
    {"prompt_tokens": 400, "completion_tokens": 300, "total_tokens": 600},  # inconsistent: 300 > 600 - 400
    {"prompt_tokens": -1, "completion_tokens": 1, "total_tokens": 2},
    {"prompt_tokens": "400", "completion_tokens": 100, "total_tokens": 600},
])
def test_missing_or_inconsistent_usage_is_an_unknown_cost_and_the_answer_is_returned(usage):
    ledger = ReferenceLedger()
    with ledger_scope("region_preparation", REGION):
        answer = ask(client(recorder(FakeHost(completion(usage)), ledger)))
    assert answer.choices[0].message.content == "{}"
    (call,) = rows(ledger)
    assert call["state"] == "settled" and call["actual"] is None and call["charged"] == pytest.approx(RESERVED)


def test_complete_usage_bills_output_as_total_minus_prompt():
    ledger = ReferenceLedger()
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(FakeHost(completion()), ledger)))
    (call,) = rows(ledger)
    assert call["actual"] == pytest.approx(COST) and not call.get("violation")


def test_a_cost_above_the_reservation_is_recorded_as_a_bound_violation_and_nothing_is_blocked():
    ledger = ReferenceLedger()
    big = {"prompt_tokens": 400, "completion_tokens": 9000, "total_tokens": 9400}
    c = client(recorder(FakeHost(completion(big)), ledger))
    with ledger_scope("region_preparation", REGION):
        ask(c)
        ask(c)  # recording only: no scope row, so nothing is locked or refused
    first, second = rows(ledger)
    assert first["violation"] and first["actual"] > RESERVED and second["state"] == "settled"


def test_a_gzip_answer_is_decoded_once_and_measured():
    ledger = ReferenceLedger()
    raw = json.dumps(completion().json()).encode()
    # An unread stream, as from the real network: the raw bytes are buffered and decoded exactly once.
    host = FakeHost(lambda: httpx.Response(200, headers={"content-encoding": "gzip", "content-type": "application/json"},
                                           stream=httpx.ByteStream(gzip.compress(raw))))
    with ledger_scope("region_preparation", REGION):
        answer = ask(client(recorder(host, ledger)))
    assert answer.usage.total_tokens == 600 and rows(ledger)[0]["actual"] == pytest.approx(COST)


# --- the ledger loses answers or fails: the request is never blocked ------------------------------------------------

def test_a_lost_reserve_answer_is_retried_on_the_same_id_and_sent_once():
    ledger = ReferenceLedger()
    ledger.lose_reserve = 1
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, ledger)))
    assert len(host.requests) == 1 and len(rows(ledger)) == 1 and rows(ledger)[0]["state"] == "settled"
    assert [op for op, _ in ledger.calls_made] == ["reserve", "reserve", "settle"]


def test_every_reserve_answer_lost_still_sends_and_the_settle_finds_the_landed_row():
    ledger = ReferenceLedger()
    ledger.lose_reserve = 3  # each attempt commits, every answer is lost
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, ledger)))
    assert len(host.requests) == 1
    (call,) = rows(ledger)
    assert call["state"] == "settled" and call["actual"] == pytest.approx(COST)
    assert "release" not in [op for op, _ in ledger.calls_made]  # sent anyway, so never released


def test_a_reserve_that_never_lands_still_sends_and_records_nothing():
    ledger = ReferenceLedger()
    ledger.fail_reserve = 3
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        answer = ask(client(recorder(host, ledger)))
    assert answer.choices and len(host.requests) == 1 and rows(ledger) == []


def test_a_definite_ledger_error_on_reserve_still_sends():
    class Denied(ReferenceLedger):
        def reserve(self, r):
            raise PermissionError("42501")

    ledger = Denied()
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, ledger)))
    assert len(host.requests) == 1 and rows(ledger) == []


def test_a_lost_settle_answer_is_retried_and_settles_once():
    ledger = ReferenceLedger()
    ledger.lose_settle = 1
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(FakeHost(completion()), ledger)))
    (call,) = rows(ledger)
    assert call["state"] == "settled" and not call.get("conflict")
    assert [op for op, _ in ledger.calls_made] == ["reserve", "settle", "settle"]


def test_every_settle_answer_lost_returns_the_answer_and_leaves_the_call_to_expiry_or_its_committed_settle():
    ledger = ReferenceLedger()
    ledger.lose_settle = 3
    with ledger_scope("region_preparation", REGION):
        answer = ask(client(recorder(FakeHost(completion()), ledger)))
    assert answer.choices
    assert rows(ledger)[0]["state"] == "settled"  # the first settle committed; only its answers were lost


def test_a_settle_that_never_commits_leaves_the_reservation_to_expiry():
    class SettleDown(ReferenceLedger):
        def settle(self, call_id, s):
            self.calls_made.append(("settle", call_id))
            raise ConnectionError("ledger down")

    ledger = SettleDown()
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(FakeHost(completion()), ledger)))
    (call,) = rows(ledger)
    assert call["state"] == "reserved"  # expiry will charge the full reservation
    ledger.now = call["expires_at"] + 1
    ledger.expire()
    assert rows(ledger)[0]["state"] == "expired" and rows(ledger)[0]["charged"] == pytest.approx(RESERVED)


def test_an_unbuildable_ledger_leaves_the_request_unrecorded():
    def broken():
        raise RuntimeError("Supabase service client is not configured")

    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, None, ledger_factory=broken)))
    assert len(host.requests) == 1


def test_the_reservation_outlives_the_request_timeout():
    ledger = ReferenceLedger()
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(FakeHost(completion()), ledger)))
    assert rows(ledger)[0]["expires_at"] - ledger.now >= 30 + 120


# --- what is not recorded --------------------------------------------------------------------------------------------

def test_requests_outside_a_ledger_scope_pass_through():
    ledger = ReferenceLedger()
    host = FakeHost(completion())
    ask(client(recorder(host, ledger)))
    assert len(host.requests) == 1 and ledger.calls_made == []


def test_an_unpriced_model_and_a_streaming_request_pass_through_unrecorded():
    ledger = ReferenceLedger()
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        ask(client(recorder(host, ledger, prices={})))
        transport = recorder(host, ledger)
        transport.handle_request(httpx.Request("POST", f"{BASE_URL}/chat/completions",
                                               json={"model": MODEL, "stream": True}))
    assert len(host.requests) == 2 and ledger.calls_made == []


def test_another_host_is_never_recorded():
    ledger = ReferenceLedger()
    host = FakeHost(completion())
    with ledger_scope("region_preparation", REGION):
        recorder(host, ledger).handle_request(httpx.Request("POST", "https://oauth2.googleapis.com/token", json={}))
    assert ledger.calls_made == []


def test_an_invalid_ledger_scope_records_nothing_and_never_raises():
    with ledger_scope("companion", REGION):  # session paths wait for M2.3s
        assert current_ledger_scope() is None
    with ledger_scope("region_preparation", str(REGION)):
        assert current_ledger_scope() is None
    with ledger_scope("region_preparation", REGION):
        assert current_ledger_scope() == ("region_preparation", REGION)
    assert current_ledger_scope() is None


# --- configuration and wiring --------------------------------------------------------------------------------------

PRICES = json.dumps({"price_version": "v1", "models": {MODEL: {
    "input_usd_per_million": 0.3, "output_usd_per_million": 2.5, "max_input_tokens": 32000, "max_output_tokens": 65536}}})


def test_the_price_table_parses_and_reserves_the_worst_case():
    table = parse_price_table(PRICES)
    assert table[MODEL].reservation_usd == pytest.approx((32000 * 0.3 + 65536 * 2.5) / 1_000_000)
    assert parse_price_table("") == {}


@pytest.mark.parametrize("raw", [
    "[]", "{}", json.dumps({"price_version": "v1", "models": {}, "extra": 1}),
    json.dumps({"price_version": "v1", "models": {MODEL: {"input_usd_per_million": 0.3}}}),
    json.dumps({"price_version": "v1", "models": {MODEL: {"input_usd_per_million": float("nan"),
               "output_usd_per_million": 1, "max_input_tokens": 1, "max_output_tokens": 1}}}),
    json.dumps({"price_version": "v1", "models": {MODEL: {"input_usd_per_million": 1, "output_usd_per_million": 1,
               "max_input_tokens": True, "max_output_tokens": 1}}}),
    json.dumps({"price_version": "v1", "models": {MODEL: {"input_usd_per_million": 1e9, "output_usd_per_million": 1,
               "max_input_tokens": 1000, "max_output_tokens": 1}}}),
    "not json",
])
def test_a_malformed_price_table_is_refused(raw):
    with pytest.raises(ValueError):
        parse_price_table(raw)


def test_recording_is_off_by_default_and_record_needs_prices():
    assert Settings.model_fields["AI_COST_LEDGER_MODE"].default == "off"
    with pytest.raises(ValidationError):
        Settings(AI_COST_LEDGER_MODE="record", AI_COST_PRICES="")


def test_when_off_the_client_is_built_exactly_as_before(monkeypatch):
    monkeypatch.setattr(settings, "AI_COST_LEDGER_MODE", "off")
    monkeypatch.setattr(type(settings), "ai_uses_application_default_credentials", property(lambda _: False))
    c = openai_compatible.create_openai_compatible_client(api_key="k", base_url=BASE_URL, timeout_seconds=30)
    assert not any(isinstance(t, BudgetedTransport) for t in c._client._mounts.values())


@pytest.mark.parametrize("adc", [False, True])
def test_when_recording_the_ai_host_goes_through_the_transport(monkeypatch, adc):
    monkeypatch.setattr(settings, "AI_COST_LEDGER_MODE", "record")
    monkeypatch.setattr(settings, "AI_COST_PRICES", PRICES)
    monkeypatch.setattr(type(settings), "ai_uses_application_default_credentials", property(lambda _: adc))
    c = openai_compatible.create_openai_compatible_client(api_key=None if adc else "k", base_url=BASE_URL,
                                                          timeout_seconds=30)
    mounted = [t for t in c._client._mounts.values() if isinstance(t, BudgetedTransport)]
    assert len(mounted) == 1 and mounted[0]._ai_host == HOST and c.max_retries == 0
    assert c._client._transport_for_url(httpx.URL(f"{BASE_URL}/chat/completions")) is mounted[0]
    assert c._client._transport_for_url(httpx.URL("https://oauth2.googleapis.com/token")) is not mounted[0]


def test_recording_mounts_are_empty_when_off():
    assert cost_recording.recording_mounts(BASE_URL, 30, mode="off", prices_raw="", provider="gemini",
                                           ledger=lambda: None, limits=httpx.Limits()) == {}


# --- the two preparation tasks set the ledger scope ----------------------------------------------------------------

def _claim(stage, region_id=None):
    return SimpleNamespace(intent_id=uuid4(), video_id=uuid4(), stage=stage, generation=1, epoch=1,
                           region_preparation_id=region_id, lease_expires_at=datetime.now(UTC))


def test_region_preparation_runs_inside_its_region_ledger_scope(monkeypatch):
    from app.modules.content.worker import tasks as worker

    claim = _claim("region_preparation", uuid4())
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage="region_preparation")
    intents.claim.return_value = claim
    seen = []
    service = Mock()
    service.prepare_claimed.side_effect = lambda _: (seen.append(current_ledger_scope()) or SimpleNamespace(
        status="no_content", usable_count=0, failure_code=None))
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_region_preparation_service", lambda _, claim: service)
    worker.prepare_video_region.run(str(claim.intent_id))
    assert seen == [("region_preparation", claim.region_preparation_id)] and current_ledger_scope() is None


def test_video_preparation_runs_inside_its_video_ledger_scope(monkeypatch):
    from app.modules.content.worker import tasks as worker

    claim = _claim("learning_preparation")
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage="learning_preparation")
    intents.claim.return_value = claim
    seen = []
    service = Mock(support_language_code="vi")
    service.prepare_claimed.side_effect = lambda *a, **k: (seen.append(current_ledger_scope()) or SimpleNamespace(
        status="no_content", usable_count=0, failure_code=None))
    monkeypatch.setattr(worker, "supabase_service", object())
    monkeypatch.setattr(worker, "build_work_intents", lambda _: intents)
    monkeypatch.setattr(worker, "build_learning_content_preparation_service", lambda _, **kwargs: service)
    worker.prepare_video_learning_content.run(str(claim.intent_id))
    assert seen == [("video_preparation", claim.video_id)] and current_ledger_scope() is None

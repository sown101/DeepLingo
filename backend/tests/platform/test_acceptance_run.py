"""M1 acceptance run, runtime: configuration and its validator, the default scope, the guard on the LLM host, the Azure
boundary, the shared cap across processes, the journal, and the switched-off behaviour. Fake HTTP hosts and the reference
ledger only: nothing is sent to a model or to Azure, and no database is touched."""
import base64
import json
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.modules.learning.domain.speech_audio import SpeechAudio
from app.platform.config import Settings
from app.platform.llm import acceptance, acceptance_speech
from app.platform.llm.cost_context import current_scope_budget, ledger_scope
from app.platform.llm.cost_ledger import AIBudgetExhausted, AIBudgetMisconfigured
from app.platform.llm.cost_recording import BudgetedTransport
from app.platform.llm.pricing import ModelBound, ModelPrice
from tests.platform import test_ai_cost_recording as rec
from tests.platform.test_ai_cost_ledger import ReferenceLedger

RUN_ID = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"
PRICE_VERSION = "acceptance-test-2026-10-24"
PRICES_RAW = json.dumps({"price_version": PRICE_VERSION, "models": {rec.MODEL: {
    "input_usd_per_million": 0.30, "output_usd_per_million": 2.50, "max_input_tokens": 16000, "max_output_tokens": 2000}}})
BOUND = ModelBound(ModelPrice(rec.MODEL, 0.30, 2.50, PRICE_VERSION), 16000, 2000)
PER_REQUEST = 0.00855  # 16000 x 0.30 + 1500 x 2.50, per million


@pytest.fixture(autouse=True)
def _acceptance_off_after_each(tmp_path):
    yield
    acceptance.reset()


def _configure(tmp_path, cap=0.02):
    journal = tmp_path / "journal.jsonl"
    acceptance.configure(run_id=RUN_ID, cap_usd=cap, journal_path=str(journal))
    return journal


def _transport(ledger, host, cap=0.02):
    return BudgetedTransport(httpx.MockTransport(host), ai_host=rec.HOST, prices={rec.MODEL: BOUND},
                             ledger=lambda: ledger, provider="gemini", timeout_seconds=30, enforce=True,
                             caps={"acceptance_run": cap})


def _post(transport, **body):
    payload = {"model": rec.MODEL, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1500}
    payload.update(body)
    with httpx.Client(transport=transport) as client:
        return client.post(f"{rec.BASE_URL}/chat/completions", json=payload)


def _events(journal, name=None):
    if not journal.exists():  # the journal is created by its first write: no file means no event
        return []
    lines = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
    return [e for e in lines if name is None or e["event"] == name]


# --- configuration and the validator -------------------------------------------------------------------------------

def _valid(tmp_path, **overrides):
    values = dict(ACCEPTANCE_RUN_ID=RUN_ID, ACCEPTANCE_ISOLATED=True, AI_COST_LEDGER_MODE="enforce", ACCEPTANCE_CAP_USD=0.33,
                  ACCEPTANCE_JOURNAL_PATH=str(tmp_path / "journal.jsonl"), AI_COST_PRICES=PRICES_RAW,
                  ENVIRONMENT="development", CONTENT_TRANSCRIPT_SOURCE="caption_track", COMPANION_REALTIME_ENABLED=False)
    values.update(overrides)
    return values


def test_a_valid_acceptance_configuration_is_accepted(tmp_path):
    assert Settings(**_valid(tmp_path)).ACCEPTANCE_RUN_ID == RUN_ID


@pytest.mark.parametrize("overrides", [
    {"ACCEPTANCE_RUN_ID": "not-a-uuid"},
    {"ENVIRONMENT": "production"},
    {"ACCEPTANCE_ISOLATED": False},
    {"AI_COST_LEDGER_MODE": "record"},
    {"ACCEPTANCE_CAP_USD": 0.0},
    {"ACCEPTANCE_CAP_USD": 0.6},
    {"ACCEPTANCE_JOURNAL_PATH": ""},
    {"CONTENT_TRANSCRIPT_SOURCE": "gemini_youtube"},
    {"COMPANION_REALTIME_ENABLED": True},
    {"AI_COST_PRICES": PRICES_RAW.replace("16000", "32000")},
    {"AI_COST_PRICES": PRICES_RAW.replace("2000", "65536")},
])
def test_each_unsafe_acceptance_setting_is_refused_at_startup(tmp_path, overrides):
    with pytest.raises(ValidationError):
        Settings(**_valid(tmp_path, **overrides))


def test_with_no_run_id_nothing_is_configured(tmp_path):
    assert acceptance.configure_from_settings(Settings(ACCEPTANCE_RUN_ID="")) is None
    assert current_scope_budget() is None
    assert acceptance_speech.azure_client_options() == {}


def test_the_default_scope_is_the_run_and_a_task_scope_still_wins(tmp_path):
    _configure(tmp_path)
    assert current_scope_budget().kind == "acceptance_run"
    with ledger_scope("region_preparation", uuid4()) as task:
        assert current_scope_budget() is task
    assert current_scope_budget().kind == "acceptance_run"


# --- admission of the LLM host -------------------------------------------------------------------------------------

def test_a_text_request_within_the_bounds_is_admitted_and_one_above_the_output_cap_is_refused():
    acceptance.admit_llm_request(wire_bytes=10000, body={"max_tokens": 1500, "messages": []})
    for bad in (None, 0, 2001, True, "1500"):
        with pytest.raises(acceptance.AcceptanceRefused):
            acceptance.admit_llm_request(wire_bytes=10, body={"max_tokens": bad, "messages": []})


def test_a_prompt_past_the_input_bound_is_refused():
    with pytest.raises(acceptance.AcceptanceRefused, match="input bound"):
        acceptance.admit_llm_request(wire_bytes=16001, body={"max_tokens": 1500})


def _wav(seconds):
    return SpeechAudio(pcm=b"\x00" * int(seconds * 32000)).to_wav()


def _stt_body(seconds):
    return {"max_tokens": 1500, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "transcribe"},
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(_wav(seconds)).decode("ascii"), "format": "wav"}}]}]}


def test_a_fifteen_second_clip_is_admitted_and_sixteen_seconds_is_refused():
    body = _stt_body(15)
    acceptance.admit_llm_request(wire_bytes=len(json.dumps(body)), body=body)
    body = _stt_body(16)
    with pytest.raises(acceptance.AcceptanceRefused, match="learner-turn"):
        acceptance.admit_llm_request(wire_bytes=len(json.dumps(body)), body=body)


def test_a_non_canonical_clip_is_refused_not_guessed():
    body = {"max_tokens": 1500, "messages": [{"role": "user", "content": [
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(b"not a wav at all").decode(), "format": "wav"}}]}]}
    with pytest.raises(acceptance.AcceptanceRefused, match="canonical"):
        acceptance.admit_llm_request(wire_bytes=500, body=body)


# --- the LLM transport: refusal before the send, one shared cap ------------------------------------------------------

def test_an_admitted_request_reserves_sends_and_settles_inside_the_run(tmp_path):
    journal = _configure(tmp_path)
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    response = _post(_transport(ledger, host))
    assert response.status_code == 200 and len(host.requests) == 1
    assert [e["event"] for e in _events(journal)] == ["reserved", "sent", "answer", "settle"]
    (scope,) = ledger.scopes.values()
    assert scope["kind"] == "acceptance_run" and scope["scope_key"].hex == RUN_ID.replace("-", "")


def test_an_oversize_output_is_refused_before_the_send_and_stops_the_run(tmp_path):
    journal = _configure(tmp_path)
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    transport = _transport(ledger, host)
    with pytest.raises(AIBudgetMisconfigured):
        _post(transport, max_tokens=2500)
    assert host.requests == []  # the provider never received it
    assert _events(journal, "reserved") == [] and _events(journal, "sent") == []
    assert current_scope_budget().stop == "configuration"
    with pytest.raises(AIBudgetMisconfigured):
        _post(transport)  # the run is stopped: even a valid request is not sent
    assert host.requests == []


def test_two_processes_share_one_cap_and_the_third_request_is_refused(tmp_path):
    _configure(tmp_path, cap=0.02)  # two requests of 0.00855 fit, a third (0.02565 in all) does not
    # The ledger charges what was used once a call settles, so the usage must be the worst case to see the cap at work.
    worst_usage = {"prompt_tokens": 16000, "completion_tokens": 1500, "total_tokens": 17500}
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion(usage=worst_usage))
    first, second = _transport(ledger, host), _transport(ledger, host)  # two processes, one database
    assert _post(first).status_code == 200
    assert _post(second).status_code == 200
    with pytest.raises(AIBudgetExhausted):
        _post(first)
    assert len(host.requests) == 2  # the third was refused before it was sent


def test_a_request_the_guard_refuses_holds_no_reservation_in_the_ledger(tmp_path):
    _configure(tmp_path)
    ledger, host = ReferenceLedger(), rec.FakeHost(rec.completion())
    with pytest.raises(AIBudgetMisconfigured):
        _post(_transport(ledger, host), max_tokens=3000)
    assert not any(c["state"] == "reserved" for c in ledger.calls.values())


# --- the Azure boundary ---------------------------------------------------------------------------------------------

def _tts_request(chars=600):
    text = ("word " * 200)[:chars]
    ssml = f"<speak version='1.0' xml:lang='en-US'><voice name='v'><prosody rate='-15%'>{text}</prosody></voice></speak>"
    return httpx.Request("POST", "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1", content=ssml.encode(),
                         headers={"content-type": "application/ssml+xml"})


def _pa_request(seconds=15, language="en-US"):
    return httpx.Request("POST", "https://eastasia.stt.speech.microsoft.com/speech/recognition/conversation/"
                         f"cognitiveservices/v1?language={language}&format=detailed", content=_wav(seconds),
                         headers={"Pronunciation-Assessment": base64.b64encode(b"{}").decode()})


def _azure(ledger, handler):
    return acceptance_speech.AzureAcceptanceTransport(httpx.MockTransport(handler), ledger=lambda: ledger)


def test_a_synthesis_is_reserved_at_its_billed_size_sent_and_settled(tmp_path):
    journal = _configure(tmp_path)
    ledger = ReferenceLedger()
    transport = _azure(ledger, lambda r: httpx.Response(200, content=b"ID3"))
    response = transport.handle_request(_tts_request(600))
    assert response.status_code == 200
    settles = _events(journal, "settle")
    assert settles and settles[-1]["state"] == "settled" and settles[-1]["provider"] == "azure"
    assert settles[-1]["actual_usd"] == pytest.approx(float(acceptance.ceil8(Decimal(len(_tts_request(600).content)) * Decimal(15) / Decimal(10**6))))


def test_an_oversize_synthesis_is_refused_before_any_reservation(tmp_path):
    journal = _configure(tmp_path)
    ledger, sent = ReferenceLedger(), []
    transport = _azure(ledger, lambda r: sent.append(r) or httpx.Response(200, content=b"ID3"))
    with pytest.raises(acceptance.AcceptanceRefused, match="text is above"):
        transport.handle_request(_tts_request(601))
    assert sent == [] and _events(journal, "reserved") == []


def test_an_assessment_is_reserved_at_its_exact_duration_and_its_language_rate(tmp_path):
    journal = _configure(tmp_path)
    ledger = ReferenceLedger()
    transport = _azure(ledger, lambda r: httpx.Response(200, json={}))
    transport.handle_request(_pa_request(15, "en-US"))
    reserved = _events(journal, "reserved")[-1]
    assert reserved["amount_usd"] == pytest.approx(0.00541667, abs=1e-8)  # 15 s at 1.30 per hour
    transport.handle_request(_pa_request(15, "zh-CN"))
    assert _events(journal, "reserved")[-1]["amount_usd"] == pytest.approx(0.00416667, abs=1e-8)


def test_an_assessment_over_the_shadowing_bound_is_refused(tmp_path):
    _configure(tmp_path)
    with pytest.raises(acceptance.AcceptanceRefused, match="shadowing"):
        _azure(ReferenceLedger(), lambda r: httpx.Response(200, json={})).handle_request(_pa_request(61))


def test_an_azure_request_outside_the_run_is_refused_not_sent():
    sent = []
    transport = _azure(ReferenceLedger(), lambda r: sent.append(r) or httpx.Response(200, content=b"ID3"))
    with pytest.raises(acceptance.AcceptanceRefused, match="outside the acceptance run"):
        transport.handle_request(_tts_request(100))
    assert sent == []


def test_an_azure_failure_keeps_the_reservation_as_an_unknown_cost(tmp_path):
    journal = _configure(tmp_path)
    ledger = ReferenceLedger()

    def broken(request):
        raise httpx.ConnectError("reset")

    with pytest.raises(httpx.ConnectError):
        _azure(ledger, broken).handle_request(_tts_request(100))
    settle = _events(journal, "settle")[-1]
    assert settle["actual_usd"] is None  # not zero: the reservation is charged
    assert [e["event"] for e in _events(journal)] == ["reserved", "sent", "send_error", "settle"]


def test_azure_clients_are_routed_through_the_boundary_only_when_the_run_is_on(tmp_path):
    assert acceptance_speech.azure_client_options() == {}
    _configure(tmp_path)
    options = acceptance_speech.azure_client_options()
    assert isinstance(options["transport"], acceptance_speech.AzureAcceptanceTransport)


def test_the_scope_is_not_a_request_of_another_user_outside_the_run(tmp_path):
    """Outside the run there is no default scope, so no request is charged to the run."""
    _configure(tmp_path)
    acceptance.reset()
    assert current_scope_budget() is None

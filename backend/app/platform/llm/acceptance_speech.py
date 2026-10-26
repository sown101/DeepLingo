"""M1 acceptance run: the Azure speech boundary (text to speech and pronunciation assessment).

These two clients do not go through the OpenAI-compatible host, so the recording transport never sees them. This boundary
is a transport of their own, installed only when the acceptance run is configured. It reuses the ledger's reserve and settle
calls and the run's one scope, so a speech request reserves against the same cap as the text requests of the run.

Order for every request: admit (refuse before any reservation), reserve and confirm (refuse before any send), journal the
send, send, journal the answer, settle. A request whose outcome is not clear keeps its reservation: it is settled as an
unknown cost, charged as the reservation, and nothing is refunded here.
"""
from __future__ import annotations

import uuid
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Callable

import httpx

from app.platform.llm import acceptance
from app.platform.llm.cost_context import current_scope_budget
from app.platform.llm.cost_recording import _BoundedLedger
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    AICostLedger,
    LedgerOutcomeUnknown,
    ProtocolStats,
    Reservation,
    Settlement,
    reserve_confirmed,
    settle_reliably,
)

_SCOPE_ATTEMPTS = 3
_TTL_SECONDS = 600


def _default_ledger() -> AICostLedger:
    from app.platform.llm.cost_ledger import SupabaseAICostLedger
    from app.platform.supabase import supabase_service

    if supabase_service is None:
        raise RuntimeError("Supabase service client is not configured")
    return SupabaseAICostLedger(supabase_service)


def admit(request: httpx.Request) -> tuple[Decimal, str]:
    """The reservation and the model name of one Azure request, or a refusal before anything is sent."""
    path = request.url.path
    if not path.endswith("/cognitiveservices/v1"):
        raise acceptance.AcceptanceRefused("an unknown Azure speech request; it was not sent")
    if request.headers.get("content-type", "").startswith("application/ssml+xml"):
        ssml = request.content.decode("utf-8")
        try:
            root = ET.fromstring(ssml)
        except ET.ParseError as exc:
            raise acceptance.AcceptanceRefused("the SSML does not parse; it was not sent") from exc
        text = " ".join("".join(root.itertext()).split())
        return acceptance.admit_tts(text_chars=len(text), ssml_chars=len(ssml)), acceptance.AZURE_TTS_MODEL
    if "pronunciation-assessment" in request.headers:
        pcm, _rate = acceptance._wav_pcm(request.content)
        language = request.url.params.get("language", "")
        return acceptance.admit_pa(pcm_bytes=len(pcm), language="en" if language.startswith("en-") else "other"), \
            acceptance.AZURE_PA_MODEL
    raise acceptance.AcceptanceRefused("an unknown Azure speech request; it was not sent")


class AzureAcceptanceTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, *, ledger: Callable[[], AICostLedger] = _default_ledger):
        self.inner = inner
        self._ledger_factory = ledger
        self._ledger: AICostLedger | None = None

    def close(self) -> None:
        self.inner.close()

    def _resolve_ledger(self) -> AICostLedger:
        if self._ledger is None:
            self._ledger = self._ledger_factory()
        return self._ledger

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        scope = current_scope_budget()
        if scope is None or scope.kind != acceptance.KIND or not acceptance.is_enabled():
            raise acceptance.AcceptanceRefused("an Azure speech request outside the acceptance run; it was not sent")
        if scope.stopped:
            raise acceptance.AcceptanceRefused(f"the acceptance run is stopped ({scope.stop}); the request was not sent")
        try:
            amount, model = admit(request)
        except acceptance.AcceptanceRefused:
            scope.mark_stop("configuration")
            raise

        bounded = _BoundedLedger(self._resolve_ledger(), per_call=2.0, total=4.0)
        stats = ProtocolStats()
        call_id = uuid.uuid4()
        try:
            if scope.scope_id is None:
                scope.scope_id = _ensure(bounded, scope)
            reserve_confirmed(bounded, Reservation(
                id=call_id, scope_id=scope.scope_id, kind=acceptance.KIND, provider=acceptance.AZURE_PROVIDER,
                model=model, price_version=acceptance.AZURE_PRICE_VERSION, amount_usd=float(amount),
                ttl_seconds=_TTL_SECONDS, work_key=scope.key), stats=stats)
        except AIBudgetExhausted:
            scope.mark_stop("exhausted")
            raise
        except AIBudgetScopeLocked:
            scope.mark_stop("locked")
            raise
        except AIBudgetUnavailable:
            scope.mark_stop("unavailable")
            raise
        acceptance.record("reserved", call_id=str(call_id), provider=acceptance.AZURE_PROVIDER, model=model,
                          amount_usd=float(amount))
        acceptance.record("sent", call_id=str(call_id), provider=acceptance.AZURE_PROVIDER, model=model)
        try:
            response = self.inner.handle_request(request)
            response.read()
        except Exception as exc:
            acceptance.record("send_error", call_id=str(call_id), error=type(exc).__name__)
            _settle(bounded, call_id, Settlement(actual_usd=None), stats, model, outcome=type(exc).__name__)
            raise
        acceptance.record("answer", call_id=str(call_id), status=response.status_code)
        _settle(bounded, call_id, Settlement(actual_usd=float(amount), http_status=response.status_code), stats, model,
                outcome=str(response.status_code))
        return response


def _ensure(bounded, scope) -> uuid.UUID:
    cap = acceptance.cap_usd()
    for _ in range(_SCOPE_ATTEMPTS):
        try:
            return bounded.ensure_scope(acceptance.KIND, scope.key, cap)
        except LedgerOutcomeUnknown:
            continue
    raise AIBudgetUnavailable("the acceptance scope could not be ensured; the request was not sent")


def _settle(bounded, call_id: uuid.UUID, settlement: Settlement, stats: ProtocolStats, model: str, *, outcome: str) -> None:
    settled = settle_reliably(bounded, call_id, settlement, stats=stats)
    acceptance.record("settle", call_id=str(call_id), provider=acceptance.AZURE_PROVIDER, model=model,
                      state=settled.state if settled else None, actual_usd=settlement.actual_usd, outcome=outcome)


def azure_client_options() -> dict:
    """The httpx.Client options that route Azure speech through the boundary. Empty when the run is off, so the clients
    are built exactly as before."""
    if not acceptance.is_enabled():
        return {}
    return {"transport": AzureAcceptanceTransport(httpx.HTTPTransport())}

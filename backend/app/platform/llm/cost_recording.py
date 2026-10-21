"""M2.3b: record every HTTP attempt to the AI host in the per-call cost ledger. Measures only: nothing is capped or
blocked, and a ledger failure never stops or fails a request.

Design: docs/product/M2_3_COST_CAPS_DESIGN.md sections 4-6. Only requests made under a `ledger_scope` (region
preparation, video preparation) are recorded; the study session paths wait for M2.3s. Each attempt is its own call:
reserve (the model's configured worst case) -> send -> settle with the measured cost, or with an unknown cost (charged
as the full reservation) when the request failed, the response had no usable usage, or it could not be read.

Calls are recorded WITHOUT a budget scope (`scope_id` null, so no cap is created) but WITH their work key (the region or
video id, `work_key`), so the ledger answers "what did this region cost" by itself. Reservations whose settle never
landed stay `reserved` until they expire: readers use `v3.ai_cost_call_charges`, which charges them in full
(migration `ai_cost_ledger_m2_3b`, draft, not applied). Nothing in the runtime transitions them.

Ledger time is bounded: each ledger call runs on a helper thread and waits at most `LEDGER_CALL_SECONDS`; the waiting of
one attempt's ledger calls is charged against `LEDGER_ATTEMPT_SECONDS` (the AI request's own time is not charged). At most
`LEDGER_MAX_IN_FLIGHT` ledger RPCs run at once process-wide; a call that finds no free slot is skipped. A call that does
not return in time is an unknown outcome; its thread finishes (or fails) on its own, still holding its slot, and the
reservation rules above cover it. The application's database timeouts are not changed.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from typing import Any, Callable
from uuid import UUID, uuid4

import httpx
from openai import DefaultHttpxClient

from app.platform.llm.cost_context import current_ledger_scope
from app.platform.llm.cost_ledger import (
    AICostLedger,
    LedgerOutcomeUnknown,
    ProtocolStats,
    Reservation,
    Settlement,
    reserve_for_recording,
    settle_reliably,
)
from app.platform.llm.pricing import MeasuredUsage, ModelBound, openai_compatible_usage, parse_price_table

logger = logging.getLogger(__name__)

# The reservation outlives the request (timeout) with a margin, so a slow settle is not an expiry.
_TTL_MARGIN_SECONDS = 120
LEDGER_CALL_SECONDS = 2.0
LEDGER_ATTEMPT_SECONDS = 4.0
# Ledger RPCs in flight at once, process-wide. A call that finds no free slot is skipped (warning, unknown outcome);
# a timed-out RPC keeps its slot until it really returns, so a hung database cannot pile up threads or connections.
LEDGER_MAX_IN_FLIGHT = 4
_LEDGER_SLOTS = threading.BoundedSemaphore(LEDGER_MAX_IN_FLIGHT)


class _BoundedLedger:
    """One attempt's view of the ledger. Only time spent WAITING ON THE LEDGER is charged: the AI request's own time is
    not, so a slow model never starves the settle. Each call waits at most `per_call` seconds, and the attempt's calls
    together at most `total`. A call that does not finish, or finds no free slot, is `LedgerOutcomeUnknown`."""

    def __init__(self, ledger: AICostLedger, *, per_call: float, total: float, clock: Callable[[], float] = time.monotonic):
        self._ledger, self._per_call, self._clock = ledger, per_call, clock
        self._remaining = total

    def _run(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        if self._remaining <= 0:
            raise LedgerOutcomeUnknown(f"{name}: attempt budget spent")
        if not _LEDGER_SLOTS.acquire(blocking=False):
            logger.warning("ai_cost_ledger_busy call=%s in_flight_limit=%s", name, LEDGER_MAX_IN_FLIGHT)
            raise LedgerOutcomeUnknown(f"{name}: ledger calls in flight are at the limit")
        box: dict[str, Any] = {}

        def body() -> None:
            try:
                box["value"] = fn(*args)
            except BaseException as exc:  # noqa: BLE001 - handed back to the caller's thread
                box["error"] = exc
            finally:
                _LEDGER_SLOTS.release()

        try:
            thread = threading.Thread(target=body, name=f"ai-cost-{name}", daemon=True)
            thread.start()
        except BaseException:  # the thread never ran: give the slot back
            _LEDGER_SLOTS.release()
            raise
        started = self._clock()
        thread.join(min(self._per_call, self._remaining))
        self._remaining -= self._clock() - started
        if thread.is_alive():
            raise LedgerOutcomeUnknown(f"{name}: no answer within the bound")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def reserve(self, reservation: Reservation):
        return self._run("reserve", self._ledger.reserve, reservation)

    def settle(self, call_id: UUID, settlement: Settlement):
        return self._run("settle", self._ledger.settle, call_id, settlement)

    def release(self, call_id: UUID):
        return self._run("release", self._ledger.release, call_id)

    def expire(self, limit: int = 100):
        return self._run("expire", self._ledger.expire, limit)


class BudgetedTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, *, ai_host: str, prices: dict[str, ModelBound],
                 ledger: Callable[[], AICostLedger], provider: str, timeout_seconds: float):
        self.inner = inner
        self._ai_host, self._prices = ai_host, prices
        self._ledger_factory, self._ledger = ledger, None
        self._provider = provider
        self._ttl = min(86400, math.ceil(timeout_seconds) + _TTL_MARGIN_SECONDS)

    def close(self) -> None:
        self.inner.close()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        scope = current_ledger_scope()
        if scope is None or request.url.host != self._ai_host:
            return self.inner.handle_request(request)
        kind, work_key = scope
        body = _json_body(request)
        model = body.get("model") if isinstance(body.get("model"), str) else None
        bound = self._prices.get(model) if model else None
        reason = ("unpriced_model" if bound is None else "streaming" if body.get("stream") is True else None)
        ledger = self._resolve_ledger() if reason is None else None
        if reason is None and ledger is None:
            reason = "ledger_unavailable"
        if reason is not None:
            logger.warning("ai_cost_unrecorded reason=%s kind=%s work_key=%s model=%s", reason, kind, work_key, model)
            return self.inner.handle_request(request)
        call_id = uuid4()
        stats = ProtocolStats()
        bounded = _BoundedLedger(ledger, per_call=LEDGER_CALL_SECONDS, total=LEDGER_ATTEMPT_SECONDS)
        reserved = reserve_for_recording(bounded, Reservation(
            id=call_id, scope_id=None, kind=kind, provider=self._provider, model=model,
            price_version=bound.price.price_version, amount_usd=bound.reservation_usd, ttl_seconds=self._ttl,
            work_key=work_key), stats=stats)
        try:
            response = _buffered(self.inner.handle_request(request), request)
        except Exception as exc:
            # Sent or not, the provider may have billed it: an unknown cost, charged as the reservation.
            self._settle(bounded, call_id, Settlement(actual_usd=None), stats, kind, work_key, model, reserved,
                         outcome=type(exc).__name__)
            raise
        measured = _measure(bound, response)
        self._settle(bounded, call_id, Settlement(
            actual_usd=measured.cost_usd, http_status=response.status_code, prompt_tokens=measured.prompt_tokens,
            output_tokens=measured.output_tokens, total_tokens=measured.total_tokens),
            stats, kind, work_key, model, reserved, outcome=str(response.status_code))
        return response

    def _resolve_ledger(self) -> AICostLedger | None:
        if self._ledger is None:
            try:
                self._ledger = self._ledger_factory()
            except Exception as exc:  # noqa: BLE001 - recording never blocks a request
                logger.warning("ai_cost_ledger_unavailable error=%s", type(exc).__name__)
                return None
        return self._ledger

    def _settle(self, ledger, call_id: UUID, settlement: Settlement, stats: ProtocolStats, kind: str,
                work_key: UUID, model: str, reserved, *, outcome: str) -> None:
        settled = settle_reliably(ledger, call_id, settlement, stats=stats)
        logger.info(
            "ai_cost_recorded call=%s kind=%s work_key=%s model=%s outcome=%s reserve=%s settle=%s actual_usd=%s"
            " charged_usd=%s bound_violation=%s attempts=%s/%s",
            call_id, kind, work_key, model, outcome,
            reserved.state if reserved else "unconfirmed",
            settled.state if settled else "left_to_expiry",
            settlement.actual_usd, settled.charged_usd if settled else None,
            settled.bound_violation if settled else None, stats.reserve_attempts, stats.settle_attempts,
        )


class RecordingHttpxClient(DefaultHttpxClient):
    """The client the AI SDK uses when recording is on. For the AI host it wraps whatever transport httpx would choose
    for that URL (direct, or the environment proxy with NO_PROXY honoured) in `BudgetedTransport`; other hosts are not
    touched. Overriding the selection, not mounting a new transport, keeps every proxy the unrecorded client uses."""

    def __init__(self, *, ai_host: str, budget: Callable[[httpx.BaseTransport], BudgetedTransport], **kwargs: Any):
        super().__init__(**kwargs)
        self._ai_host, self._budget = ai_host, budget
        self._recorder: BudgetedTransport | None = None

    def _transport_for_url(self, url: httpx.URL) -> httpx.BaseTransport:
        transport = super()._transport_for_url(url)
        if url.host != self._ai_host or isinstance(transport, BudgetedTransport):
            return transport
        if self._recorder is None or self._recorder.inner is not transport:
            self._recorder = self._budget(transport)
        return self._recorder


def build_recording_client(*, base_url: str, mode: str, prices_raw: str, provider: str,
                           ledger: Callable[[], AICostLedger], timeout_seconds: float,
                           **client_kwargs: Any) -> RecordingHttpxClient | None:
    """A recording client for the AI host of `base_url`, or None when recording is off (the caller then builds its
    client exactly as before). `client_kwargs` are httpx.Client options, such as auth and timeout."""
    if mode != "record":
        return None
    host = httpx.URL(base_url).host
    prices = parse_price_table(prices_raw)

    def budget(inner: httpx.BaseTransport) -> BudgetedTransport:
        return BudgetedTransport(inner, ai_host=host, prices=prices, ledger=ledger, provider=provider,
                                 timeout_seconds=timeout_seconds)

    return RecordingHttpxClient(ai_host=host, budget=budget, **client_kwargs)


def _json_body(request: httpx.Request) -> dict:
    try:
        body = json.loads(request.content or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def _buffered(response: httpx.Response, request: httpx.Request) -> httpx.Response:
    """Read the whole body (raw bytes, so content-encoding is decoded exactly once) and hand back an equivalent
    response; reading can itself fail, which the caller records as an unknown cost."""
    if response.is_stream_consumed:  # already loaded by the transport below; its content is decoded and cached
        return response
    try:
        raw = b"".join(response.iter_raw())
    finally:
        response.close()
    buffered = httpx.Response(response.status_code, headers=response.headers, stream=httpx.ByteStream(raw),
                              request=request, extensions=response.extensions)
    buffered.read()
    return buffered


def _measure(bound: ModelBound, response: httpx.Response) -> MeasuredUsage:
    try:
        body = response.json()
    except ValueError:
        return MeasuredUsage(None, None, None, None)
    return openai_compatible_usage(bound.price, body.get("usage") if isinstance(body, dict) else None)

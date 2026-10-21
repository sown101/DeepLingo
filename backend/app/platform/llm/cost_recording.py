"""M2.3b: record every HTTP attempt to the AI host in the per-call cost ledger. Measures only: nothing is capped or
blocked, and a ledger failure never stops the request.

Design: docs/product/M2_3_COST_CAPS_DESIGN.md sections 4-6. Only requests made under a `ledger_scope` (region
preparation, video preparation) are recorded; the study session paths wait for M2.3s. Each attempt is its own call:
reserve (the model's configured worst case) -> send -> settle with the measured cost, or with an unknown cost (charged
as the full reservation) when the request failed, the response had no usable usage, or it could not be read.

Calls are recorded WITHOUT a scope row (`scope_id` null, `kind` = the work kind): a measurement scope would need a cap,
and `ensure_ai_budget_scope` keeps the first cap, so a placeholder cap could never be lowered by M2.3c. The scope key
(region or video id) is in the `ai_cost_recorded` log line. Requires migration `ai_cost_ledger_m2_3a` (not applied).
"""
from __future__ import annotations

import json
import logging
import math
from typing import Callable
from uuid import UUID, uuid4

import httpx

from app.platform.llm.cost_context import current_ledger_scope
from app.platform.llm.cost_ledger import (
    AICostLedger,
    ProtocolStats,
    Reservation,
    Settlement,
    reserve_for_recording,
    settle_reliably,
)
from app.platform.llm.pricing import MeasuredUsage, ModelBound, openai_compatible_usage

logger = logging.getLogger(__name__)

# The reservation outlives the request (timeout) with a margin, so a slow settle is not an expiry.
_TTL_MARGIN_SECONDS = 120


class BudgetedTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, *, ai_host: str, prices: dict[str, ModelBound],
                 ledger: Callable[[], AICostLedger], provider: str, timeout_seconds: float):
        self._inner, self._ai_host, self._prices = inner, ai_host, prices
        self._ledger_factory, self._ledger = ledger, None
        self._provider = provider
        self._ttl = min(86400, math.ceil(timeout_seconds) + _TTL_MARGIN_SECONDS)

    def close(self) -> None:
        self._inner.close()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        scope = current_ledger_scope()
        if scope is None or request.url.host != self._ai_host:
            return self._inner.handle_request(request)
        kind, scope_key = scope
        body = _json_body(request)
        model = body.get("model") if isinstance(body.get("model"), str) else None
        bound = self._prices.get(model) if model else None
        reason = ("unpriced_model" if bound is None else "streaming" if body.get("stream") is True else None)
        ledger = self._resolve_ledger() if reason is None else None
        if reason is None and ledger is None:
            reason = "ledger_unavailable"
        if reason is not None:
            logger.warning("ai_cost_unrecorded reason=%s kind=%s scope_key=%s model=%s", reason, kind, scope_key, model)
            return self._inner.handle_request(request)
        call_id = uuid4()
        stats = ProtocolStats()
        reserved = reserve_for_recording(ledger, Reservation(
            id=call_id, scope_id=None, kind=kind, provider=self._provider, model=model,
            price_version=bound.price.price_version, amount_usd=bound.reservation_usd, ttl_seconds=self._ttl),
            stats=stats)
        try:
            response = _buffered(self._inner.handle_request(request), request)
        except Exception as exc:
            # Sent or not, the provider may have billed it: an unknown cost, charged as the reservation.
            self._settle(ledger, call_id, Settlement(actual_usd=None), stats, kind, scope_key, model, reserved,
                         outcome=type(exc).__name__)
            raise
        measured = _measure(bound, response)
        self._settle(ledger, call_id, Settlement(
            actual_usd=measured.cost_usd, http_status=response.status_code, prompt_tokens=measured.prompt_tokens,
            output_tokens=measured.output_tokens, total_tokens=measured.total_tokens),
            stats, kind, scope_key, model, reserved, outcome=str(response.status_code))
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
                scope_key: UUID, model: str, reserved, *, outcome: str) -> None:
        settled = settle_reliably(ledger, call_id, settlement, stats=stats)
        logger.info(
            "ai_cost_recorded call=%s kind=%s scope_key=%s model=%s outcome=%s reserve=%s settle=%s actual_usd=%s"
            " charged_usd=%s bound_violation=%s attempts=%s/%s",
            call_id, kind, scope_key, model, outcome,
            reserved.state if reserved else "unconfirmed",
            settled.state if settled else "left_to_expiry",
            settlement.actual_usd, settled.charged_usd if settled else None,
            settled.bound_violation if settled else None, stats.reserve_attempts, stats.settle_attempts,
        )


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


def recording_mounts(base_url: str, timeout_seconds: float, *, mode: str, prices_raw: str, provider: str,
                     ledger: Callable[[], AICostLedger], limits: httpx.Limits) -> dict[str, httpx.BaseTransport]:
    """httpx mounts that route the AI host through `BudgetedTransport` when recording is on; empty otherwise. A host
    mount outranks scheme-wide (environment proxy) mounts, so no request to the AI host bypasses recording."""
    if mode != "record":
        return {}
    from app.platform.llm.pricing import parse_price_table

    host = httpx.URL(base_url).host
    transport = BudgetedTransport(httpx.HTTPTransport(limits=limits), ai_host=host,
                                  prices=parse_price_table(prices_raw), ledger=ledger, provider=provider,
                                  timeout_seconds=timeout_seconds)
    return {f"all://{host}": transport}

"""M2.3b/M2.3c: the AI cost ledger at the HTTP transport, in two modes. Nothing here calls a model.

- `record` (M2.3b): every HTTP attempt to the AI host of a preparation task is recorded; nothing is refused and a ledger
  failure never stops or fails a request.
- `enforce` (M2.3c): every HTTP attempt of a preparation task reserves its worst case against that task's budget scope
  (region or video) BEFORE it is sent. A refused reservation sends nothing; the task then refuses its remaining requests
  locally. Fail closed: an unpriced or streaming request, a missing ledger, cap or scope, and an unconfirmed reservation
  are all refused, never sent unrecorded.

Design: docs/product/M2_3_COST_CAPS_DESIGN.md sections 4-6. The study session paths wait for M2.3s.

Reservation = the model's input bound plus the OUTPUT the request asks for (`max_tokens`, never more than the priced
maximum). A cost above the reservation is a `bound_violation` and the ledger locks the scope (design section 7: a
reservation cap that detects overrun, not a hard cap).

Ledger time is bounded: each ledger call runs on a helper thread and waits at most `LEDGER_CALL_SECONDS`; the waiting of
one attempt's ledger calls is charged against `LEDGER_ATTEMPT_SECONDS` (the AI request's own time is not charged). At most
`LEDGER_MAX_IN_FLIGHT` ledger RPCs run at once process-wide; a call that finds no free slot is skipped. A call that does
not return in time is an unknown outcome; its thread finishes (or fails) on its own, still holding its slot. The
application's database timeouts are not changed.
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

from app.platform.llm import acceptance
from app.platform.llm.cost_context import ScopeBudget, current_scope_budget
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetMisconfigured,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    AICostLedger,
    LedgerOutcomeUnknown,
    ProtocolStats,
    Reservation,
    Settlement,
    reserve_confirmed,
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
_SCOPE_ATTEMPTS = 3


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

    def ensure_scope(self, kind: str, scope_key: UUID, cap_usd: float) -> UUID:
        return self._run("ensure_scope", self._ledger.ensure_scope, kind, scope_key, cap_usd)

    def reserve(self, reservation: Reservation):
        return self._run("reserve", self._ledger.reserve, reservation)

    def settle(self, call_id: UUID, settlement: Settlement):
        return self._run("settle", self._ledger.settle, call_id, settlement)

    def release(self, call_id: UUID):
        return self._run("release", self._ledger.release, call_id)

    def expire(self, limit: int = 100):
        return self._run("expire", self._ledger.expire, limit)


def reservation_usd(bound: ModelBound, body: dict) -> float:
    """Worst case of one request: the model's input bound plus the output the request asks for, capped at the price
    table's maximum. A request without a usable `max_tokens` is reserved at the table's maximum (the conservative bound)."""
    asked = body.get("max_tokens")
    output = asked if isinstance(asked, int) and not isinstance(asked, bool) and 1 <= asked <= bound.max_output_tokens \
        else bound.max_output_tokens
    return bound.price.worst_case(bound.max_input_tokens, output)


class BudgetedTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, *, ai_host: str, prices: dict[str, ModelBound],
                 ledger: Callable[[], AICostLedger], provider: str, timeout_seconds: float,
                 enforce: bool = False, caps: dict[str, float] | None = None):
        self.inner = inner
        self._ai_host, self._prices = ai_host, prices
        self._ledger_factory, self._ledger = ledger, None
        self._provider = provider
        self._ttl = min(86400, math.ceil(timeout_seconds) + _TTL_MARGIN_SECONDS)
        self._enforce = enforce
        self._caps = caps or {}

    def close(self) -> None:
        self.inner.close()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        scope = current_scope_budget()
        if scope is None or request.url.host != self._ai_host:  # outside any preparation task: not budgeted
            return self.inner.handle_request(request)
        body = _json_body(request)
        model = body.get("model") if isinstance(body.get("model"), str) else None
        bound = self._prices.get(model) if model else None
        reason = ("unpriced_model" if bound is None else "streaming" if body.get("stream") is True else None)
        if self._enforce:
            return self._enforced(request, scope, body, model, bound, reason)
        ledger = self._resolve_ledger() if reason is None and scope.valid else None
        if reason is None and ledger is None:
            reason = "ledger_unavailable" if scope.valid else "invalid_scope"
        if reason is not None:
            logger.warning("ai_cost_unrecorded reason=%s kind=%s model=%s", reason, scope.kind, model)
            return self.inner.handle_request(request)
        call_id = uuid4()
        stats = ProtocolStats()
        bounded = _BoundedLedger(ledger, per_call=LEDGER_CALL_SECONDS, total=LEDGER_ATTEMPT_SECONDS)
        reserved = reserve_for_recording(bounded, Reservation(
            id=call_id, scope_id=None, kind=scope.kind, provider=self._provider, model=model,
            price_version=bound.price.price_version, amount_usd=reservation_usd(bound, body), ttl_seconds=self._ttl,
            work_key=scope.key), stats=stats)
        return self._send_and_settle(request, bounded, call_id, stats, scope, model, bound, reserved)

    def _enforced(self, request: httpx.Request, scope: ScopeBudget, body: dict, model: str | None,
                  bound: ModelBound | None, reason: str | None) -> httpx.Response:
        # Every refusal below happens before the request is sent: nothing is spent on a refused request. Each refusal
        # also stops the task (scope.stop), so the service makes no further AI request and keeps what it has.
        if scope.stopped:
            raise _refusal(scope)
        if not scope.valid:
            scope.mark_stop("configuration")
            raise AIBudgetMisconfigured(f"preparation scope is malformed; the request was not sent")
        if reason is not None:
            scope.mark_stop("configuration")
            raise AIBudgetMisconfigured(f"{reason}: the request cannot be budgeted; it was not sent")
        if scope.kind == acceptance.KIND:  # M1 acceptance run: the guard refuses before any reservation or send
            try:
                acceptance.admit_llm_request(wire_bytes=len(request.content), body=body)
            except acceptance.AcceptanceRefused:
                scope.mark_stop("configuration")
                raise
        ledger = self._resolve_ledger()
        cap = acceptance.cap_usd() if scope.kind == acceptance.KIND else self._caps.get(scope.kind)
        if ledger is None or cap is None:
            scope.mark_stop("configuration")
            raise AIBudgetMisconfigured("ledger or cap unavailable for this scope; the request was not sent")
        bounded = _BoundedLedger(ledger, per_call=LEDGER_CALL_SECONDS, total=LEDGER_ATTEMPT_SECONDS)
        call_id = uuid4()
        stats = ProtocolStats()
        try:
            scope_id = self._scope(bounded, scope, cap)
            reserved = reserve_confirmed(bounded, Reservation(
                id=call_id, scope_id=scope_id, kind=scope.kind, provider=self._provider, model=model,
                price_version=bound.price.price_version, amount_usd=reservation_usd(bound, body), ttl_seconds=self._ttl,
                work_key=scope.key), stats=stats)
        except AIBudgetExhausted:
            scope.mark_stop("exhausted")
            raise
        except AIBudgetScopeLocked:
            scope.mark_stop("locked")
            raise
        except AIBudgetUnavailable:
            scope.mark_stop("unavailable")
            raise
        if scope.kind == acceptance.KIND:
            acceptance.record("reserved", call_id=str(call_id), model=model, wire_bytes=len(request.content),
                              max_tokens=body.get("max_tokens"), amount_usd=reservation_usd(bound, body))
        return self._send_and_settle(request, bounded, call_id, stats, scope, model, bound, reserved)

    def _scope(self, bounded: _BoundedLedger, scope: ScopeBudget, cap: float) -> UUID:
        if scope.scope_id is None:
            for _ in range(_SCOPE_ATTEMPTS):
                try:
                    scope.scope_id = bounded.ensure_scope(scope.kind, scope.key, cap)
                    break
                except LedgerOutcomeUnknown:
                    continue
                except Exception as exc:  # a definite error: fail closed, nothing sent
                    raise AIBudgetUnavailable("budget scope could not be ensured") from exc
            else:
                raise AIBudgetUnavailable("budget scope not confirmed")
        return scope.scope_id

    def _send_and_settle(self, request: httpx.Request, bounded: _BoundedLedger, call_id: UUID, stats: ProtocolStats,
                         scope: ScopeBudget, model: str | None, bound: ModelBound | None, reserved) -> httpx.Response:
        acceptance_run = scope.kind == acceptance.KIND
        if acceptance_run:
            acceptance.record("sent", call_id=str(call_id), model=model)  # before the send: an unjournaled send never happens
        try:
            response = _buffered(self.inner.handle_request(request), request)
        except Exception as exc:
            # Sent or not, the provider may have billed it: an unknown cost, charged as the reservation.
            if acceptance_run:
                acceptance.record("send_error", call_id=str(call_id), error=type(exc).__name__)
            self._settle(bounded, call_id, Settlement(actual_usd=None), stats, scope, model, reserved,
                         outcome=type(exc).__name__)
            raise
        if acceptance_run:
            acceptance.record("answer", call_id=str(call_id), status=response.status_code)
        measured = _measure(bound, response)
        self._settle(bounded, call_id, Settlement(
            actual_usd=measured.cost_usd, http_status=response.status_code, prompt_tokens=measured.prompt_tokens,
            output_tokens=measured.output_tokens, total_tokens=measured.total_tokens),
            stats, scope, model, reserved, outcome=str(response.status_code))
        return response

    def _resolve_ledger(self) -> AICostLedger | None:
        if self._ledger is None:
            try:
                self._ledger = self._ledger_factory()
            except Exception as exc:  # noqa: BLE001 - recording never blocks a request; enforcement fails closed above
                logger.warning("ai_cost_ledger_unavailable error=%s", type(exc).__name__)
                return None
        return self._ledger

    def _settle(self, ledger, call_id: UUID, settlement: Settlement, stats: ProtocolStats, scope: ScopeBudget,
                model: str | None, reserved, *, outcome: str) -> None:
        settled = settle_reliably(ledger, call_id, settlement, stats=stats)
        if scope.kind == acceptance.KIND:
            acceptance.record("settle", call_id=str(call_id), state=settled.state if settled else None,
                              actual_usd=settlement.actual_usd, outcome=outcome)
        logger.info(
            "ai_cost_recorded call=%s kind=%s work_key=%s model=%s outcome=%s reserve=%s settle=%s actual_usd=%s"
            " charged_usd=%s bound_violation=%s attempts=%s/%s",
            call_id, scope.kind, scope.key, model, outcome,
            reserved.state if reserved else "unconfirmed",
            settled.state if settled else "left_to_expiry",
            settlement.actual_usd, settled.charged_usd if settled else None,
            settled.bound_violation if settled else None, stats.reserve_attempts, stats.settle_attempts,
        )


def _refusal(scope: ScopeBudget) -> Exception:
    """The same typed error the task saw when it stopped, so a later request reports the true cause."""
    if scope.stop == "exhausted":
        return AIBudgetExhausted(f"{scope.kind} budget is exhausted; the request was not sent")
    if scope.stop == "locked":
        return AIBudgetScopeLocked(f"{scope.kind} budget is locked; the request was not sent")
    if scope.stop == "unavailable":
        return AIBudgetUnavailable(f"{scope.kind} budget could not be confirmed; the request was not sent")
    return AIBudgetMisconfigured(f"{scope.kind} request cannot be budgeted; the request was not sent")


class RecordingHttpxClient(DefaultHttpxClient):
    """The client the AI SDK uses when recording or enforcing is on. For the AI host it wraps whatever transport httpx
    would choose for that URL (direct, or the environment proxy with NO_PROXY honoured) in `BudgetedTransport`; other
    hosts are not touched. Overriding the selection, not mounting a new transport, keeps every proxy the unrecorded
    client uses."""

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
                           caps: dict[str, float] | None = None, **client_kwargs: Any) -> RecordingHttpxClient | None:
    """A client for the AI host of `base_url` that records (`record`) or enforces (`enforce`); None when the ledger is
    off, so the caller builds its client exactly as before. `client_kwargs` are httpx.Client options."""
    if mode not in ("record", "enforce"):
        return None
    host = httpx.URL(base_url).host
    prices = parse_price_table(prices_raw)

    def budget(inner: httpx.BaseTransport) -> BudgetedTransport:
        return BudgetedTransport(inner, ai_host=host, prices=prices, ledger=ledger, provider=provider,
                                 timeout_seconds=timeout_seconds, enforce=mode == "enforce", caps=caps)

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


def _measure(bound: ModelBound | None, response: httpx.Response) -> MeasuredUsage:
    if bound is None:
        return MeasuredUsage(None, None, None, None)
    try:
        body = response.json()
    except ValueError:
        return MeasuredUsage(None, None, None, None)
    return openai_compatible_usage(bound.price, body.get("usage") if isinstance(body, dict) else None)

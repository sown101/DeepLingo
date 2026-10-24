"""M2.3a: the per-call AI cost ledger (port, PostgreSQL repository and the client side of the protocol).

Not wired into any request path yet: nothing reserves or enforces until a later slice says so. Design:
docs/product/M2_3_COST_CAPS_DESIGN.md sections 5 and 6; SQL: migration `ai_cost_ledger_m2_3a` (draft, not applied).

Client-side rules (design section 5):
- The caller generates the call id before reserving; every RPC is idempotent by it.
- No AI request may be sent without a CONFIRMED reservation. When the reserve outcome stays unknown after its retries,
  the caller releases the id (best effort) and raises `AIBudgetUnavailable` — a temporary failure, not exhaustion.
- A settle whose outcome stays unknown is left to expiry, which charges the full reservation; the learner's result is
  never failed because accounting is late.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

logger = logging.getLogger(__name__)

SCOPE_KINDS = frozenset({"region_preparation", "video_preparation", "acceptance_run"})
CALL_STATES = frozenset({"reserved", "settled", "released", "expired"})


class AIBudgetError(Exception):
    """Base of the typed outcomes a caller must handle explicitly (never `unknown_failure`)."""


class AIBudgetExhausted(AIBudgetError):
    """The reservation would pass the scope's cap: the request must not be sent."""


class AIBudgetIdConflict(AIBudgetError):
    """A call id was reused for a different request: a programming error, never retried."""


class AIBudgetScopeLocked(AIBudgetError):
    """A call of this scope cost more than its reservation; nothing more is reserved until reviewed."""


class AIBudgetUnavailable(AIBudgetError):
    """The ledger could not confirm a reservation; temporary, the request was not sent."""


class AIBudgetMisconfigured(AIBudgetError):
    """A request that cannot be budgeted at all (unpriced model, streaming, invalid scope, missing cap or ledger).
    A configuration fault, not a transient one: retrying the same work will be refused the same way."""


class LedgerOutcomeUnknown(Exception):
    """The RPC may or may not have committed (lost response, timeout): retry with the same id."""


@dataclass(frozen=True)
class CostCall:
    id: UUID
    scope_id: UUID | None
    state: str
    reserved_usd: float
    charged_usd: float
    actual_usd: float | None = None
    late_actual_usd: float | None = None
    bound_violation: bool = False
    settle_conflict: bool = False

    @classmethod
    def from_row(cls, row: dict) -> "CostCall":
        if row.get("state") not in CALL_STATES:
            raise ValueError("unexpected AI cost call state")
        number = lambda key: None if row.get(key) is None else float(row[key])  # noqa: E731
        return cls(id=UUID(str(row["id"])), scope_id=UUID(str(row["scope_id"])) if row.get("scope_id") else None,
                   state=row["state"], reserved_usd=float(row["reserved_usd"]), charged_usd=float(row["charged_usd"]),
                   actual_usd=number("actual_usd"), late_actual_usd=number("late_actual_usd"),
                   bound_violation=bool(row.get("bound_violation")), settle_conflict=bool(row.get("settle_conflict")))


@dataclass(frozen=True)
class Reservation:
    id: UUID
    scope_id: UUID | None
    kind: str
    provider: str
    model: str
    price_version: str
    amount_usd: float
    ttl_seconds: int
    # M2.3b: the region or video a recorded call is spent on (null for budget-scoped calls). Stored, never a cap.
    work_key: UUID | None = None

    def __post_init__(self):
        if not (isinstance(self.amount_usd, (int, float)) and math.isfinite(self.amount_usd)
                and 0 < self.amount_usd < 1000):
            raise ValueError("a reservation amount must be finite, positive and below 1000 USD")
        if not 1 <= self.ttl_seconds <= 86400:
            raise ValueError("a reservation lifetime must be 1..86400 seconds")


@dataclass(frozen=True)
class Settlement:
    actual_usd: float | None
    http_status: int | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class AICostLedger(Protocol):
    def ensure_scope(self, kind: str, scope_key: UUID, cap_usd: float) -> UUID: ...

    def reserve(self, reservation: Reservation) -> CostCall: ...

    def settle(self, call_id: UUID, settlement: Settlement) -> CostCall: ...

    def release(self, call_id: UUID) -> CostCall | None: ...

    def expire(self, limit: int = 100) -> int: ...


_TYPED = {"DL101": AIBudgetExhausted, "DL102": AIBudgetIdConflict, "DL103": AIBudgetScopeLocked}
# Errors the database raised after reading the request: definite, not worth a retry.
_DEFINITE = {"22023", "42501", "PGRST202", "PGRST301"}


class SupabaseAICostLedger:
    """RPC adapter. Typed refusals map to `AIBudgetError`s; anything whose commit is uncertain is
    `LedgerOutcomeUnknown`, so the protocol helpers retry with the same id."""

    def __init__(self, client: Any):
        self.client = client

    def _rpc(self, name: str, params: dict) -> Any:
        try:
            return self.client.schema("v3").rpc(name, params).execute().data
        except Exception as exc:
            code = str(getattr(exc, "code", "") or "")
            if code in _TYPED:
                raise _TYPED[code](name) from exc
            if code in _DEFINITE:
                raise
            raise LedgerOutcomeUnknown(name) from exc

    def ensure_scope(self, kind: str, scope_key: UUID, cap_usd: float) -> UUID:
        if kind not in SCOPE_KINDS:
            raise ValueError("unknown AI budget scope kind")
        row = self._rpc("ensure_ai_budget_scope", {"p_kind": kind, "p_scope_key": str(scope_key), "p_cap_usd": cap_usd})
        return UUID(str(row["id"]))

    def reserve(self, reservation: Reservation) -> CostCall:
        return CostCall.from_row(self._rpc("reserve_ai_budget", {
            "p_id": str(reservation.id), "p_scope_id": str(reservation.scope_id) if reservation.scope_id else None,
            "p_kind": reservation.kind, "p_provider": reservation.provider, "p_model": reservation.model,
            "p_price_version": reservation.price_version, "p_amount_usd": reservation.amount_usd,
            "p_ttl_seconds": reservation.ttl_seconds,
            "p_work_key": str(reservation.work_key) if reservation.work_key else None}))

    def settle(self, call_id: UUID, settlement: Settlement) -> CostCall:
        actual = settlement.actual_usd
        if actual is not None and not (math.isfinite(actual) and actual >= 0):
            actual = None  # an impossible cost is an unknown cost
        return CostCall.from_row(self._rpc("settle_ai_budget", {
            "p_id": str(call_id), "p_actual_usd": actual, "p_http_status": settlement.http_status,
            "p_prompt_tokens": settlement.prompt_tokens, "p_output_tokens": settlement.output_tokens,
            "p_total_tokens": settlement.total_tokens}))

    def release(self, call_id: UUID) -> CostCall | None:
        row = self._rpc("release_ai_budget", {"p_id": str(call_id)})
        return CostCall.from_row(row) if row else None

    def expire(self, limit: int = 100) -> int:
        return int(self._rpc("expire_ai_budget", {"p_limit": limit}) or 0)


@dataclass
class ProtocolStats:
    """What the helpers saw; for logs and tests, never for accounting."""

    reserve_attempts: int = 0
    settle_attempts: int = 0
    released_after_unknown: bool = False
    settle_left_to_expiry: bool = False
    notes: list[str] = field(default_factory=list)


def reserve_confirmed(ledger: AICostLedger, reservation: Reservation, *, attempts: int = 3,
                      stats: ProtocolStats | None = None) -> CostCall:
    """Return a CONFIRMED `reserved` call, or raise. The caller sends the AI request only after this returns."""
    stats = stats or ProtocolStats()
    for _ in range(attempts):
        stats.reserve_attempts += 1
        try:
            call = ledger.reserve(reservation)
        except LedgerOutcomeUnknown:
            continue
        except AIBudgetError:
            raise
        except Exception as exc:
            # A definite database error (permissions, invalid argument): nothing was reserved, so nothing is sent.
            logger.warning("ai_cost_reserve_failed call=%s error=%s", reservation.id, type(exc).__name__)
            raise AIBudgetUnavailable(str(reservation.id)) from exc
        if call.state == "expired":
            # Our own earlier attempt landed but its time ran out before we learned of it: charged in full, not sent.
            raise AIBudgetUnavailable(str(reservation.id))
        if call.state != "reserved":
            # An id already settled or released must never be used to send a new request.
            raise AIBudgetIdConflict(f"call {reservation.id} is already {call.state}")
        return call
    try:
        ledger.release(reservation.id)
        stats.released_after_unknown = True
    except Exception:  # any failure: the reservation (if any) expires and is charged in full
        stats.notes.append("release outcome unknown: the reservation (if any) expires and is charged in full")
    logger.warning("ai_cost_reserve_unconfirmed call=%s", reservation.id)
    raise AIBudgetUnavailable(str(reservation.id))


def reserve_for_recording(ledger: AICostLedger, reservation: Reservation, *, attempts: int = 3,
                          stats: ProtocolStats | None = None) -> CostCall | None:
    """M2.3b (record, no cap): reserve with retries on the same id but NEVER block the request and never release,
    because the request is sent whatever happens. Returns the call, or None when the outcome stayed unknown or failed;
    the caller still settles the same id afterwards, which settles a reservation that did land unseen."""
    stats = stats or ProtocolStats()
    for _ in range(attempts):
        stats.reserve_attempts += 1
        try:
            return ledger.reserve(reservation)
        except LedgerOutcomeUnknown:
            continue
        except Exception as exc:  # a definite refusal or error: nothing to record, the request still goes out
            stats.notes.append(type(exc).__name__)
            break
    logger.warning("ai_cost_record_reserve_unconfirmed call=%s", reservation.id)
    return None


def settle_reliably(ledger: AICostLedger, call_id: UUID, settlement: Settlement, *, attempts: int = 3,
                    stats: ProtocolStats | None = None) -> CostCall | None:
    """Settle with retries on the same id. When the outcome stays unknown, return None: the reservation expires and
    is charged in full. Never raises for accounting problems after the AI request was sent."""
    stats = stats or ProtocolStats()
    for _ in range(attempts):
        stats.settle_attempts += 1
        try:
            return ledger.settle(call_id, settlement)
        except LedgerOutcomeUnknown:
            continue
        except Exception as exc:
            # Any other failure (typed refusal, permissions, invalid argument, a bug): the AI result is already
            # in hand, so accounting never fails it; the reservation expires and is charged in full.
            stats.notes.append(type(exc).__name__)
            break
    stats.settle_left_to_expiry = True
    logger.warning("ai_cost_settle_unconfirmed call=%s", call_id)
    return None

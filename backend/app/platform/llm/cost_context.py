"""M2.3b/M2.3c: which budgeted piece of work an AI request belongs to, and whether its budget has stopped it.

Kept apart from `usage.py`: that scope feeds the `llm_usage` log line read by the pilot report, whose kinds must not
change. Only region preparation and video preparation set a ledger scope; the study session (M2.3s) is not decided.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator
from uuid import UUID

from app.platform.llm.cost_ledger import SCOPE_KINDS

logger = logging.getLogger(__name__)


@dataclass
class ScopeBudget:
    """The state of one preparation task, shared by every AI request the task makes.

    A task inside a preparation scope is always budgeted: `valid` is False when its scope is malformed, and that is a
    refusal in enforce mode, never a pass-through. `scope_id` caches the ledger scope (one ensure call per task).
    `stop` is the first reason the task must make no more AI requests: "exhausted" or "locked" (the budget refused),
    "unavailable" (the ledger could not confirm a reservation; a retry may succeed), or "configuration" (a request that
    cannot be budgeted). It is sticky for the rest of the task; the service stops calling and keeps what it has."""

    kind: str
    key: UUID | None
    valid: bool = True
    scope_id: UUID | None = None
    stop: str | None = None

    @property
    def stopped(self) -> bool:
        # A malformed scope stops nothing by itself: enforcement turns it into a stop when a request arrives.
        return self.stop is not None

    def mark_stop(self, reason: str) -> None:
        if self.stop is None:
            self.stop = reason


_LEDGER_SCOPE: ContextVar[ScopeBudget | None] = ContextVar("ai_cost_ledger_scope", default=None)
# M1 acceptance run (acceptance.py): the scope of an isolated acceptance runtime. Set only by configuration; None otherwise.
_ACCEPTANCE_SCOPE: ScopeBudget | None = None


@contextmanager
def ledger_scope(kind: str, scope_key: UUID) -> Iterator[ScopeBudget]:
    """Puts a preparation task inside its budget scope. A malformed scope is still a preparation task: the state is
    marked invalid, so enforcement refuses its requests instead of letting them through unbudgeted."""
    valid = kind in SCOPE_KINDS and isinstance(scope_key, UUID)
    if not valid:
        logger.warning("ai_cost_ledger_scope_invalid kind=%s", kind)
    state = ScopeBudget(kind=kind, key=scope_key if valid else None, valid=valid)
    token = _LEDGER_SCOPE.set(state)
    try:
        yield state
    finally:
        _LEDGER_SCOPE.reset(token)


def current_ledger_scope() -> tuple[str, UUID] | None:
    """The valid scope of the running task, for logs and the record mode; None outside a task or for a malformed one."""
    state = _LEDGER_SCOPE.get()
    return (state.kind, state.key) if state is not None and state.valid else None


def set_acceptance_scope(scope: ScopeBudget | None) -> None:
    """The scope of an isolated acceptance runtime: while it is set, it is the scope of every request in the process."""
    global _ACCEPTANCE_SCOPE
    _ACCEPTANCE_SCOPE = scope


def current_scope_budget() -> ScopeBudget | None:
    # While the acceptance run is on, its one scope covers every request of the runtime, including a worker task that set its
    # own preparation scope: a task's cap must never let a request escape the run's cap.
    if _ACCEPTANCE_SCOPE is not None:
        return _ACCEPTANCE_SCOPE
    return _LEDGER_SCOPE.get()

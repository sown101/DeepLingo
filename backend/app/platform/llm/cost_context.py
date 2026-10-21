"""M2.3b/M2.3c: which budgeted piece of work an AI request belongs to, and what the ledger has decided for it.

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
    """The state of one preparation task's budget scope, shared by every AI request the task makes.

    `scope_id` is the ledger scope once it exists (cached so a task makes one ensure call). `refusal` is set when the
    ledger refused a reservation for this scope (exhausted, locked, or unavailable); every later request of the task
    is then refused locally, before any RPC or AI call. Enforcement reads it; record mode never sets it."""

    kind: str
    key: UUID
    scope_id: UUID | None = None
    refusal: str | None = None


_LEDGER_SCOPE: ContextVar[ScopeBudget | None] = ContextVar("ai_cost_ledger_scope", default=None)


@contextmanager
def ledger_scope(kind: str, scope_key: UUID) -> Iterator[ScopeBudget | None]:
    """Yields the scope's state, or None when the scope is invalid. An invalid scope is logged and nothing inside it is
    recorded or enforced: measurement never fails the work by itself."""
    valid = kind in SCOPE_KINDS and isinstance(scope_key, UUID)
    if not valid:
        logger.warning("ai_cost_ledger_scope_invalid kind=%s", kind)
    state = ScopeBudget(kind=kind, key=scope_key) if valid else None
    token = _LEDGER_SCOPE.set(state)
    try:
        yield state
    finally:
        _LEDGER_SCOPE.reset(token)


def current_ledger_scope() -> tuple[str, UUID] | None:
    state = _LEDGER_SCOPE.get()
    return (state.kind, state.key) if state is not None else None


def current_scope_budget() -> ScopeBudget | None:
    return _LEDGER_SCOPE.get()

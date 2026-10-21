"""M2.3b: which budgeted piece of work an AI request belongs to, for the per-call cost ledger.

Kept apart from `usage.py`: that scope feeds the `llm_usage` log line read by the pilot report, whose kinds must not
change. Only region preparation and video preparation set a ledger scope; the study session (M2.3s) is not decided.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator
from uuid import UUID

from app.platform.llm.cost_ledger import SCOPE_KINDS

logger = logging.getLogger(__name__)

_LEDGER_SCOPE: ContextVar[tuple[str, UUID] | None] = ContextVar("ai_cost_ledger_scope", default=None)


@contextmanager
def ledger_scope(kind: str, scope_key: UUID) -> Iterator[None]:
    """Measurement never fails the work: an invalid scope is logged and nothing inside it is recorded."""
    valid = kind in SCOPE_KINDS and isinstance(scope_key, UUID)
    if not valid:
        logger.warning("ai_cost_ledger_scope_invalid kind=%s", kind)
    token = _LEDGER_SCOPE.set((kind, scope_key) if valid else None)
    try:
        yield
    finally:
        _LEDGER_SCOPE.reset(token)


def current_ledger_scope() -> tuple[str, UUID] | None:
    return _LEDGER_SCOPE.get()

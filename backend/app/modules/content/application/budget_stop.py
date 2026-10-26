"""M2.3c: a preparation task that its cost budget has stopped makes no further AI request.

The service keeps the results it already has (a partial "ready" when some are usable) and does not raise for the stop:
the stop is recorded on the task's budget state, and the worker reads it to name the failure. Stopping on a budget
refusal is not a learner-facing failure, so it must not fail the whole preparation.
"""
from __future__ import annotations

from app.platform.llm.cost_context import current_scope_budget
from app.platform.llm.cost_ledger import AIBudgetError
from app.platform.llm.port import LLMProviderFailureCategory

_BUDGET_CATEGORIES = frozenset({
    LLMProviderFailureCategory.BUDGET_EXHAUSTED,
    LLMProviderFailureCategory.BUDGET_UNAVAILABLE,
})


def budget_stopped() -> bool:
    """True once this task's budget has refused a request, or its scope is malformed: no more AI requests."""
    scope = current_scope_budget()
    return scope is not None and scope.stopped


def stopped_by_budget(error: BaseException) -> bool:
    """True when a budget refusal (typed, or a provider error in a budget category) is on the cause chain."""
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, AIBudgetError) or getattr(current, "category", None) in _BUDGET_CATEGORIES:
            return True
        current = current.__cause__
    return False

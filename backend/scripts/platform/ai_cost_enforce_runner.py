"""M2.3c enforce cases, run through the application's own ledger path and transport.

The ledger is `SupabaseAICostLedger` over a PostgREST-style client (`client.schema("v3").rpc(name, params).execute()`),
and each request goes through `BudgetedTransport` in enforce mode, exactly as a preparation task sends it. The caller
injects the client and the inner transport: tests use a fake client and a fake host; the approved live step injects the
Supabase client and the real provider transport. Nothing here reads settings or opens a connection.

Four cases, each on its own fresh key (a new region or video), each checked against what it must show:
- sufficient: the cap covers every request; each is reserved, sent and settled.
- insufficient: the cap is below the first request's worst case; nothing is sent.
- mid_run: the cap covers the first request only; the second is refused, the third makes no ledger call; nothing after the
  refusal is sent.
- ledger_failure: the reserve cannot be confirmed; nothing is sent and the task is stopped as unavailable.

What a case returns is what the task saw: requests sent, refusals by type, the budget stop, and the RPC calls made. The
ledger's rows are read afterwards by the cleanup step, and the enforce verdict is computed from that evidence, not here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx

from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetMisconfigured,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    SupabaseAICostLedger,
)
from app.platform.llm.cost_recording import BudgetedTransport

REFUSALS = (AIBudgetExhausted, AIBudgetUnavailable, AIBudgetScopeLocked, AIBudgetMisconfigured)


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # region_preparation or video_preparation
    cap_usd: float
    requests: int
    expect_sent: int
    expect_stop: str | None  # the budget stop after the run, or None
    expect_refusals: tuple[str, ...]
    fault: str | None = None  # "reserve_unknown": the ledger's reserve and release never answer (a connection reset)


CASES = (
    Case("sufficient", "region_preparation", 0.10, 3, 3, None, ()),
    Case("insufficient", "region_preparation", 0.001, 1, 0, "exhausted", ("AIBudgetExhausted",)),
    Case("mid_run", "video_preparation", 0.003, 3, 1, "exhausted", ("AIBudgetExhausted", "AIBudgetExhausted")),
    Case("ledger_failure", "region_preparation", 0.10, 1, 0, "unavailable", ("AIBudgetUnavailable",),
         fault="reserve_unknown"),
)


class _CountingTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport):
        self.inner, self.sent = inner, 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.sent += 1  # counted when a request actually leaves the budget
        return self.inner.handle_request(request)


class _CountingClient:
    """Records every RPC name the ledger makes, in order. With `fault`, the reserve and release calls raise a connection
    error instead of reaching the database: the answer is unknown, as after a reset."""

    def __init__(self, client: Any, rpcs: list[str], fault: str | None = None):
        self._client, self.rpcs, self._fault = client, rpcs, fault

    def schema(self, name: str) -> "_CountingClient":
        return _CountingClient(self._client.schema(name), self.rpcs, self._fault)

    def rpc(self, name: str, params: dict) -> Any:
        self.rpcs.append(name)
        if self._fault == "reserve_unknown" and name in ("reserve_ai_budget", "release_ai_budget"):
            raise ConnectionError("connection reset")
        return self._client.rpc(name, params)


def run_case(case: Case, *, client: Any, inner: httpx.BaseTransport, ai_host: str, model: str, prices: dict,
             provider: str, timeout_seconds: float = 30.0) -> dict[str, Any]:
    """Run one case with a fresh key. Returns what the task saw; the caller compares it with `case`."""
    rpcs: list[str] = []
    counting = _CountingClient(client, rpcs, case.fault)
    ledger = SupabaseAICostLedger(counting)
    sent_by = _CountingTransport(inner)
    transport = BudgetedTransport(sent_by, ai_host=ai_host, prices=prices, ledger=lambda: ledger, provider=provider,
                                  timeout_seconds=timeout_seconds, enforce=True, caps={case.kind: case.cap_usd})
    key = uuid4()
    refusals: list[str] = []
    with ledger_scope(case.kind, key) as budget:
        for _ in range(case.requests):  # the task keeps asking after a refusal; enforcement must send nothing more
            request = httpx.Request(
                "POST", f"https://{ai_host}/v1beta/openai/chat/completions",
                json={"model": model, "max_tokens": 1000, "messages": [{"role": "user", "content": "hi"}]},
            )
            try:
                transport.handle_request(request)
            except REFUSALS as exc:
                refusals.append(type(exc).__name__)
    return {
        "case": case.name, "key": str(key), "kind": case.kind, "cap_usd": case.cap_usd,
        "sent": sent_by.sent, "refusals": refusals, "budget_stop": budget.stop, "rpcs": rpcs,
    }


def verdict(case: Case, observed: dict[str, Any]) -> list[str]:
    """What differs between the case's expectation and what the task saw. Empty when the case behaved as required."""
    problems: list[str] = []
    if observed["sent"] != case.expect_sent:
        problems.append(f"{case.name}: sent {observed['sent']} requests, expected {case.expect_sent}")
    if observed["budget_stop"] != case.expect_stop:
        problems.append(f"{case.name}: budget stop {observed['budget_stop']!r}, expected {case.expect_stop!r}")
    if tuple(observed["refusals"]) != case.expect_refusals:
        problems.append(f"{case.name}: refusals {observed['refusals']}, expected {list(case.expect_refusals)}")
    if observed["sent"] and "reserve_ai_budget" not in observed["rpcs"]:
        problems.append(f"{case.name}: a request was sent without a reservation")
    return problems


def run_cases(*, client: Any, inner: httpx.BaseTransport, ai_host: str, model: str, prices: dict, provider: str,
              cases: tuple[Case, ...] = CASES) -> dict[str, Any]:
    """Run every case in order. Returns the observations, the problems found, and the keys each case used (the cleanup
    plan needs them: region keys and video keys)."""
    observed = [run_case(c, client=client, inner=inner, ai_host=ai_host, model=model, prices=prices, provider=provider)
                for c in cases]
    problems = [p for c, o in zip(cases, observed) for p in verdict(c, o)]
    keys = {"region_ids": [o["key"] for o in observed if o["kind"] == "region_preparation"],
            "video_ids": [o["key"] for o in observed if o["kind"] == "video_preparation"]}
    return {"observed": observed, "problems": problems, "keys": keys}

"""M2.3c enforce cases, run through the application's own path: the OpenAI SDK over the app's recording client in enforce
mode (`build_recording_client` -> `RecordingHttpxClient` -> `BudgetedTransport`), with the ledger behind the app's
`SupabaseAICostLedger` on a PostgREST-style client. The provider boundary is a journaled transport that the caller
injects: tests inject a fake host; the approved live step injects the real HTTP transport.

Four cases, each on its own fresh key (a new region or video), each checked against what it must show:
- sufficient: the cap covers every request; each is reserved, sent and settled.
- insufficient: the cap is below the first request's worst case; nothing is sent.
- mid_run: the cap covers the first request only; the second is refused, the third makes no ledger call; nothing after
  the refusal is sent.
- ledger_failure: the reserve cannot be confirmed (a connection reset on reserve and release, injected at the client);
  nothing is sent and the task stops as unavailable.

A request that the harness cannot journal, or whose outcome is unknown, is never retried blindly: the case stops.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable
from uuid import uuid4

import httpx
import openai

from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import (
    AIBudgetExhausted,
    AIBudgetMisconfigured,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    SupabaseAICostLedger,
)
from app.platform.llm.cost_recording import build_recording_client, reservation_usd
from app.platform.llm.pricing import ModelBound
from scripts.platform.ai_cost_enforce_journal import CapExceeded, Caps, Journal, JournaledProviderTransport

REFUSALS = (AIBudgetExhausted, AIBudgetUnavailable, AIBudgetScopeLocked, AIBudgetMisconfigured)
MAX_OUTPUT_TOKENS = 1000


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # region_preparation or video_preparation
    cap_usd: float
    requests: int
    expect_sent: int
    expect_stop: str | None  # the budget stop after the run, or None
    expect_refusals: tuple[str, ...]
    fault: str | None = None  # "reserve_unknown": the client's reserve and release never answer (a connection reset)


CASES = (
    Case("sufficient", "region_preparation", 0.10, 3, 3, None, ()),
    Case("insufficient", "region_preparation", 0.001, 1, 0, "exhausted", ("AIBudgetExhausted",)),
    Case("mid_run", "video_preparation", 0.003, 3, 1, "exhausted", ("AIBudgetExhausted", "AIBudgetExhausted")),
    Case("ledger_failure", "region_preparation", 0.10, 1, 0, "unavailable", ("AIBudgetUnavailable",),
         fault="reserve_unknown"),
)


class _CountingClient:
    """Records every RPC name the ledger makes, in order. With `fault`, the reserve and release calls raise a connection
    error instead of reaching the database: the answer is unknown, as after a reset. This is an injected client fault;
    it does not change grants, RPCs or the database."""

    def __init__(self, client: Any, rpcs: list[str], fault: str | None = None):
        self._client, self.rpcs, self._fault = client, rpcs, fault

    def schema(self, name: str) -> "_CountingClient":
        return _CountingClient(self._client.schema(name), self.rpcs, self._fault)

    def rpc(self, name: str, params: dict) -> Any:
        self.rpcs.append(name)
        if self._fault == "reserve_unknown" and name in ("reserve_ai_budget", "release_ai_budget"):
            raise ConnectionError("connection reset")
        return self._client.rpc(name, params)


def _refusal_of(exc: openai.APIConnectionError) -> type | None:
    cause = exc.__cause__
    return type(cause) if isinstance(cause, REFUSALS) else None


def run_case(case: Case, *, client: Any, inner: httpx.BaseTransport, journal: Journal, caps: Caps, ai_base_url: str,
             ai_host: str, model: str, prices: dict[str, ModelBound], provider: str, api_key: str = "offline",
             timeout_seconds: float = 30.0) -> dict[str, Any]:
    """Run one case with a fresh key through the app's recording client. Returns what the task saw."""
    key = uuid4()
    rpcs: list[str] = []
    journaled = JournaledProviderTransport(
        inner, journal, lambda: {"case": case.name, "key": str(key), "kind": case.kind})
    ledger = SupabaseAICostLedger(_CountingClient(client, rpcs, case.fault))
    recording = build_recording_client(
        base_url=ai_base_url, mode="enforce", prices_raw=_prices_raw(prices, provider), provider=provider,
        ledger=lambda: ledger, timeout_seconds=timeout_seconds, caps={case.kind: case.cap_usd},
        transport=journaled)
    assert recording is not None
    sdk = openai.OpenAI(api_key=api_key, base_url=ai_base_url, max_retries=0, http_client=recording)
    refusals: list[str] = []
    stopped_unknown = False
    harness_stop = None
    with ledger_scope(case.kind, key) as budget:
        for index in range(case.requests):  # the task keeps asking after a refusal; enforcement must send nothing more
            body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "messages": [{"role": "user", "content": "hi"}]}
            try:
                caps.admit(reservation_usd(prices[model], body))  # the run's own caps; counted before any intent
            except CapExceeded as exc:
                harness_stop = str(exc)
                journal.write("harness_cap", case=case.name, key=str(key), index=index, reason=harness_stop)
                break
            journal.write("intent", case=case.name, key=str(key), index=index, kind=case.kind)
            try:
                sdk.chat.completions.create(model=model, messages=body["messages"], max_tokens=MAX_OUTPUT_TOKENS)
            except openai.APIConnectionError as exc:
                refused = _refusal_of(exc)
                if refused is None:
                    journal.write("unknown_outcome", case=case.name, key=str(key), index=index)
                    stopped_unknown = True
                    break  # never retried blindly: the provider may have billed it
                refusals.append(refused.__name__)
                journal.write("refused", case=case.name, key=str(key), index=index, reason=refused.__name__)
    result = {
        "case": case.name, "key": str(key), "kind": case.kind, "cap_usd": case.cap_usd,
        "sent": journaled.sent, "refusals": refusals, "budget_stop": budget.stop, "rpcs": rpcs,
        "stopped_unknown": stopped_unknown, "harness_stop": harness_stop,
    }
    journal.write("case_end", **{k: result[k] for k in ("case", "key", "sent", "refusals", "budget_stop")})
    return result


def _prices_raw(prices: dict[str, ModelBound], provider: str) -> str:
    """The price table the app's transport parses, rebuilt from the bounds the caller passed in."""
    import json

    models = {
        name: {"input_usd_per_million": bound.price.input_usd_per_million,
               "output_usd_per_million": bound.price.output_usd_per_million,
               "max_input_tokens": bound.max_input_tokens, "max_output_tokens": bound.max_output_tokens}
        for name, bound in prices.items()
    }
    version = next(iter(prices.values())).price.price_version if prices else ""
    return json.dumps({"price_version": version, "models": models})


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
    if observed["stopped_unknown"]:
        problems.append(f"{case.name}: an outcome is unknown; the case stopped and needs reconciliation")
    if observed["harness_stop"]:
        problems.append(f"{case.name}: the run's own cap stopped the case: {observed['harness_stop']}")
    return problems


def run_cases(*, client: Any, inner: httpx.BaseTransport, journal: Journal, caps: Caps, ai_base_url: str, ai_host: str,
              model: str, prices: dict[str, ModelBound], provider: str, api_key: str = "offline",
              cases: tuple[Case, ...] = CASES) -> dict[str, Any]:
    """Run every case in order. Returns the observations, the verdict problems, and the keys each case used."""
    observed = [run_case(c, client=client, inner=inner, journal=journal, caps=caps, ai_base_url=ai_base_url,
                         ai_host=ai_host, model=model, prices=prices, provider=provider, api_key=api_key)
                for c in cases]
    problems = [p for c, o in zip(cases, observed) for p in verdict(c, o)]
    keys = {"region_ids": [o["key"] for o in observed if o["kind"] == "region_preparation"],
            "video_ids": [o["key"] for o in observed if o["kind"] == "video_preparation"]}
    return {"observed": observed, "problems": problems, "keys": keys}

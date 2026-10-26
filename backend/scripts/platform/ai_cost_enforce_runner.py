"""M2.3c enforce cases, run through the application's own path: the OpenAI SDK over the app's recording client in enforce
mode (`build_recording_client` -> `RecordingHttpxClient` -> `BudgetedTransport`), with the ledger behind the app's
`SupabaseAICostLedger` on a PostgREST-style client. The provider boundary is a journaled transport the caller injects.

Four cases, each on its own key chosen BEFORE any database write (the caller saves the keys first):
- sufficient: the cap covers every request; each is reserved, attempted and settled.
- insufficient: the cap is below the first request's worst case; nothing is attempted.
- mid_run: the cap is exactly one request's worst case (plus 1e-8). The first request is attempted and settled; the second
  reservation then needs more than the cap as soon as the first settled with any positive cost. The result depends on
  the cost being positive, not on a fixed token count.
- ledger_failure: the reserve is not confirmed (the database replies with a connection-level error); nothing is attempted.

Rules that stop the whole run, not only the case:
- an outcome that is not clear (any error after an attempt that is not a budget refusal) stops the run; no later case is
  started and nothing is retried blindly.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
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
from scripts.platform.ai_cost_enforce_journal import (
    BoundaryRefused,
    CapExceeded,
    Caps,
    Journal,
    JournaledProviderTransport,
    ProviderBudget,
)
from scripts.platform.ai_cost_enforce_package import (
    REQUEST_MAX_TOKENS,
    assert_prompt_within_bound,
    messages,
    provider_budget,
)

REFUSALS = (AIBudgetExhausted, AIBudgetUnavailable, AIBudgetScopeLocked, AIBudgetMisconfigured, BoundaryRefused)
MAX_OUTPUT_TOKENS = REQUEST_MAX_TOKENS
ONE_RESERVATION_MARGIN = 1e-8  # the smallest amount the ledger's numeric(14, 8) can hold above one reservation


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # region_preparation or video_preparation
    cap_usd: float | None  # None: exactly one worst-case reservation plus ONE_RESERVATION_MARGIN (computed per run)
    requests: int
    expect_sent: int
    expect_stop: str | None  # the budget stop after the run, or None
    expect_refusals: tuple[str, ...]
    fault: str | None = None  # "reserve_unknown": the client's reserve and release never answer (a connection reset)


CASES = (
    Case("sufficient", "region_preparation", 0.10, 3, 3, None, ()),
    Case("insufficient", "region_preparation", 0.001, 1, 0, "exhausted", ("AIBudgetExhausted",)),
    Case("mid_run", "video_preparation", None, 3, 1, "exhausted", ("AIBudgetExhausted", "AIBudgetExhausted")),
    Case("ledger_failure", "region_preparation", 0.10, 1, 0, "unavailable", ("AIBudgetUnavailable",),
         fault="reserve_unknown"),
)


RPC_FIELDS = {
    "ensure_ai_budget_scope": ("p_kind", "p_scope_key", "p_cap_usd"),
    "reserve_ai_budget": ("p_id", "p_scope_id", "p_kind", "p_provider", "p_model", "p_price_version", "p_amount_usd",
                          "p_work_key"),
    "settle_ai_budget": ("p_id", "p_actual_usd", "p_http_status", "p_prompt_tokens", "p_output_tokens", "p_total_tokens"),
    "release_ai_budget": ("p_id",),
}
RPC_KIND = {"ensure_ai_budget_scope": "ensure", "reserve_ai_budget": "reserve", "settle_ai_budget": "settle",
            "release_ai_budget": "release"}


class _CountingClient:
    """The client the ledger uses. It journals each RPC: `rpc_<kind>_begin` with the values sent (before the call) and
    `rpc_<kind>_ok` (with the row returned) or `rpc_<kind>_error` (with the error class). With `fault`, the reserve and
    release calls raise a connection error before reaching the database: an injected client fault, which does not change
    grants, RPCs or the database and does not prove a PostgREST outage."""

    def __init__(self, client: Any, rpcs: list[str], fault: str | None = None, *, journal: Journal | None = None,
                 context: Callable[[], dict[str, Any]] | None = None, correlation: dict[str, Any] | None = None):
        self._client, self.rpcs, self._fault = client, rpcs, fault
        self._journal, self._context = journal, context or (lambda: {})
        # The reservation the ledger last confirmed for this case. The provider boundary reads it when an attempt is
        # journaled, so the attempt carries the id of the call it was made under.
        self._correlation = correlation if correlation is not None else {}

    def schema(self, name: str) -> "_CountingClient":
        return _CountingClient(self._client.schema(name), self.rpcs, self._fault, journal=self._journal,
                               context=self._context, correlation=self._correlation)

    def rpc(self, name: str, params: dict) -> Any:
        self.rpcs.append(name)
        sent = {k: params.get(k) for k in RPC_FIELDS.get(name, ())}
        kind = RPC_KIND.get(name, name)
        if self._journal is not None:
            self._journal.write(f"rpc_{kind}_begin", rpc=name, **self._context(), **{k: str(v) if v is not None else None
                                                                              for k, v in sent.items()})
        ident = sent.get("p_id")
        if self._fault == "reserve_unknown" and name in ("reserve_ai_budget", "release_ai_budget"):
            if self._journal is not None:
                self._journal.write(f"rpc_{kind}_error", rpc=name, p_id=ident, error="ConnectionError", code=None,
                                    **self._context())
            self._correlation["call_id"] = None
            raise ConnectionError("connection reset")
        try:  # some clients raise while the call is built, others while it executes: both are journaled
            builder = self._client.rpc(name, params)
        except Exception as exc:
            if self._journal is not None:
                self._journal.write(f"rpc_{kind}_error", rpc=name, p_id=None if ident is None else str(ident),
                                    error=type(exc).__name__, code=str(getattr(exc, "code", "") or "") or None,
                                    **self._context())
            self._correlation["call_id"] = None
            raise
        return _JournaledCall(builder, self._journal, name, kind, self._context, ident, self._correlation)


class _JournaledCall:
    def __init__(self, builder: Any, journal: Journal | None, name: str, kind: str, context: Callable[[], dict],
                 ident: Any = None, correlation: dict[str, Any] | None = None):
        self._builder, self._journal, self._name, self._kind, self._context = builder, journal, name, kind, context
        self._ident = None if ident is None else str(ident)
        self._correlation = correlation if correlation is not None else {}

    def execute(self) -> Any:
        try:
            result = self._builder.execute()
        except Exception as exc:
            if self._journal is not None:
                self._journal.write(f"rpc_{self._kind}_error", rpc=self._name, p_id=self._ident, error=type(exc).__name__,
                                    code=str(getattr(exc, "code", "") or "") or None, **self._context())
            raise
        row = result.data if isinstance(result.data, dict) else {}
        if self._kind == "reserve" and row.get("id") is not None:
            self._correlation["call_id"] = str(row["id"])
        if self._journal is not None:
            self._journal.write(f"rpc_{self._kind}_ok", rpc=self._name, **self._context(),
                                **{k: (str(row[k]) if k == "id" or k == "scope_id" else row.get(k))
                                   for k in ("id", "scope_id", "state", "reserved_usd", "charged_usd", "actual_usd",
                                             "late_actual_usd", "bound_violation", "settle_conflict") if k in row})
        return result


def _refusal_of(exc: openai.APIConnectionError) -> type | None:
    cause = exc.__cause__
    return type(cause) if isinstance(cause, REFUSALS) else None


def cap_for(case: Case, prices: dict[str, ModelBound], model: str) -> float:
    if case.cap_usd is not None:
        return case.cap_usd
    body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "messages": messages()}
    return round(reservation_usd(prices[model], body) + ONE_RESERVATION_MARGIN, 8)


def run_case(case: Case, *, key: str, client: Any, inner: httpx.BaseTransport, journal: Journal, caps: Caps,
             ai_base_url: str, model: str, prices: dict[str, ModelBound], provider: str, api_key: str = "offline",
             timeout_seconds: float = 30.0, boundary: ProviderBudget | None = None) -> dict[str, Any]:
    """Run one case with the given key through the app's recording client. Returns what the task saw."""
    assert_prompt_within_bound()  # refuses before the journal, the ledger or the provider are touched
    rpcs: list[str] = []
    journaled = JournaledProviderTransport(
        inner, journal, lambda: {"case": case.name, "key": key, "kind": case.kind,
                                 "call_id": correlation.get("call_id")}, budget=boundary)
    correlation: dict[str, Any] = {}
    ledger = SupabaseAICostLedger(_CountingClient(client, rpcs, case.fault, journal=journal,
                                                  context=lambda: {"case": case.name, "key": key},
                                                  correlation=correlation))
    cap = cap_for(case, prices, model)
    recording = build_recording_client(
        base_url=ai_base_url, mode="enforce", prices_raw=_prices_raw(prices, provider), provider=provider,
        ledger=lambda: ledger, timeout_seconds=timeout_seconds, caps={case.kind: cap}, transport=journaled)
    assert recording is not None
    sdk = openai.OpenAI(api_key=api_key, base_url=ai_base_url, max_retries=0, http_client=recording)
    journal.write("case_start", case=case.name, key=key, kind=case.kind, cap_usd=cap)
    refusals: list[str] = []
    unknown: str | None = None
    harness_stop = None
    with ledger_scope(case.kind, _uuid(key)) as budget:
        for index in range(case.requests):  # the task keeps asking after a refusal; enforcement must send nothing more
            body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "messages": messages()}
            try:
                caps.admit(reservation_usd(prices[model], body))  # the run's own caps; counted before any intent
            except CapExceeded as exc:
                harness_stop = str(exc)
                journal.write("harness_cap", case=case.name, key=key, index=index, reason=harness_stop)
                break
            journal.write("intent", case=case.name, key=key, index=index, kind=case.kind)
            try:
                sdk.chat.completions.create(model=model, messages=body["messages"], max_tokens=MAX_OUTPUT_TOKENS)
            except openai.APIConnectionError as exc:
                refused = _refusal_of(exc)
                if refused is None:
                    unknown = type(exc.__cause__).__name__ if exc.__cause__ else type(exc).__name__
                    journal.write("unknown_outcome", case=case.name, key=key, index=index, error=unknown)
                    break
                refusals.append(refused.__name__)
                journal.write("refused", case=case.name, key=key, index=index, reason=refused.__name__)
            except Exception as exc:  # an HTTP error or any other failure after an attempt: the outcome is not clear
                unknown = type(exc).__name__
                journal.write("unknown_outcome", case=case.name, key=key, index=index, error=unknown)
                break
    result = {
        "case": case.name, "key": key, "kind": case.kind, "cap_usd": cap,
        "sent": journaled.attempts, "refusals": refusals, "budget_stop": budget.stop, "rpcs": rpcs,
        "unknown_outcome": unknown, "stopped_unknown": unknown is not None, "harness_stop": harness_stop,
    }
    journal.write("case_end", **{k: result[k] for k in ("case", "key", "sent", "refusals", "budget_stop", "unknown_outcome")})
    return result


def _uuid(key: str):
    from uuid import UUID

    return UUID(key)


def _prices_raw(prices: dict[str, ModelBound], provider: str) -> str:
    """The price table the app's transport parses, rebuilt from the bounds the caller passed in."""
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
    expect_sent = case.expect_sent
    if observed["sent"] != expect_sent:
        problems.append(f"{case.name}: attempted {observed['sent']} requests, expected {expect_sent}")
    if observed["budget_stop"] != case.expect_stop:
        problems.append(f"{case.name}: budget stop {observed['budget_stop']!r}, expected {case.expect_stop!r}")
    if tuple(observed["refusals"]) != case.expect_refusals:
        problems.append(f"{case.name}: refusals {observed['refusals']}, expected {list(case.expect_refusals)}")
    if observed["sent"] and "reserve_ai_budget" not in observed["rpcs"]:
        problems.append(f"{case.name}: an attempt was made without a reservation")
    if observed["unknown_outcome"]:
        problems.append(f"{case.name}: the outcome is not clear ({observed['unknown_outcome']}); the run stopped")
    if observed["harness_stop"]:
        problems.append(f"{case.name}: the run's own cap stopped the case: {observed['harness_stop']}")
    return problems


def run_cases(*, client: Any, inner: httpx.BaseTransport, journal: Journal, caps: Caps, ai_base_url: str, ai_host: str,
              model: str, prices: dict[str, ModelBound], provider: str, keys: dict[str, str], api_key: str = "offline",
              cases: tuple[Case, ...] = CASES, boundary: ProviderBudget | None = None) -> dict[str, Any]:
    """Run the cases in order, stopping the whole run at the first outcome that is not clear. `keys` maps each case name
    to its key; the caller saved them before this call."""
    missing = [c.name for c in cases if c.name not in keys]
    if missing:
        raise SystemExit(f"no key was saved for cases {missing}; nothing was run")
    observed: list[dict[str, Any]] = []
    stopped_run = None
    # One budget for the whole run, outside the ledger: shared by every case, and a count is never decremented.
    boundary = provider_budget() if boundary is None else boundary
    for case in cases:
        result = run_case(case, key=keys[case.name], client=client, inner=inner, journal=journal, caps=caps,
                          ai_base_url=ai_base_url, model=model, prices=prices, provider=provider, api_key=api_key,
                          boundary=boundary)
        observed.append(result)
        if result["unknown_outcome"]:
            stopped_run = case.name
            break
    problems = [p for c, o in zip(cases, observed) for p in verdict(c, o)]
    if stopped_run is not None:
        problems.append(f"the run stopped at {stopped_run}: later cases were not started")
    journal.write("run_end", stopped_run=stopped_run, cases_run=len(observed))
    return {"observed": observed, "problems": problems, "stopped_run": stopped_run,
            "keys": {"region_ids": [keys[c.name] for c in cases if c.kind == "region_preparation"],
                     "video_ids": [keys[c.name] for c in cases if c.kind == "video_preparation"]}}

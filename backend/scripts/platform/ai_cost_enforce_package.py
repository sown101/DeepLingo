"""M2.3c enforce dev package: the reviewed configuration of one enforce run, as code. No secrets, no network, no database.

The historical record configuration (smoke_ai_cost_record_dev.py) set the price table in process with a 32 000-token input
bound. A reservation is priced on that bound, not on the request, so the bound decides the cost of every intent. For the
enforce run's fixed request ("hi") the bound is narrowed to a value that cannot be reached by that request, and the
narrowing is enforced: a request whose content cannot fit the bound is refused before it is journaled or sent.

Why 256 input tokens is safe for this request:
- every token of a byte-level or sentence-piece vocabulary covers at least one UTF-8 byte, so the content's tokens are at
  most its byte count;
- the chat template adds a fixed overhead, allowed here as TEMPLATE_ALLOWANCE_TOKENS;
- the live run measures prompt_tokens on every call, and reconciliation reports any call whose prompt_tokens exceeds the
  bound (`input_bound_exceeded`, definite). The allowance is therefore an assumption checked by the run, not by this file.

The output side is unchanged: the request asks for REQUEST_MAX_TOKENS, so its reservation uses that number and not the
table's maximum.
"""
from __future__ import annotations

import json
from typing import Any

from app.platform.llm.cost_recording import reservation_usd
from app.platform.llm.pricing import parse_price_table
from scripts.platform.ai_cost_enforce_journal import ProviderBudget

MODEL = "gemini-3.5-flash-lite"
PRICE_VERSION = "gemini-2026-10-20"
PROVIDER = "gemini"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
# Verified on 2026-10-23 against https://ai.google.dev/gemini-api/docs/pricing (last updated 2026-10-22 UTC): the table that
# follows the gemini-3.5-flash-lite heading, paid tier, input $0.30 (text/image/video/audio), output $2.50 per 1M tokens.
INPUT_USD_PER_MILLION = 0.30
OUTPUT_USD_PER_MILLION = 2.50
# Historical record configuration, kept for the comparison in the handover; not used by this package.
HISTORICAL_MAX_INPUT_TOKENS = 32000
HISTORICAL_MAX_OUTPUT_TOKENS = 65536
MAX_INPUT_TOKENS = 256
MAX_OUTPUT_TOKENS = HISTORICAL_MAX_OUTPUT_TOKENS  # the table's ceiling; each request asks for less, see below
REQUEST_MAX_TOKENS = 1000
TEMPLATE_ALLOWANCE_TOKENS = 64
PROMPT = "hi"
RUN_MAX_REQUESTS = 8  # intents across the four cases: 3 + 1 + 3 + 1
RUN_MAX_USD = 0.05  # the reviewed run ceiling; this package does not raise it
SCOPE_CAP_USD = 0.10  # the per-scope cap in the reviewed configuration (AI_BUDGET_REGION/VIDEO_CAP_USD)
# The provider boundary's own budget, independent of the ledger. Its per-attempt cost assumes the historical bound (any
# prompt up to 32 000 tokens) and the request's output limit, so it does not depend on the 256-token assumption above.
PLANNED_ATTEMPTS = 4  # the cases send 3 + 0 + 1 + 0 requests
BOUNDARY_MAX_ATTEMPTS = PLANNED_ATTEMPTS


def reviewed_identity() -> dict[str, Any]:
    """What a run's arguments and configuration must equal to be this package's run: the provider, the endpoint, the model,
    the price version, and the unit prices and both bounds of that model. Preflight compares every one of them."""
    return {"model": MODEL, "provider": PROVIDER, "price_version": PRICE_VERSION, "base_url": BASE_URL,
            "price": {"input_usd_per_million": INPUT_USD_PER_MILLION, "output_usd_per_million": OUTPUT_USD_PER_MILLION,
                      "max_input_tokens": MAX_INPUT_TOKENS, "max_output_tokens": MAX_OUTPUT_TOKENS}}


def boundary_per_attempt_usd() -> float:
    """One provider attempt at the conservative bound: the historical input bound and this request's output limit."""
    return reservation_per_request(HISTORICAL_MAX_INPUT_TOKENS)


def provider_budget() -> ProviderBudget:
    """The provider boundary's budget for one run: at most BOUNDARY_MAX_ATTEMPTS attempts, each at the conservative cost,
    never more than the run's USD ceiling."""
    return ProviderBudget(max_attempts=BOUNDARY_MAX_ATTEMPTS, per_attempt_usd=boundary_per_attempt_usd(), max_usd=RUN_MAX_USD)


def messages() -> list[dict[str, str]]:
    return [{"role": "user", "content": PROMPT}]


def assert_prompt_within_bound() -> int:
    """The request's content, in bytes plus the template allowance, must fit the input bound. Returns the bound used."""
    content_bytes = len(PROMPT.encode("utf-8"))
    if content_bytes + TEMPLATE_ALLOWANCE_TOKENS > MAX_INPUT_TOKENS:
        raise SystemExit(f"the request's prompt ({content_bytes} bytes plus allowance) exceeds the package input bound "
                         f"of {MAX_INPUT_TOKENS} tokens; nothing was sent")
    return MAX_INPUT_TOKENS


def price_table_json(max_input_tokens: int = MAX_INPUT_TOKENS) -> str:
    """The price table the enforce run uses. It is not written to the shared configuration."""
    return json.dumps({
        "price_version": PRICE_VERSION,
        "models": {MODEL: {"input_usd_per_million": INPUT_USD_PER_MILLION,
                           "output_usd_per_million": OUTPUT_USD_PER_MILLION,
                           "max_input_tokens": max_input_tokens, "max_output_tokens": MAX_OUTPUT_TOKENS}},
    })


def request_body() -> dict[str, Any]:
    return {"model": MODEL, "max_tokens": REQUEST_MAX_TOKENS, "messages": messages()}


def reservation_per_request(max_input_tokens: int = MAX_INPUT_TOKENS) -> float:
    """The worst case of one request, computed by the production function that the transport itself uses."""
    bound = parse_price_table(price_table_json(max_input_tokens))[MODEL]
    return reservation_usd(bound, request_body())


def verify() -> dict[str, Any]:
    """Offline checks of the package. Three different figures, kept apart:
    - the LEDGER RESERVATION: what the ledger holds per request, under the 256-token assumption. It is the object the
      ledger's own cap test uses. It is not a worst case: it holds only if the assumption holds.
    - the HISTORICAL bound: the unconditional worst case of one attempt (any prompt up to 32 000 tokens), used by the
      provider boundary's own budget, which does not depend on the assumption.
    - the RUN CEILING: the USD ceiling of the whole run, which this package does not raise."""
    per_request = reservation_per_request()
    intents = RUN_MAX_REQUESTS
    historical = reservation_per_request(HISTORICAL_MAX_INPUT_TOKENS)
    boundary_usd = boundary_per_attempt_usd()
    ledger_total = per_request * intents
    return {
        "model": MODEL, "provider": PROVIDER, "price_version": PRICE_VERSION, "base_url": BASE_URL,
        "input_usd_per_million": INPUT_USD_PER_MILLION, "output_usd_per_million": OUTPUT_USD_PER_MILLION,
        "max_input_tokens": MAX_INPUT_TOKENS, "request_max_tokens": REQUEST_MAX_TOKENS,
        "prompt_bytes": len(PROMPT.encode("utf-8")), "template_allowance_tokens": TEMPLATE_ALLOWANCE_TOKENS,
        "ledger_reservation_per_request_usd": round(per_request, 8), "intents": intents,
        "ledger_reservation_total_usd": round(ledger_total, 8),
        "historical_bound_per_attempt_usd": round(historical, 8),
        "historical_bound_intent_total_usd": round(historical * intents, 8),
        "boundary": {"max_attempts": BOUNDARY_MAX_ATTEMPTS, "per_attempt_usd": round(boundary_usd, 8),
                     "worst_case_usd": round(boundary_usd * BOUNDARY_MAX_ATTEMPTS, 8)},
        "run_max_usd": RUN_MAX_USD, "scope_cap_usd": SCOPE_CAP_USD,
        "rules": {
            "ledger_reservation_within_run_cap": ledger_total <= RUN_MAX_USD,
            "boundary_worst_case_within_run_cap": boundary_usd * BOUNDARY_MAX_ATTEMPTS <= RUN_MAX_USD,
            "boundary_covers_planned_attempts": BOUNDARY_MAX_ATTEMPTS >= PLANNED_ATTEMPTS,
            "historical_bound_exceeds_run_cap_for_all_intents": historical * intents > RUN_MAX_USD,
            "single_request_within_scope_cap": per_request <= SCOPE_CAP_USD,
            "insufficient_cap_below_first_request": 0.001 < per_request,
            "prompt_fits_bound": len(PROMPT.encode("utf-8")) + TEMPLATE_ALLOWANCE_TOKENS <= MAX_INPUT_TOKENS,
        },
    }

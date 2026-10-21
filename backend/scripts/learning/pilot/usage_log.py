"""M1 S7: read `llm_usage` log lines and price them.

The backend logs one line per model call with token counts, the work it was spent on (`scope`) and
a UTC time (`at`); no prompt, reply or learner text. Lines written before the scope existed are
read with `scope=none` and no time.

Note: This offline reader only inspects lines written to the log; it cannot detect model calls that
completely failed to log or never appeared in the log files.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_LINE = re.compile(
    r"llm_usage provider=(?P<provider>\S+) model=(?P<model>\S+) response_model=(?P<response_model>\S+) "
    r"prompt_tokens=(?P<prompt>\S+) completion_tokens=(?P<completion>\S+) reasoning_tokens=(?P<reasoning>\S+)"
    r"(?: scope=(?P<scope>\S+) at=(?P<at>\S+))?"
)


@dataclass(frozen=True)
class UsageLine:
    model: str
    response_model: str
    prompt_tokens: int
    completion_tokens: int
    scope_kind: str
    scope_id: str | None
    at: datetime | None
    # Billed counts the line logged as `None`/empty (read as 0 above); the cost report treats such a
    # call as not priceable instead of free.
    missing_tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens. Reasoning tokens are billed as output and already in completion_tokens
    for the OpenAI-compatible APIs this backend uses."""

    input: float
    output: float


def _parse_token(value: str) -> tuple[int, bool] | None:
    """Returns (count, is_missing), or None if the token count is invalid (e.g. negative or non-integer)."""
    if value in ("None", ""):
        return 0, True
    try:
        count = int(value)
        if count < 0:
            return None
        return count, False
    except (ValueError, TypeError):
        return None


def parse_line(line: str) -> UsageLine | None:
    match = _LINE.search(line)
    if not match:
        return None
    prompt_info = _parse_token(match.group("prompt"))
    if prompt_info is None:
        return None
    completion_info = _parse_token(match.group("completion"))
    if completion_info is None:
        return None
    reasoning = match.group("reasoning")
    if reasoning not in ("None", ""):
        try:
            if int(reasoning) < 0:
                return None
        except (ValueError, TypeError):
            return None

    kind, _, scope_id = (match.group("scope") or "none").partition(":")
    at = match.group("at")
    missing = tuple(
        name for name, is_m in (("prompt_tokens", prompt_info[1]), ("completion_tokens", completion_info[1]))
        if is_m
    )
    return UsageLine(
        model=match.group("model"), response_model=match.group("response_model"),
        prompt_tokens=prompt_info[0], completion_tokens=completion_info[0],
        scope_kind=kind, scope_id=scope_id if scope_id and scope_id != "none" else None,
        at=datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) if at else None,
        missing_tokens=missing,
    )


def read_usage(paths: list[Path]) -> list[UsageLine]:
    lines: list[UsageLine] = []
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as handle:
            lines.extend(item for item in (parse_line(line) for line in handle) if item is not None)
    return lines


def parse_prices(values: list[str]) -> dict[str, Price]:
    """`model=input,output` (USD per 1M tokens); `*` prices every other model.
    Prices must be finite non-negative numbers."""
    prices: dict[str, Price] = {}
    for value in values:
        model, sep, pair = value.partition("=")
        if not model or not sep or pair.count(",") != 1:
            raise ValueError(f"expected model=input,output, got {value!r}")
        cost_in, _, cost_out = pair.partition(",")
        try:
            p_in = float(cost_in)
            p_out = float(cost_out)
        except ValueError:
            raise ValueError(f"price for {model!r} must be numeric, got {pair!r}")
        if not (math.isfinite(p_in) and p_in >= 0 and math.isfinite(p_out) and p_out >= 0):
            raise ValueError(f"price for {model!r} must be finite and >= 0")
        prices[model] = Price(p_in, p_out)
    return prices


def cost(line: UsageLine, prices: dict[str, Price]) -> float | None:
    if line.missing_tokens:
        return None
    price = prices.get(line.model) or prices.get("*")
    if price is None:
        return None
    return (line.prompt_tokens * price.input + line.completion_tokens * price.output) / 1_000_000

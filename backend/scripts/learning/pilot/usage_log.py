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
from typing import Iterable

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
    # Billed counts the line logged as `None`/empty or corrupted; the cost report treats such a
    # call as not priceable instead of free.
    missing_tokens: tuple[str, ...] = ()
    invalid_tokens: tuple[str, ...] = ()


class UsageBatch(list):
    """A list of UsageLine with metadata on lines that could not be parsed."""

    def __init__(self, lines: Iterable[UsageLine] = (), malformed_lines: int = 0) -> None:
        super().__init__(lines)
        self.malformed_lines = malformed_lines


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens. Reasoning tokens are billed as output and already in completion_tokens
    for the OpenAI-compatible APIs this backend uses."""

    input: float
    output: float


def _parse_token(value: str | None) -> tuple[int, bool, bool]:
    """Returns (count, is_missing, is_invalid).
    - If value is 'None' or '' or None: (0, True, False)  # missing
    - If value is non-negative int: (count, False, False)  # valid
    - If value is negative, NaN, non-integer: (0, True, True)  # invalid/corrupted
    """
    if value is None or value in ("None", ""):
        return 0, True, False
    try:
        count = int(value)
        if count < 0:
            return 0, True, True
        return count, False, False
    except (ValueError, TypeError):
        return 0, True, True


def parse_line(line: str) -> UsageLine | None:
    if "llm_usage" not in line:
        return None
    after = line[line.find("llm_usage") + len("llm_usage"):]
    pairs = dict(re.findall(r"(\w+)=(\S*)", after))
    model = pairs.get("model")
    scope_raw = pairs.get("scope")
    # If neither model nor scope can be identified, the line cannot be classified.
    if not model and not scope_raw:
        return None

    model_name = model or "unknown"
    response_model = pairs.get("response_model") or "unknown"
    kind, _, scope_id = (scope_raw or "none").partition(":")

    missing: list[str] = []
    invalid: list[str] = []

    at_str = pairs.get("at")
    at = None
    if at_str and at_str != "None":
        try:
            at = datetime.strptime(at_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            at = None
            invalid.append("at")

    p_count, p_missing, p_invalid = _parse_token(pairs.get("prompt_tokens"))
    c_count, c_missing, c_invalid = _parse_token(pairs.get("completion_tokens"))
    r_count, r_missing, r_invalid = _parse_token(pairs.get("reasoning_tokens"))

    if p_missing:
        missing.append("prompt_tokens")
    if p_invalid:
        invalid.append("prompt_tokens")
    if c_missing:
        missing.append("completion_tokens")
    if c_invalid:
        invalid.append("completion_tokens")
    if r_invalid:
        missing.append("reasoning_tokens")
        invalid.append("reasoning_tokens")
    if model_name == "unknown":
        invalid.append("model")
    if kind in ("companion", "lookup") and (not scope_id or scope_id == "none"):
        invalid.append("scope")

    return UsageLine(
        model=model_name,
        response_model=response_model,
        prompt_tokens=p_count,
        completion_tokens=c_count,
        scope_kind=kind,
        scope_id=scope_id if scope_id and scope_id != "none" else None,
        at=at,
        missing_tokens=tuple(missing),
        invalid_tokens=tuple(invalid),
    )


def read_usage(paths: list[Path]) -> UsageBatch:
    lines: list[UsageLine] = []
    malformed_lines = 0
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for raw_line in handle:
                parsed = parse_line(raw_line)
                if parsed is not None:
                    lines.append(parsed)
                elif "llm_usage" in raw_line:
                    malformed_lines += 1
    return UsageBatch(lines, malformed_lines=malformed_lines)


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


def has_price(line: UsageLine, prices: dict[str, Price]) -> bool:
    """Returns True if the line has a valid model name and an applicable price (direct or wildcard).
    Missing/unknown models cannot be priced, even if a wildcard price is present."""
    if line.model == "unknown" or "model" in getattr(line, "invalid_tokens", ()):
        return False
    return (line.model in prices) or ("*" in prices)


def cost(line: UsageLine, prices: dict[str, Price]) -> float | None:
    if line.missing_tokens or not has_price(line, prices):
        return None
    price = prices.get(line.model) or prices.get("*")
    if price is None:
        return None
    return (line.prompt_tokens * price.input + line.completion_tokens * price.output) / 1_000_000

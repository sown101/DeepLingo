"""M1 S7: read `llm_usage` log lines and price them.

The backend logs one line per model call with token counts, the work it was spent on (`scope`) and
a UTC time (`at`); no prompt, reply or learner text. Lines written before the scope existed are
read with `scope=none` and no time.
"""
from __future__ import annotations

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


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens. Reasoning tokens are billed as output and already in completion_tokens
    for the OpenAI-compatible APIs this backend uses."""

    input: float
    output: float


def _count(value: str) -> int:
    return 0 if value in ("None", "") else int(value)


def parse_line(line: str) -> UsageLine | None:
    match = _LINE.search(line)
    if not match:
        return None
    kind, _, scope_id = (match.group("scope") or "none").partition(":")
    at = match.group("at")
    return UsageLine(
        model=match.group("model"), response_model=match.group("response_model"),
        prompt_tokens=_count(match.group("prompt")), completion_tokens=_count(match.group("completion")),
        scope_kind=kind, scope_id=scope_id if scope_id and scope_id != "none" else None,
        at=datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) if at else None,
    )


def read_usage(paths: list[Path]) -> list[UsageLine]:
    lines: list[UsageLine] = []
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as handle:
            lines.extend(item for item in (parse_line(line) for line in handle) if item is not None)
    return lines


def parse_prices(values: list[str]) -> dict[str, Price]:
    """`model=input,output` (USD per 1M tokens); `*` prices every other model."""
    prices: dict[str, Price] = {}
    for value in values:
        model, _, pair = value.partition("=")
        cost_in, _, cost_out = pair.partition(",")
        prices[model] = Price(float(cost_in), float(cost_out))
    return prices


def cost(line: UsageLine, prices: dict[str, Price]) -> float | None:
    price = prices.get(line.model) or prices.get("*")
    if price is None:
        return None
    return (line.prompt_tokens * price.input + line.completion_tokens * price.output) / 1_000_000

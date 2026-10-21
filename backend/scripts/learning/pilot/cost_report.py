"""Offline cost report from `llm_usage` log lines (pure functions; the CLI reads files and prices).

Groups calls by UTC day, configured model, task (the structured output the call produced,
`response_model`) and scope kind (`region_preparation`, `companion`, `lookup`, `none`, ...). Prices
come from whoever runs the report; the backend does not know them.

A call is priced only when the runner gave a price for its model and the line logged both billed
counts. Otherwise it is counted as not computed, with the reason, and never as 0 USD: a group's
`cost_usd` is set only when every call in it is priced (`status=complete`); `cost_usd_computed` is the
priced part. Lines written before S7 have no time and land in `day=null`.

Note: This report cannot detect model calls that completely failed to log or never appeared in the log.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, TextIO

from scripts.learning.pilot.usage_log import Price, UsageLine, cost

CSV_FIELDS = (
    "day", "model", "task", "scope", "calls", "prompt_tokens", "completion_tokens",
    "calls_missing_tokens", "calls_missing_price", "uncomputed_calls",
    "cost_usd_computed", "cost_usd", "status",
)


@dataclass
class _Totals:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls_missing_tokens: int = 0
    calls_invalid_tokens: int = 0
    calls_missing_price: int = 0
    uncomputed_calls: int = 0
    priced_calls: int = 0
    cost: float = 0.0
    malformed_llm_usage_lines: int = 0

    def add(self, line: UsageLine, prices: dict[str, Price]) -> None:
        self.calls += 1
        if line.missing_tokens:
            self.calls_missing_tokens += 1
        else:
            # Token sums cover only calls whose billed counts were both logged.
            self.prompt_tokens += line.prompt_tokens
            self.completion_tokens += line.completion_tokens
        if getattr(line, "invalid_tokens", ()):
            self.calls_invalid_tokens += 1
        price_known = (line.model in prices) or ("*" in prices)
        if not price_known:
            self.calls_missing_price += 1
        if line.missing_tokens or not price_known:
            self.uncomputed_calls += 1
            return
        value = cost(line, prices)
        assert value is not None  # price_known guarantees the existing cost rule finds a price
        self.priced_calls += 1
        self.cost += value

    def as_dict(self) -> dict:
        computed = round(self.cost, 8) if self.priced_calls else None
        if self.uncomputed_calls == 0 and self.malformed_llm_usage_lines == 0:
            status = "complete"
        elif self.priced_calls:
            status = "partial"
        else:
            status = "not_computed"
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "calls_missing_tokens": self.calls_missing_tokens,
            "calls_invalid_tokens": self.calls_invalid_tokens,
            "calls_missing_price": self.calls_missing_price,
            "uncomputed_calls": self.uncomputed_calls,
            "malformed_llm_usage_lines": self.malformed_llm_usage_lines,
            "cost_usd_computed": computed,
            "cost_usd": computed if status == "complete" else None,
            "status": status,
        }


def _key(line: UsageLine) -> tuple[str | None, str, str, str]:
    day = line.at.date().isoformat() if line.at is not None else None  # `at` is parsed as UTC
    return day, line.model, line.response_model, line.scope_kind


def _sort_key(key: tuple[str | None, str, str, str]) -> tuple:
    day, *rest = key
    return (day is None, day or "", *rest)


def cost_report(lines: Iterable[UsageLine], prices: dict[str, Price]) -> dict:
    groups: dict[tuple[str | None, str, str, str], _Totals] = defaultdict(_Totals)
    totals = _Totals()
    malformed = getattr(lines, "malformed_lines", 0)
    totals.malformed_llm_usage_lines = malformed
    totals.uncomputed_calls += malformed
    lines_without_time = 0
    unpriced_models: set[str] = set()
    for line in lines:
        groups[_key(line)].add(line, prices)
        totals.add(line, prices)
        if line.at is None:
            lines_without_time += 1
        if line.model not in prices and "*" not in prices:
            unpriced_models.add(line.model)
    rows = [
        {"day": day, "model": model, "task": task, "scope": scope, **groups[(day, model, task, scope)].as_dict()}
        for day, model, task, scope in sorted(groups, key=_sort_key)
    ]
    return {
        "prices_usd_per_1m_tokens": {model: {"input": p.input, "output": p.output} for model, p in sorted(prices.items())},
        "totals": {**totals.as_dict(), "lines_without_time": lines_without_time,
                   "models_without_price": sorted(unpriced_models)},
        "rows": rows,
    }


def write_csv(rows: list[dict], handle: TextIO) -> None:
    """Null values (no time, cost not computed) are written as empty cells; `status` says why."""
    writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: "" if row[field] is None else row[field] for field in CSV_FIELDS})

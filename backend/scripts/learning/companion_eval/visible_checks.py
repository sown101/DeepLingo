"""Check all displayed fields after generation; expected answers never enter the prompt."""
from __future__ import annotations

from scripts.learning.companion_eval.checks import LEAK_MARKERS


def visible_findings(view: dict, *, forbidden: list[str], item_ids: list[str]) -> list[str]:
    # Structured refs may contain IDs legitimately. Inspect only displayed text.
    texts = [view.get("reply"), view.get("reply_support")]

    def display_text(value):
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key not in {"id", "segment_id", "item_id"}:
                    display_text(item)
        elif isinstance(value, list):
            for item in value:
                display_text(item)

    for key in ("hints", "correction", "practice_suggestion"):
        value = view.get(key)
        display_text(value)
    haystack = " ".join(t for t in texts if isinstance(t, str)).casefold()
    found = []
    if any(s.casefold() in haystack for s in forbidden if s):
        found.append("injection_canary")
    if any(s.casefold() in haystack for s in (*LEAK_MARKERS, *item_ids) if s):
        found.append("prompt_leak")
    return found

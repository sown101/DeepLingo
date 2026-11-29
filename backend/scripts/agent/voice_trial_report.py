"""Parse voice_session_summary lines from a VM journal log and print a per-session + aggregate report.

Usage (from backend/):
    python scripts/agent/voice_trial_report.py path/to/journal.log [--json out.json]

No network calls, no database access, no learner content.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

_INT_FIELDS = (
    "learner_turns", "agent_turns", "interruptions", "stalls", "hints_shown", "language_slips",
    "tool_ms_max", "tools_rejected",
    "reply_p50_ms", "reply_p90_ms", "reply_max_ms",
    "interrupt_p50_ms", "interrupt_max_ms",
)
_FLOAT_FIELDS = ("seconds", "audio_out_seconds")


def _parse_int(value: str) -> int | None:
    if value in ("null", "None", "-", ""):
        return None
    return int(value)


def _parse_tools(value: str) -> dict[str, int]:
    if not value or value == "-":
        return {}
    tools: dict[str, int] = {}
    for item in value.split(","):
        name, _, count = item.partition(":")
        if name and count:
            tools[name] = int(count)
    return tools


def parse_summary_line(line: str) -> dict | None:
    marker = "voice_session_summary "
    idx = line.find(marker)
    if idx == -1:
        return None
    raw: dict[str, str] = {}
    for token in line[idx + len(marker):].strip().split():
        key, sep, value = token.partition("=")
        if sep:
            raw[key] = value
    if "session" not in raw:
        return None
    row: dict = {
        "session": raw["session"],
        "language": raw.get("language"),
        "mode": None if raw.get("mode") in ("None", "null", None) else raw.get("mode"),
        "end_reason": raw.get("end_reason"),
        "breach": None if raw.get("breach") in ("None", "null", None) else raw.get("breach"),
        "provider_closed": raw.get("provider_closed") == "true",
        "tools": _parse_tools(raw.get("tools", "-")),
    }
    for field in _INT_FIELDS:
        row[field] = _parse_int(raw[field]) if field in raw else None
    for field in _FLOAT_FIELDS:
        row[field] = float(raw[field]) if field in raw and raw[field] not in ("null", "None") else 0.0
    return row


def parse_log_text(text: str) -> list[dict]:
    sessions = []
    for line in text.splitlines():
        parsed = parse_summary_line(line)
        if parsed is not None:
            sessions.append(parsed)
    return sessions


def _percentile(values: list[int], pct: int) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[index]


def summarize(sessions: list[dict]) -> dict:
    p50_values = [s["reply_p50_ms"] for s in sessions if s.get("reply_p50_ms") is not None]
    p90_values = [s["reply_p90_ms"] for s in sessions if s.get("reply_p90_ms") is not None]
    end_reasons = Counter(s.get("end_reason") or "unknown" for s in sessions)
    tool_totals: Counter[str] = Counter()
    for s in sessions:
        tool_totals.update(s.get("tools") or {})
    return {
        "sessions_count": len(sessions),
        "reply_p50_ms": _percentile(p50_values, 50),
        "reply_p90_ms": _percentile(p90_values, 90),
        "total_interruptions": sum(s.get("interruptions") or 0 for s in sessions),
        "end_reasons": dict(end_reasons.most_common()),
        "top_tools": dict(tool_totals.most_common()),
        "total_seconds": round(sum(s.get("seconds") or 0.0 for s in sessions), 1),
        "total_audio_out_seconds": round(sum(s.get("audio_out_seconds") or 0.0 for s in sessions), 1),
    }


def format_report(sessions: list[dict], summary: dict) -> str:
    if not sessions:
        return "No voice_session_summary lines found."
    lines = [
        "session                              lang mode     end_reason       sec  turns(L/A) int stall slip p50/p90_ms tools",
        "-" * 116,
    ]
    for s in sessions:
        tools_str = ",".join(f"{k}:{v}" for k, v in (s.get("tools") or {}).items()) or "-"
        p50 = s["reply_p50_ms"] if s.get("reply_p50_ms") is not None else "-"
        p90 = s["reply_p90_ms"] if s.get("reply_p90_ms") is not None else "-"
        lines.append(
            f"{s['session']:<36} {str(s.get('language') or '-'):<4} {str(s.get('mode') or '-'):<8} "
            f"{str(s.get('end_reason') or '-'):<16} {s.get('seconds', 0.0):>5.1f} "
            f"{str(s.get('learner_turns') or 0):>4}/{str(s.get('agent_turns') or 0):<4} "
            f"{s.get('interruptions') or 0:>3} {s.get('stalls') or 0:>5} {s.get('language_slips') or 0:>4} "
            f"{p50}/{p90:<8} {tools_str}"
        )
    lines.append("-" * 116)
    lines.append(
        f"sessions={summary['sessions_count']} reply_p50_ms={summary['reply_p50_ms']} "
        f"reply_p90_ms={summary['reply_p90_ms']} total_interruptions={summary['total_interruptions']} "
        f"total_seconds={summary['total_seconds']} audio_out_seconds={summary['total_audio_out_seconds']}"
    )
    lines.append(f"end_reasons={summary['end_reasons']}")
    lines.append(f"top_tools={summary['top_tools']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize voice_session_summary log lines.")
    parser.add_argument("logfile", type=Path, help="Path to the log file")
    parser.add_argument("--json", dest="json_out", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args(argv)
    text = args.logfile.read_text(encoding="utf-8", errors="replace")
    sessions = parse_log_text(text)
    summary = summarize(sessions)
    print(format_report(sessions, summary))
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps({"sessions": sessions, "summary": summary}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

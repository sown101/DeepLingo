"""Offline LLM cost report from `llm_usage` log lines: by UTC day, model, task and scope.

Reads only the log files given; no database, no model call, no app settings. Prices are USD per
1M tokens from the provider's current price page (`--price model=input,output`, `*=...` for every
other model). A call without a price or without logged token counts is reported as not computed,
never as 0 USD. Writes JSON and/or CSV; with neither option the JSON is printed.

Note: This offline report can only process calls written to the log files; it cannot detect model
calls that failed to log or never appeared in the log.

    venv/Scripts/python.exe -m scripts.learning.llm_cost_report --usage-log app.log worker.log \
        --price gemini-2.5-flash=0.30,2.50 --json cost.json --csv cost.csv
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.learning.pilot.cost_report import cost_report, write_csv
from scripts.learning.pilot.usage_log import parse_prices, read_usage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--usage-log", nargs="+", type=Path, required=True, help="log files with llm_usage lines")
    parser.add_argument("--price", nargs="*", default=[], help="model=input,output in USD per 1M tokens")
    parser.add_argument("--json", type=Path, help="write the JSON report here")
    parser.add_argument("--csv", type=Path, help="write the grouped rows as CSV here")
    args = parser.parse_args(argv)
    try:
        prices = parse_prices(args.price)
    except ValueError as exc:
        parser.error(f"--price: {exc}")
    missing = [str(path) for path in args.usage_log if not path.is_file()]
    if missing:
        parser.error(f"--usage-log: not a file: {', '.join(missing)}")

    report = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": [path.name for path in args.usage_log],
        **cost_report(read_usage(args.usage_log), prices),
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as handle:
            write_csv(report["rows"], handle)
    if not args.json and not args.csv:
        print(text)
    totals = report["totals"]
    if totals.get("malformed_llm_usage_lines"):
        print(f"warning: {totals['malformed_llm_usage_lines']} malformed llm_usage line(s) could not be parsed", file=sys.stderr)
    print(f"{totals['calls']} calls, status={totals['status']}, cost_usd={totals['cost_usd']}, "
          f"computed={totals['cost_usd_computed']}, uncomputed_calls={totals['uncomputed_calls']}, "
          f"models_without_price={totals['models_without_price']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

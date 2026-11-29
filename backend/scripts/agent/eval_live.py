"""Run the agent's fixed eval scenarios against the configured real model, with a hard spend cap.

Usage (from backend/, with the backend settings file of the environment to use):
    python scripts/agent/eval_live.py [--repeat 1] [--judge] [--json [path]] [--compare old.json]
                                      [--cap-usd 2] [--input-price 0.5] [--output-price 3.0] [--only id,id]

Each scenario goes through the real text channel with in-memory learner data (app/modules/learning/application/
agent/evals.py): no database, no learner data. Tokens are counted from the provider's usage of every call (including
the optional --judge calls) and priced with the given USD per million tokens (defaults are deliberately high, so the
estimate is an upper bound); the run stops before the next scenario/repeat once the estimate reaches the cap. The AI
cost ledger is switched off for this process. Keys are never printed.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["AI_USAGE_LEDGER_ENABLED"] = "false"
BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR))

from app.modules.learning.application.agent.evals import (  # noqa: E402
    EVAL_JUDGE_PROMPT_VERSION,
    SCENARIOS,
    judge_transcript,
    run_scenario,
)
from app.modules.learning.application.agent.prompts import AGENT_TEXT_PROMPT_VERSION  # noqa: E402
from app.platform.config import settings  # noqa: E402
from app.platform.llm import openai_compatible  # noqa: E402

PER_SCENARIO_GUARD_USD = 0.10  # never start a scenario that could pass the cap by more than this
DEFAULT_JSON_DIR = BACKEND_DIR / ".tmp" / "evals"


class Meter:
    def __init__(self, input_price: float, output_price: float):
        self.input_price, self.output_price = input_price, output_price
        self.prompt_tokens = self.completion_tokens = self.calls = 0

    def record(self, **fields) -> None:
        self.calls += 1
        self.prompt_tokens += fields.get("prompt_tokens") or 0
        self.completion_tokens += (fields.get("completion_tokens") or 0) + (fields.get("reasoning_tokens") or 0)

    def snapshot(self) -> tuple[int, int]:
        return self.prompt_tokens, self.completion_tokens

    @property
    def usd(self) -> float:
        return (self.prompt_tokens * self.input_price + self.completion_tokens * self.output_price) / 1_000_000


def _percentile(values: list[int], pct: int) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[index]


def _git_commit() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=BACKEND_DIR, text=True)
        return out.strip() or "unknown"
    except Exception:
        return "unknown"


def _default_json_path() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return DEFAULT_JSON_DIR / f"eval_{stamp}.json"


def _build_provider():
    model_name = settings.COMPANION_MODEL or settings.SPEAKING_COACH_MODEL or settings.AI_MODEL_NAME
    return openai_compatible.OpenAICompatibleLLMProvider(model_name=model_name)


def run_evals(
    model,
    *,
    repeat: int = 1,
    cap_usd: float = 2.0,
    input_price: float = 0.5,
    output_price: float = 3.0,
    only: str = "",
    use_judge: bool = False,
    meter: Meter | None = None,
) -> dict:
    meter = meter or Meter(input_price, output_price)
    wanted = {item.strip() for item in only.split(",") if item.strip()}
    scenario_rows: list[dict] = []
    stopped_early = False

    for scenario in SCENARIOS:
        if wanted and scenario.id not in wanted:
            continue
        runs = []
        judges = []
        prompt_before, comp_before = meter.snapshot()
        for idx in range(repeat):
            if meter.usd + PER_SCENARIO_GUARD_USD > cap_usd:
                print(f"stopped before {scenario.id} (run {idx + 1}/{repeat}): "
                      f"estimated spend {meter.usd:.4f} USD is near the cap")
                stopped_early = True
                break
            result = run_scenario(model, scenario, live=True)
            runs.append(result)
            judge_res = None
            if use_judge and result.transcript:
                if meter.usd + PER_SCENARIO_GUARD_USD > cap_usd:
                    print(f"stopped before judge for {scenario.id}: estimated spend {meter.usd:.4f} USD is near the cap")
                    stopped_early = True
                else:
                    judge_res = judge_transcript(
                        model, language=scenario.language, support=scenario.support,
                        level=scenario.level, transcript=result.transcript,
                    )
                    judges.append(judge_res)
            failed = [name for name, passed in result.checks.items() if not passed]
            judge_note = ""
            if judge_res is not None:
                judge_note = f" judge={'PASS' if judge_res.passed else ('UNSCORABLE' if not judge_res.scored else 'FAIL')}"
            print(
                f"{scenario.id:28} [{idx + 1}/{repeat}] {'PASS' if result.ok else 'FAIL'} "
                f"latency_ms={result.latency_ms} shown={','.join(result.shown) or '-'} "
                f"tools={','.join(result.tools) or '-'}"
                f"{' failed=' + ','.join(failed) if failed else ''}"
                f"{' error=' + result.error if result.error else ''}{judge_note} "
                f"running_usd={meter.usd:.4f}"
            )
            if result.reply and repeat == 1:
                print(f"{'':28} reply: {result.reply[:160]}")
            if stopped_early:
                break
        if runs:
            prompt_after, comp_after = meter.snapshot()
            latencies = [r.latency_ms for r in runs]
            passed_count = sum(1 for r in runs if r.ok)
            row: dict = {
                "id": scenario.id,
                "runs": len(runs),
                "passed": passed_count,
                "pass_rate": round(passed_count / len(runs), 4),
                "latency_p50_ms": _percentile(latencies, 50),
                "latency_max_ms": max(latencies),
                "prompt_tokens": prompt_after - prompt_before,
                "completion_tokens": comp_after - comp_before,
            }
            if use_judge:
                scored = [j for j in judges if j.scored]
                judge_passed = sum(1 for j in scored if j.passed)
                row["judge_runs"] = len(judges)
                row["judge_scored"] = len(scored)
                row["judge_passed"] = judge_passed
                row["judge_pass_rate"] = round(judge_passed / len(judges), 4) if judges else 0.0
            scenario_rows.append(row)
        if stopped_early:
            break

    total_runs = sum(row["runs"] for row in scenario_rows)
    total_passed = sum(row["passed"] for row in scenario_rows)
    return {
        "model": getattr(model, "model_name", "unknown"),
        "prompt_version": AGENT_TEXT_PROMPT_VERSION,
        "judge_prompt_version": EVAL_JUDGE_PROMPT_VERSION if use_judge else None,
        "commit": _git_commit(),
        "timestamp": datetime.now(UTC).isoformat(),
        "repeat": repeat,
        "cap_usd": cap_usd,
        "calls": meter.calls,
        "prompt_tokens": meter.prompt_tokens,
        "completion_tokens": meter.completion_tokens,
        "estimated_usd": round(meter.usd, 6),
        "total_runs": total_runs,
        "total_passed": total_passed,
        "scenarios": scenario_rows,
    }


def format_comparison(current: dict, old_path: Path) -> str:
    old = json.loads(old_path.read_text(encoding="utf-8"))
    old_by_id = {item["id"]: item["pass_rate"] for item in old.get("scenarios", [])}
    lines = ["Comparison vs " + str(old_path) + ":", "scenario                     old    new    delta", "-" * 48]
    for row in current.get("scenarios", []):
        sid = row["id"]
        new_rate = row["pass_rate"]
        old_rate = old_by_id.get(sid)
        if old_rate is None:
            lines.append(f"{sid:<28} {'-':>5}  {new_rate:>5.2f}  {'new':>6}")
        else:
            delta = new_rate - old_rate
            lines.append(f"{sid:<28} {old_rate:>5.2f}  {new_rate:>5.2f}  {delta:+6.2f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1, help="runs per scenario")
    parser.add_argument("--cap-usd", type=float, default=2.0)
    parser.add_argument("--input-price", type=float, default=0.5, help="USD per million input tokens")
    parser.add_argument("--output-price", type=float, default=3.0, help="USD per million output tokens")
    parser.add_argument("--only", default="", help="comma-separated scenario ids")
    parser.add_argument("--judge", action="store_true", help="enable LLM-as-judge (default off)")
    parser.add_argument("--json", dest="json_path", nargs="?", const="__DEFAULT__", default=None,
                        help="write JSON report (defaults under backend/.tmp/evals/)")
    parser.add_argument("--compare", dest="compare_path", type=Path, default=None,
                        help="compare pass rates against a previous JSON file")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    meter = Meter(args.input_price, args.output_price)
    openai_compatible.record_usage = meter.record  # count every billed call (the ledger stays off)
    try:
        model = _build_provider()
    except Exception as exc:
        print(f"provider not configured: {type(exc).__name__}")
        return 2
    print(f"model={model.model_name} provider={settings.AI_PROVIDER} repeat={args.repeat} "
          f"judge={args.judge} cap_usd={args.cap_usd}")

    report = run_evals(
        model, repeat=max(1, args.repeat), cap_usd=args.cap_usd,
        input_price=args.input_price, output_price=args.output_price,
        only=args.only, use_judge=args.judge, meter=meter,
    )
    print(
        f"passed {report['total_passed']}/{report['total_runs']} calls={report['calls']} "
        f"prompt_tokens={report['prompt_tokens']} completion_tokens={report['completion_tokens']} "
        f"estimated_usd={report['estimated_usd']:.4f}"
    )
    if args.compare_path is not None:
        print(format_comparison(report, args.compare_path))
    if args.json_path is not None:
        out_path = _default_json_path() if args.json_path == "__DEFAULT__" else Path(args.json_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"wrote {out_path}")
    return 0 if report["total_runs"] and report["total_passed"] == report["total_runs"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

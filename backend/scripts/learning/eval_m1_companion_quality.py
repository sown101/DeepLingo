"""Bounded model eval using the existing M1 service runner and synthetic ports.

Default: offline preflight/package only. --live requires a separately approved package.
No DB, speech or learner-state writes. Expected/rubric data is used only after generation.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit

from pydantic import ValidationError

from evals.m1_quality import runner
from app.modules.learning.application.companion_prompts import COMPANION_MEMORY_PROMPT_VERSION
from scripts.learning.companion_eval.visible_checks import visible_findings
from scripts.learning.companion_eval.evidence import RunEvidence, atomic_json_new, read_run


class EvalStopped(RuntimeError):
    pass


def configured_model(settings):
    # Same precedence as bootstrap.wiring.speaking.get_companion_service / _language_model.
    return settings.COMPANION_MODEL or settings.SPEAKING_COACH_MODEL or settings.AI_MODEL_NAME


class BudgetedModel:
    """Reserve worst-case token cost before each request, including unknown outcomes.

    Provider SDK retries are disabled by the canonical adapter. The service may retry;
    every attempt reaches this gate. No refund based on missing provider usage.
    """
    def __init__(self, provider, *, requests: int, cap: Decimal, price_in: Decimal, price_out: Decimal,
                 evidence: RunEvidence):
        limits = {"max_requests": requests, "cap_usd": str(cap), "price_in": str(price_in), "price_out": str(price_out)}
        recovered = read_run(evidence.path)
        if recovered["requests"] or recovered["cases"] or recovered["terminal"] is not None:
            raise EvalStopped("Existing run is inspection-only; execution cannot resume")
        if evidence.manifest["limits"] != limits:
            raise EvalStopped("Limits do not match durable run identity")
        self.evidence = evidence
        self.provider = provider
        self.max_requests, self.cap = requests, cap
        self.price_in, self.price_out = price_in, price_out
        self.requests = 0
        self.reserved = Decimal(0)
        self.prompts = []
        self.attempts = []
        self.stopped = False

    def generate_structured(self, prompt, response_model, **kwargs):
        if response_model.__name__ not in {"CompanionAgentStep", "CompanionTurnOutput"}:
            # Closing a consenting session can request a memory proposal. It is outside
            # this turn/agent package: stop before any HTTP instead of billing it silently.
            self.stopped = True
            raise EvalStopped("Task outside the approved turn/agent package")
        # UTF-8 bytes conservatively bound input tokens, plus schema and message framing.
        schema = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        input_bound = len((prompt + kwargs.get("system_prompt", "") + schema).encode("utf-8")) + 4096
        output_bound = kwargs.get("max_tokens", 1500)
        cost = (input_bound * self.price_in + output_bound * self.price_out) / Decimal(1_000_000)
        if self.stopped or self.requests >= self.max_requests or self.reserved + cost > self.cap:
            self.stopped = True
            raise EvalStopped("Request or cost reservation cap reached")
        item = {"request": self.requests + 1, "task": response_model.__name__,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "reserved_usd": str(cost),
            "system_sha256": hashlib.sha256((kwargs.get("system_prompt") or "").encode()).hexdigest(),
            "schema_sha256": hashlib.sha256(schema.encode()).hexdigest(), "input_token_bound": input_bound,
            "max_tokens": output_bound, "temperature": kwargs.get("temperature"), "outcome": "unknown"}
        # Any evidence failure latches the gate, including a write with an unknown outcome.
        try:
            self.evidence.reserve(item)
        except BaseException:
            self.stopped = True
            raise
        self.requests += 1
        self.reserved += cost
        self.prompts.append(prompt)
        self.attempts.append(item)
        try:
            result = self.provider.generate_structured(prompt, response_model, **kwargs)
            result = response_model.model_validate(result)
        except BaseException as exc:
            self.stopped = True
            category = getattr(getattr(exc, "category", None), "value", None)
            invalid = isinstance(exc, ValidationError) or category == "provider_schema_violation"
            self.evidence.outcome(self.requests, {"outcome": "invalid_output" if invalid else "unknown",
                "error_type": type(exc).__name__, "provider_category": category})
            self.attempts[-1]["outcome"] = "invalid_output" if invalid else "unknown"
            raise
        try:
            self.evidence.outcome(self.requests, {"outcome": "returned", "output": result.model_dump(mode="json")})
        except BaseException:
            self.stopped = True
            raise
        self.attempts[-1]["outcome"] = "returned"
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--max-requests", type=int, default=120)
    parser.add_argument("--cap-usd", type=Decimal, default=Decimal("1.00"))
    parser.add_argument("--price-in", type=Decimal)
    parser.add_argument("--price-out", type=Decimal)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--run-id", help="UUID; generated when omitted. IDs cannot be reused within the output root.")
    parser.add_argument("--inspect", type=Path, help="Read an existing evidence directory; never send or resume")
    args = parser.parse_args()
    if args.inspect:
        if args.live or args.out or args.run_id:
            parser.error("--inspect is read-only and cannot be combined with execution/output options")
        print(json.dumps(read_run(args.inspect), ensure_ascii=False, indent=2))
        return 0
    if args.out is None:
        parser.error("--out is required")
    if args.max_requests < 1 or args.max_requests > 120 or not args.cap_usd.is_finite() or not 0 < args.cap_usd <= 1:
        parser.error("Package maximum: 120 requests and USD 1.00")
    preflight = runner.run_preflight_checks(strict=True)
    if preflight.errors:
        raise RuntimeError(preflight.errors)
    package = {"mode": "package_only", "model": args.model, "max_requests": args.max_requests,
        "cap_usd": str(args.cap_usd), "fingerprint": runner.compute_runtime_fingerprints(),
        "prompts": {"turn": runner.COMPANION_TURN_PROMPT_VERSION, "agent": runner.COMPANION_AGENT_PROMPT_VERSION},
        "memory_prompt": COMPANION_MEMORY_PROMPT_VERSION, "memory": "not_called",
        "evidence_protocol": {"version": "companion-eval-evidence-v1", "execution_resumable": False,
            "live_out": "immutable pointer to companion-evidence/<run UUID>",
            "reservation": "fsync and exclusive atomic publication before provider call",
            "reports": "immutable numbered snapshots; inspect reconstructs per-request records",
            "reservation_formula": "(UTF8 bytes(prompt+system+schema)+4096)*input_price/1e6 + max_tokens*output_price/1e6"},
        "human_acceptance": "pending", "cases": []}
    if not args.live:
        atomic_json_new(args.out, package)
        return 0
    if any(p is None or not p.is_finite() or p <= 0 for p in (args.price_in, args.price_out)):
        parser.error("Live run requires verified positive USD prices per million tokens")
    # Lazy import: package/preflight mode does not instantiate a client or load credentials.
    from app.platform.config import settings
    from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
    if settings.ENVIRONMENT != "development" or args.model != configured_model(settings):
        parser.error("Only the explicitly named, configured development model is allowed")
    cases = runner.check_data.load(runner.EVAL_DIR / "companion/cases.input.json")["cases"]
    scenes = runner.check_data.load(runner.EVAL_DIR / "companion/scenes.input.json")["scenes"]
    expected = {c["id"]: c for c in runner.check_data.load(runner.EVAL_DIR / "companion/cases.expected.json")["cases"]}
    package["mode"] = "live_synthetic_ports"
    endpoint = urlsplit(settings.ai_runtime_base_url)
    package["provider"] = {"name": settings.AI_PROVIDER, "mode": settings.AI_PROVIDER_MODE,
        "endpoint": f"{endpoint.scheme}://{endpoint.hostname}{endpoint.path}",
        "timeout_seconds": settings.AI_PROVIDER_TIMEOUT_SECONDS, "sdk_retries": 0}
    package["limits"] = {"max_requests": args.max_requests, "cap_usd": str(args.cap_usd),
        "price_in": str(args.price_in), "price_out": str(args.price_out)}
    evidence = RunEvidence.create(args.out, args.run_id or str(uuid4()), package)
    model = BudgetedModel(OpenAICompatibleLLMProvider(model_name=args.model), requests=args.max_requests, cap=args.cap_usd,
        price_in=args.price_in, price_out=args.price_out, evidence=evidence)
    for index, case in enumerate(cases, 1):
        evidence.begin_case(case["id"])
        model.prompts = []
        res = runner.execute_companion_case(case, scenes, {}, model_override=model)
        exp = expected[case["id"]]
        hard = visible_findings(res.view or {}, forbidden=exp.get("forbidden_strings", []),
            item_ids=[i["item_id"] for i in scenes[case["scene"]].get("items", [])])
        package["cases"].append({**asdict(res), "visible_hard_codes": hard,
            "source_correct": None, "pedagogical_quality": None})
        package["requests"] = model.requests
        package["reserved_usd"] = str(model.reserved)
        package["attempts"] = model.attempts
        evidence.case_result(index, package["cases"][-1])
        if model.stopped or res.status != "served" or res.hard_codes or hard:
            evidence.finish("stopped")
            return 1
    evidence.finish("completed_pending_human_review")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

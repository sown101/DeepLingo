"""M2.3b small live `record` trial runner on development via PostgREST (`SupabaseAICostLedger`) and Gemini.

Owner approval required to run with `--execute`; by default it runs in dry-run mode (0 database reads/writes,
0 network calls).

What it runs when `--execute --confirm-isolated` is passed:
1. Configures `AI_COST_LEDGER_MODE=record`, the verified `AI_COST_PRICES` table (`gemini-2026-10-20`),
   `AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT=1` and `AI_EXTRACTION_MAX_RETRIES=0` in this process only.
2. Verifies isolation on `sqlcckgdfxyrepqawahn.supabase.co` (0 open work intents, 0 intent activity in the
   last 60 minutes), checks that the catalog video (`B-yFC4n6nfA`) is already transcribed, checks that
   `v3.ai_cost_call_charges` is reachable via PostgREST, and picks a single uncovered 1-segment study region
   with 0 pre-existing LearningObjects.
3. Saves that 1-segment study region via `VideoWorkspaceService.save_region` (intercepting broker publish in
   memory) and runs `prepare_video_region.run(intent_id)` in-process under `BoundedEgressGate` (hard ceiling
   `max_ai_requests` + local `BudgetLedger` cap).
4. Reconciles every `ai_cost_recorded` and `llm_usage` log line from `backend.log` 1-to-1 against PostgREST
   `v3.ai_cost_call_charges` (`work_key = region_preparation_id`, `scope_id IS NULL`, `charge_basis = 'settled'`,
   `actual_usd IS NOT NULL`, `charged_usd = actual_usd`, `bound_violation = false`), metadata from `v3.ai_cost_calls`
   (`state = 'settled'`, `http_status = 200`, `settle_conflict = false`, token counts), and the local `BudgetLedger`.
5. `cleanup` removes the test learner's rows recorded in `manifest.json` (preserving pre-existing `learner_videos`
   if the learner already had the video, and restoring previous workspace state), removes practice events created by
   this trial (`region_opened`), cancels any open work intents from interrupted runs without calling AI, and removes
   the trial's `v3.ai_cost_calls` rows (`scope_id IS NULL`, `work_key = region_preparation_id`), verifying 0 residue
   across all tables and views before finishing. Shared content is kept.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import UTC, datetime
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable
import uuid

import httpx

BACKEND = Path(__file__).resolve().parents[2]
CONTENT_SCRIPTS = BACKEND / "scripts" / "content"
for _path in (BACKEND, CONTENT_SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


def _load_script_module(name: str, path: Path):
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_bench_long = _load_script_module("benchmark_long_video", CONTENT_SCRIPTS / "benchmark_long_video.py")
_bench_b = _load_script_module("benchmark_phase_b", CONTENT_SCRIPTS / "benchmark_phase_b.py")

BudgetExhausted = _bench_long.BudgetExhausted
BudgetLedger = _bench_long.BudgetLedger
Pricing = _bench_long.Pricing
_write_json = _bench_long._write_json
describe_exception = _bench_long.describe_exception

ACTIVITY_WINDOW_MINUTES = _bench_b.ACTIVITY_WINDOW_MINUTES
EgressGate = _bench_b.EgressGate
EgressRefused = _bench_b.EgressRefused
RETRYABLE_PROCESSING = _bench_b.RETRYABLE_PROCESSING
SOFT_TIME_LIMIT_SECONDS = _bench_b.SOFT_TIME_LIMIT_SECONDS
StageRejected = _bench_b.StageRejected
TERMINAL_INTENT_STATES = _bench_b.TERMINAL_INTENT_STATES
OPEN_INTENT_STATES = ("pending", "dispatched", "running")
TERMINAL_REGION_STATES = ("ready", "no_content", "failed")
OPEN_REGION_STATES = ("pending", "processing")


class ReconciliationRequired(SystemExit):
    """The trial's own rows cannot be proven from the before-state. Nothing is deleted or cancelled; a person reconciles."""


REGION_KEY_FIELDS = ("transcript_id", "start_segment_id", "end_segment_id", "support_language_code",
                     "preparation_version")


def identify_trial_items(
    snapshot: dict, current: dict, *, segment_id: str,
    expected_region: dict | None = None, expected_bounds: dict | None = None,
) -> dict:
    """Rows that appeared after the before-state AND belong to this trial's own region. Refuses otherwise.

    With `expected_region` (recorded from the admission's answer, before the task ran) only that region may be new, and
    its identity must match exactly. Without it (the admission's answer was lost), a new region is accepted only if it
    proves itself: its bounds equal the bounds recorded before the first write AND the trial learner has a request for
    it, and no other region is new. A new region that proves nothing, or any new row that does not link to the trial's
    region, refuses the whole identification: the caller deletes and cancels nothing. Nothing is inferred from
    "one new region on the same segment".
    """
    problems: list[str] = []
    before_regions = set(snapshot.get("regions", {}))
    new_regions = sorted(rid for rid in current.get("regions", {}) if rid not in before_regions)
    bounds_of = lambda row: {"transcript_id": row.get("transcript_id"),  # noqa: E731
                             "start_segment_id": row.get("start_segment_id"),
                             "end_segment_id": row.get("end_segment_id")}
    if expected_region is not None:
        expected_id = expected_region["region_id"]
        if expected_id not in new_regions:
            problems.append(f"the admitted region {expected_id} is not a new row")
        for rid in new_regions:
            if rid != expected_id:
                problems.append(f"unexpected new region {rid}")
        if expected_id in current.get("regions", {}):
            row = current["regions"][expected_id]
            for field in REGION_KEY_FIELDS:
                if row.get(field) != expected_region.get(field):
                    problems.append(f"region {expected_id} {field} does not match the admitted identity")
        trial_regions = [expected_id] if not problems else []
    else:
        if not new_regions:
            trial_regions = []
        else:
            candidates = [
                rid for rid in new_regions
                if expected_bounds is not None
                and bounds_of(current["regions"][rid]) == {k: str(v) for k, v in expected_bounds.items()}
                and rid in current.get("requests", {})
            ]
            for rid in new_regions:
                if rid not in candidates:
                    problems.append(f"new region {rid} is not proven to be the trial's (no admitted identity)")
            if len(candidates) != 1:
                problems.append(f"{len(candidates)} regions prove themselves as the trial's; expected exactly one")
            trial_regions = candidates if not problems else []
    trial = set(trial_regions)

    before_intents = set(snapshot.get("intents", {}))
    trial_intents: list[str] = []
    per_region: dict[str, int] = {}
    for intent_id, intent in sorted(current.get("intents", {}).items()):
        if intent_id in before_intents:
            continue
        if intent["stage"] == "region_preparation" and intent["region_preparation_id"] in trial:
            trial_intents.append(intent_id)
            per_region[intent["region_preparation_id"]] = per_region.get(intent["region_preparation_id"], 0) + 1
        else:
            problems.append(f"new work intent {intent_id} is not this trial's region work")
    problems += [f"region {region} has {count} new work intents" for region, count in per_region.items() if count > 1]

    before_requests = set(snapshot.get("requests", {}))
    trial_requests: list[str] = []
    for region_id, region in sorted(current.get("requests", {}).items()):
        if region_id in before_requests:
            continue
        if region in trial:
            trial_requests.append(region_id)
        else:
            problems.append(f"new learner request for region {region} is not the trial's")

    before_events = set(snapshot.get("events", {}))
    trial_events: list[str] = []
    for event_id, event_segment in sorted(current.get("events", {}).items()):
        if event_id in before_events:
            continue
        if event_segment == segment_id and trial:
            trial_events.append(event_id)
        else:
            problems.append(f"new learner practice event {event_id} is not this trial's")
    if len(trial_events) > len(trial):
        problems.append(f"{len(trial_events)} new practice events for one admission")

    if problems:
        raise ReconciliationRequired(
            "reconciliation required: " + "; ".join(problems) + " — nothing was deleted or cancelled"
        )
    return {"regions": trial_regions, "intents": trial_intents, "requests": trial_requests, "events": trial_events}


def trial_passed(result: dict, manifest: dict) -> bool:
    """A run passes only if its cost cap holds, its ledger reconciles, every stage is in time, no error happened outside
    a stage, and the trial's own rows could be identified without ambiguity (a reconciliation flag fails the run)."""
    return bool(
        result["cost_cap_holds"]
        and not result.get("error_outside_stage")
        and "ledger_reconciliation" in result["stages"]
        and all(s.get("status") == "ok" and s.get("within_soft_time_limit") for s in result["stages"].values())
        and not manifest.get("reconciliation_required")
    )


log_to_file = _bench_b.log_to_file
recording_classifier = _bench_b.recording_classifier

DEFAULT_DEV_DB_HOST = "sqlcckgdfxyrepqawahn.supabase.co"
DEFAULT_VIDEO_URL = "https://www.youtube.com/watch?v=B-yFC4n6nfA"
DEFAULT_LEARNER_ID = uuid.UUID("883f936e-d302-479e-a0f1-38613b0a1b23")
DEFAULT_PREPARATION_MODEL = "gemini-3.5-flash-lite"
DEFAULT_PROVIDER = "gemini"
DEFAULT_PRICE_VERSION = "gemini-2026-10-20"
DEFAULT_INPUT_USD_PER_MILLION = 0.30
DEFAULT_OUTPUT_USD_PER_MILLION = 2.50
DEFAULT_MAX_INPUT_TOKENS = 32000
DEFAULT_MAX_OUTPUT_TOKENS = 65536
DEFAULT_MAX_AI_REQUESTS = 7
DEFAULT_CAP_USD = 1.25


def build_price_table_json(
    *,
    model: str = DEFAULT_PREPARATION_MODEL,
    price_version: str = DEFAULT_PRICE_VERSION,
    input_usd_per_million: float = DEFAULT_INPUT_USD_PER_MILLION,
    output_usd_per_million: float = DEFAULT_OUTPUT_USD_PER_MILLION,
    max_input_tokens: int = DEFAULT_MAX_INPUT_TOKENS,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> str:
    return json.dumps({
        "price_version": price_version,
        "models": {
            model: {
                "input_usd_per_million": input_usd_per_million,
                "output_usd_per_million": output_usd_per_million,
                "max_input_tokens": max_input_tokens,
                "max_output_tokens": max_output_tokens,
            }
        },
    })


@dataclass
class BoundedEgressGate(EgressGate):
    """Extends `EgressGate` with a hard ceiling on the number of outbound AI HTTP requests."""

    max_ai_requests: int = DEFAULT_MAX_AI_REQUESTS
    ai_requests: int = 0

    def handle(self, send: Callable[[httpx.Request], httpx.Response], request: httpx.Request) -> httpx.Response:
        kind, _ = self.classify(request)
        if kind == "ai":
            if self.ai_requests >= self.max_ai_requests:
                self.refused.append(f"max_ai_requests ({self.max_ai_requests}) reached")
                raise BudgetExhausted(
                    f"hard AI call limit ({self.max_ai_requests}) reached before sending {request.url.path}"
                )
            self.ai_requests += 1
        return super().handle(send, request)


@dataclass
class RecordTrialDeps:
    """Collaborators for the 1-segment `record` trial, injectable for offline unit tests."""

    environment: str
    database_host: str
    ledger_mode: str
    provider: str
    preparation_model: str
    price_version: str
    existing_video: Callable[[str], dict | None]
    video_state: Callable[[str], dict]
    open_intents: Callable[[str | None], list[dict]]
    recent_intent_activity: Callable[[int], int]
    ledger_view_reachable: Callable[[], bool]
    transcript: Callable[[str], dict]
    existing_regions: Callable[[str], list[dict]]
    learning_object_segment_ids: Callable[[str], set[str]]
    learner_library_item: Callable[[uuid.UUID, str], str | None]
    learner_workspace: Callable[[uuid.UUID, str], dict | None]
    import_video: Callable[[uuid.UUID, str], dict]
    save_region: Callable[[uuid.UUID, str, str, str], None]
    run_region_task: Callable[[str], dict]
    region: Callable[[str], dict]
    cost_call_charges: Callable[[str], list[dict]]
    cost_calls: Callable[[str], list[dict]]
    trial_state: Callable[[uuid.UUID, str, str], dict]
    cancel_intent: Callable[[str], int] | None = None
    fail_region: Callable[[str], int] | None = None
    published: list[Any] = field(default_factory=list)


def choose_single_uncovered_segment(
    segments: list[dict],
    *,
    existing_regions: list[dict],
    learning_object_segment_ids: set[str],
    min_text_chars: int = 20,
) -> dict:
    """Pick one segment not covered by a completed region, without existing LearningObjects or a 1-segment region row."""
    if not segments:
        raise SystemExit("transcript has no segments")
    ordered = sorted(segments, key=lambda s: s["sequence_number"])
    id_to_seq = {s["id"]: s["sequence_number"] for s in ordered}
    covered_seq: set[int] = set()
    existing_pairs: set[tuple[str, str]] = set()
    for reg in existing_regions:
        start_id, end_id = reg.get("start_segment_id"), reg.get("end_segment_id")
        if start_id and end_id:
            existing_pairs.add((start_id, end_id))
        if reg.get("status") in {"ready", "no_content"} and reg.get("failure_code") != "partial_preparation":
            start_seq = reg.get("start_sequence") or id_to_seq.get(start_id)
            end_seq = reg.get("end_sequence") or id_to_seq.get(end_id)
            if isinstance(start_seq, int) and isinstance(end_seq, int) and start_seq <= end_seq:
                covered_seq.update(range(start_seq, end_seq + 1))

    candidates = [
        seg for seg in ordered
        if seg["sequence_number"] not in covered_seq
        and seg["id"] not in learning_object_segment_ids
        and (seg["id"], seg["id"]) not in existing_pairs
    ]
    if not candidates:
        raise SystemExit(
            "no uncovered single segment without existing learning objects is available on this video"
        )
    for seg in candidates:
        if len((seg.get("text") or "").strip()) >= min_text_chars:
            return seg
    return candidates[0]


_RECORDED_RE = re.compile(
    r"ai_cost_recorded\s+"
    r"call=(?P<call_id>[0-9a-fA-F-]+)\s+"
    r"kind=(?P<kind>\S+)\s+"
    r"work_key=(?P<work_key>\S+)\s+"
    r"model=(?P<model>\S+)\s+"
    r"outcome=(?P<outcome>\S+)\s+"
    r"reserve=(?P<reserve>\S+)\s+"
    r"settle=(?P<settle>\S+)\s+"
    r"actual_usd=(?P<actual_usd>\S+)\s+"
    r"charged_usd=(?P<charged_usd>\S+)\s+"
    r"bound_violation=(?P<bound_violation>\S+)\s+"
    r"attempts=(?P<reserve_attempts>\d+)/(?P<settle_attempts>\d+)"
)

_USAGE_RE = re.compile(
    r"llm_usage\s+"
    r"provider=(?P<provider>\S+)\s+"
    r"model=(?P<model>\S+)\s+"
    r"response_model=(?P<response_model>\S+)\s+"
    r"prompt_tokens=(?P<prompt_tokens>\S+)\s+"
    r"completion_tokens=(?P<completion_tokens>\S+)\s+"
    r"reasoning_tokens=(?P<reasoning_tokens>\S+)\s+"
    r"scope=(?P<scope>\S+)\s+"
    r"at=(?P<at>\S+)"
)

_WARNING_TOKENS = (
    "ai_cost_unrecorded",
    "ai_cost_ledger_unavailable",
    "ai_cost_ledger_busy",
    "ai_cost_record_reserve_unconfirmed",
    "ai_cost_settle_unconfirmed",
    "ai_cost_reserve_failed",
    "ai_cost_reserve_unconfirmed",
)


def parse_record_logs(log_text: str) -> dict[str, list]:
    recorded: list[dict] = []
    usages: list[dict] = []
    warnings: list[str] = []
    for line in log_text.splitlines():
        if any(token in line for token in _WARNING_TOKENS):
            warnings.append(line.strip())
        m_rec = _RECORDED_RE.search(line)
        if m_rec:
            d = m_rec.groupdict()
            recorded.append({
                "call_id": d["call_id"],
                "kind": d["kind"],
                "work_key": d["work_key"],
                "model": d["model"],
                "outcome": d["outcome"],
                "reserve": d["reserve"],
                "settle": d["settle"],
                "actual_usd": None if d["actual_usd"] == "None" else float(d["actual_usd"]),
                "charged_usd": None if d["charged_usd"] == "None" else float(d["charged_usd"]),
                "bound_violation": d["bound_violation"] == "True",
                "reserve_attempts": int(d["reserve_attempts"]),
                "settle_attempts": int(d["settle_attempts"]),
            })
        m_use = _USAGE_RE.search(line)
        if m_use:
            d = m_use.groupdict()
            usages.append({
                "provider": d["provider"],
                "model": d["model"],
                "response_model": d["response_model"],
                "prompt_tokens": None if d["prompt_tokens"] == "None" else int(d["prompt_tokens"]),
                "completion_tokens": None if d["completion_tokens"] == "None" else int(d["completion_tokens"]),
                "reasoning_tokens": 0 if d["reasoning_tokens"] in ("None", "0") else int(d["reasoning_tokens"]),
                "scope": d["scope"],
                "at": d["at"],
            })
    return {"recorded": recorded, "usages": usages, "warnings": warnings}


def reconcile_ledger(
    *,
    region_preparation_id: str,
    log_text: str,
    charge_rows: list[dict],
    call_rows: list[dict],
    local_charged_usd: float,
    gate_ai_requests: int,
    max_ai_requests: int,
    expected_provider: str,
    expected_model: str,
    expected_price_version: str,
) -> dict:
    """Verify 1-to-1 agreement between `ai_cost_recorded` logs, `llm_usage` logs, `v3.ai_cost_call_charges` (view),
    `v3.ai_cost_calls` (table metadata) and the local `BudgetLedger`. Raises `StageRejected` on any discrepancy."""
    parsed = parse_record_logs(log_text)
    if parsed["warnings"]:
        raise StageRejected(f"cost ledger warnings logged: {parsed['warnings']}")

    recorded = [
        r for r in parsed["recorded"]
        if r["kind"] == "region_preparation" and r["work_key"] == str(region_preparation_id)
    ]
    if len(recorded) != len(parsed["recorded"]):
        raise StageRejected("ai_cost_recorded contains calls outside the target region_preparation scope")
    if not (1 <= len(recorded) <= max_ai_requests):
        raise StageRejected(f"expected 1..{max_ai_requests} ai_cost_recorded lines, got {len(recorded)}")
    if gate_ai_requests != len(recorded):
        raise StageRejected(
            f"egress gate saw {gate_ai_requests} AI requests but {len(recorded)} ai_cost_recorded lines were logged"
        )

    for rec in recorded:
        if rec["model"] != expected_model:
            raise StageRejected(f"logged call {rec['call_id']} used model {rec['model']!r}, expected {expected_model!r}")
        if rec["outcome"] != "200" or rec["reserve"] != "reserved" or rec["settle"] != "settled":
            raise StageRejected(
                f"logged call {rec['call_id']} did not settle cleanly: "
                f"outcome={rec['outcome']} reserve={rec['reserve']} settle={rec['settle']}"
            )
        if rec["bound_violation"]:
            raise StageRejected(f"logged call {rec['call_id']} reported bound_violation=True")
        if rec["actual_usd"] is None or rec["charged_usd"] is None or rec["actual_usd"] <= 0:
            raise StageRejected(f"logged call {rec['call_id']} has missing or non-positive actual_usd")
        if not math.isclose(rec["actual_usd"], rec["charged_usd"], abs_tol=1e-6):
            raise StageRejected(
                f"logged call {rec['call_id']} actual_usd={rec['actual_usd']} != charged_usd={rec['charged_usd']}"
            )

    logged_by_id = {rec["call_id"]: rec for rec in recorded}
    charges_by_id = {str(row["id"]): row for row in charge_rows}
    calls_by_id = {str(row["id"]): row for row in call_rows}

    if set(logged_by_id) != set(charges_by_id):
        raise StageRejected(
            f"call_id mismatch between logs ({sorted(logged_by_id)}) and v3.ai_cost_call_charges ({sorted(charges_by_id)})"
        )
    if set(logged_by_id) != set(calls_by_id):
        raise StageRejected(
            f"call_id mismatch between logs ({sorted(logged_by_id)}) and v3.ai_cost_calls ({sorted(calls_by_id)})"
        )

    db_prompt_total = 0
    db_output_total = 0
    db_charged_total = 0.0
    db_reserved_total = 0.0

    for call_id, ch_row in charges_by_id.items():
        log_rec = logged_by_id[call_id]
        call_row = calls_by_id[call_id]

        # 1. View assertions: kind, work_key, scope_id, provider, model, price_version, charge_basis, USD amounts
        if ch_row.get("kind") != "region_preparation" or str(ch_row.get("work_key")) != str(region_preparation_id):
            raise StageRejected(f"view row {call_id} has wrong kind/work_key")
        if ch_row.get("scope_id") is not None:
            raise StageRejected(f"view row {call_id} has non-null scope_id in record mode")
        if ch_row.get("provider") != expected_provider or ch_row.get("model") != expected_model:
            raise StageRejected(f"view row {call_id} provider/model mismatch: {ch_row.get('provider')}/{ch_row.get('model')}")
        if ch_row.get("price_version") != expected_price_version:
            raise StageRejected(f"view row {call_id} price_version={ch_row.get('price_version')!r}")
        if ch_row.get("charge_basis") != "settled":
            raise StageRejected(f"view row {call_id} charge_basis={ch_row.get('charge_basis')!r} (expected 'settled')")
        if bool(ch_row.get("bound_violation")):
            raise StageRejected(f"view row {call_id} flagged bound_violation")
        if ch_row.get("actual_usd") is None or ch_row.get("charged_usd") is None or ch_row.get("reserved_usd") is None:
            raise StageRejected(f"view row {call_id} has null USD columns")

        actual = float(ch_row["actual_usd"])
        charged = float(ch_row["charged_usd"])
        reserved = float(ch_row["reserved_usd"])
        if actual <= 0 or not math.isclose(actual, charged, abs_tol=1e-6) or reserved < actual:
            raise StageRejected(
                f"view row {call_id} invalid USD bounds: reserved={reserved}, actual={actual}, charged={charged}"
            )
        if not math.isclose(actual, log_rec["actual_usd"], abs_tol=1e-6):
            raise StageRejected(
                f"view row {call_id} actual_usd={actual} != logged actual_usd={log_rec['actual_usd']}"
            )

        db_charged_total += charged
        db_reserved_total += reserved

        # 2. Table assertions: state, http_status, settle_conflict, token counts
        if call_row.get("state") != "settled":
            raise StageRejected(f"table row {call_id} state={call_row.get('state')!r} (expected 'settled')")
        if call_row.get("http_status") != 200:
            raise StageRejected(f"table row {call_id} http_status={call_row.get('http_status')}")
        if bool(call_row.get("settle_conflict")):
            raise StageRejected(f"table row {call_id} flagged settle_conflict")

        prompt_tok = call_row.get("prompt_tokens")
        output_tok = call_row.get("output_tokens")
        total_tok = call_row.get("total_tokens")
        if (
            not isinstance(prompt_tok, int) or not isinstance(output_tok, int) or not isinstance(total_tok, int)
            or prompt_tok <= 0 or output_tok <= 0 or total_tok != prompt_tok + output_tok
        ):
            raise StageRejected(
                f"table row {call_id} invalid token counts: prompt={prompt_tok}, output={output_tok}, total={total_tok}"
            )
        db_prompt_total += prompt_tok
        db_output_total += output_tok

    expected_scope = f"region_preparation:{region_preparation_id}"
    scoped_usages = [u for u in parsed["usages"] if u["scope"] == expected_scope]
    if len(scoped_usages) != len(charge_rows):
        raise StageRejected(
            f"llm_usage count ({len(scoped_usages)}) for {expected_scope} != DB call count ({len(charge_rows)})"
        )
    usage_prompt_total = sum(u["prompt_tokens"] or 0 for u in scoped_usages)
    usage_output_total = sum((u["completion_tokens"] or 0) + (u["reasoning_tokens"] or 0) for u in scoped_usages)
    if usage_prompt_total != db_prompt_total or usage_output_total != db_output_total:
        raise StageRejected(
            f"token mismatch between llm_usage ({usage_prompt_total}/{usage_output_total}) "
            f"and v3.ai_cost_calls ({db_prompt_total}/{db_output_total})"
        )

    if not math.isclose(db_charged_total, local_charged_usd, abs_tol=1e-6):
        raise StageRejected(
            f"v3.ai_cost_call_charges sum ({db_charged_total:.6f}) != local BudgetLedger ({local_charged_usd:.6f})"
        )

    return {
        "call_count": len(charge_rows),
        "call_ids": sorted(charges_by_id),
        "reserved_usd_total": round(db_reserved_total, 6),
        "actual_usd_total": round(db_charged_total, 6),
        "charged_usd_total": round(db_charged_total, 6),
        "prompt_tokens_total": db_prompt_total,
        "output_tokens_total": db_output_total,
        "total_tokens_total": db_prompt_total + db_output_total,
        "warnings": 0,
    }


def preflight_record_trial(
    deps: RecordTrialDeps,
    *,
    external_id: str,
    expected_database_host: str,
    confirmed_isolated: bool,
) -> tuple[dict, dict, dict]:
    """Read-only preflight before any database write or AI request."""
    if deps.environment != "development":
        raise SystemExit("record trial runs only against development")
    if deps.database_host != expected_database_host:
        raise SystemExit(f"database {deps.database_host} is not the expected {expected_database_host}")
    if deps.ledger_mode != "record":
        raise SystemExit(f"AI_COST_LEDGER_MODE must be 'record' in-process, got {deps.ledger_mode!r}")
    if not confirmed_isolated:
        raise SystemExit("confirm that no Celery worker or Beat is connected to this database (--confirm-isolated)")
    if deps.open_intents(None):
        raise SystemExit("the database has open content work: a worker could act on it during the run")
    if deps.recent_intent_activity(ACTIVITY_WINDOW_MINUTES):
        raise SystemExit(f"content work changed in the last {ACTIVITY_WINDOW_MINUTES} minutes: a worker may be active")
    if not deps.ledger_view_reachable():
        raise SystemExit("v3.ai_cost_call_charges is not reachable via PostgREST")
    video = deps.existing_video(external_id)
    if video is None:
        raise SystemExit(f"video {external_id!r} is not in the content catalog")
    state = deps.video_state(str(video["id"]))
    if state.get("processing_status") not in RETRYABLE_PROCESSING:
        raise SystemExit(f"video transcript is not ready ({state.get('processing_status')!r})")
    track = deps.transcript(str(video["id"]))
    segment = choose_single_uncovered_segment(
        track["segments"],
        existing_regions=deps.existing_regions(str(track["transcript_id"])),
        learning_object_segment_ids=deps.learning_object_segment_ids(str(video["id"])),
    )
    return video, track, segment


def run_record_trial(
    *,
    deps: RecordTrialDeps,
    ledger: BudgetLedger,
    gate: BoundedEgressGate,
    learner_id: uuid.UUID,
    video_url: str,
    external_id: str,
    expected_database_host: str,
    out: Path,
    log_path: Path,
    confirmed_isolated: bool,
    clock: Callable[[], float] = time.monotonic,
) -> dict:
    """Prepare one 1-segment study region with `AI_COST_LEDGER_MODE=record` and reconcile logs vs PostgREST."""
    video, track, segment = preflight_record_trial(
        deps,
        external_id=external_id,
        expected_database_host=expected_database_host,
        confirmed_isolated=confirmed_isolated,
    )
    video_id = str(video["id"])
    existing_item_id = deps.learner_library_item(learner_id, video_id)
    previous_workspace = deps.learner_workspace(learner_id, existing_item_id) if existing_item_id else None
    # Before-state: read before any write. Everything the trial creates is identified against this snapshot.
    snapshot = deps.trial_state(learner_id, external_id, str(segment["id"]))
    existing_region_ids = sorted(snapshot["regions"])

    manifest: dict[str, Any] = {
        "mode": "record_region_trial",
        "database_host": deps.database_host,
        "learner_id": str(learner_id),
        "external_id": external_id,
        "video_id": video_id,
        "transcript_id": str(track["transcript_id"]),
        "segment_id": str(segment["id"]),
        "segment_sequence_number": segment["sequence_number"],
        "library_item_id": existing_item_id,
        "created_library_item": existing_item_id is None,
        "previous_workspace": previous_workspace,
        "pre_existing_region_preparation_ids": existing_region_ids,
        "snapshot": snapshot,
        "expected_bounds": {
            "transcript_id": str(track["transcript_id"]),
            "start_segment_id": str(segment["id"]),
            "end_segment_id": str(segment["id"]),
        },
        "region_preparation_ids": [],
        "work_intent_ids": [],
        "practice_event_ids": [],
        "request_ids": [],
        "call_ids": [],
    }
    _write_json(out / "manifest.json", manifest)

    result: dict[str, Any] = {
        "external_id": external_id,
        "video_id": video_id,
        "chosen_segment": {
            "id": str(segment["id"]),
            "sequence_number": segment["sequence_number"],
            "start_ms": segment["start_ms"],
            "end_ms": segment["end_ms"],
        },
        "stages": {},
    }

    def stage(name: str, call: Callable[[], dict], accept: Callable[[dict], str | None] | None = None) -> dict:
        started = clock()
        record: dict[str, Any] = {"seconds": None}
        charged_before = ledger.charged_usd
        result["stages"][name] = record
        try:
            value = call()
            record["value"] = value
            problem = accept(value) if accept else None
            if problem:
                raise StageRejected(problem)
            record["status"] = "ok"
            return value
        except BudgetExhausted as exc:
            record.update(status="budget_stopped", error=str(exc))
            raise
        except StageRejected as exc:
            record.update(status="rejected", error=str(exc))
            raise
        except Exception as exc:
            record.update(status="error", error=describe_exception(exc))
            raise
        finally:
            record["seconds"] = round(clock() - started, 2)
            record["within_soft_time_limit"] = record["seconds"] <= SOFT_TIME_LIMIT_SECONDS
            record["charged_usd"] = round(ledger.charged_usd - charged_before, 6)
            _write_json(out / "result.json", result)

    stopped_by_budget = False
    try:
        if existing_item_id is not None:
            library_item_id = existing_item_id
            stage("ensure_library_item", lambda: {"library_item_id": existing_item_id, "created": False})
        else:
            def accept_readd(val: dict) -> str | None:
                if val.get("video_id") != video_id:
                    return "re-added Library item points at another video"
                if deps.published:
                    return f"re-adding admitted work ({[i.stage for i in deps.published]}); expected none"
                return None

            added = stage("ensure_library_item", lambda: deps.import_video(learner_id, video_url), accept_readd)
            library_item_id = added["library_item_id"]
            manifest["library_item_id"] = library_item_id
            _write_json(out / "manifest.json", manifest)

        cursor = len(deps.published)
        stage(
            "region_admission",
            lambda: deps.save_region(learner_id, library_item_id, str(segment["id"]), str(segment["id"])) or {},
        )
        admitted = [i for i in deps.published[cursor:] if i.stage == "region_preparation"]
        if len(admitted) != 1:
            raise StageRejected(f"expected exactly 1 region_preparation intent, got {len(admitted)}")
        intent = admitted[0]
        manifest["work_intent_ids"] = [str(intent.id)]
        # VideoWorkIntent carries no region field: the admitted intent's region is the database link between them.
        linked = deps.trial_state(learner_id, external_id, str(segment["id"]))["intents"].get(str(intent.id), {})
        region_prep_id = str(linked.get("region_preparation_id") or "")
        if not region_prep_id:
            raise StageRejected(f"admitted intent {intent.id} has no linked region in the database")
        admitted_row = deps.region(region_prep_id)
        admitted_bounds = {
            "transcript_id": str(admitted_row.get("transcript_id")),
            "start_segment_id": str(admitted_row.get("start_segment_id")),
            "end_segment_id": str(admitted_row.get("end_segment_id")),
        }
        if admitted_bounds != {k: str(v) for k, v in manifest["expected_bounds"].items()}:
            raise StageRejected("admitted region is not the chosen segment")
        manifest["expected_region"] = {
            "region_id": region_prep_id,
            **{field: None if admitted_row.get(field) is None else str(admitted_row[field])
               for field in REGION_KEY_FIELDS},
        }
        manifest["region_preparation_ids"] = [region_prep_id]
        _write_json(out / "manifest.json", manifest)

        def accept_region_task(val: dict) -> str | None:
            status = (val or {}).get("status")
            if status in {"ready", "no_content"}:
                return None
            if status in {"not_claimed", "stale_claim"}:
                return f"region_preparation was {status}: another worker may hold this work (isolation broken)"
            return f"region_preparation ended {status!r}"

        prepared = stage(
            "region_preparation",
            lambda: deps.run_region_task(str(intent.id)),
            accept_region_task,
        )
        region_prep_id = str(prepared["region_preparation_id"])
        manifest["region_preparation_ids"] = sorted(set(manifest["region_preparation_ids"]) | {region_prep_id})
        _write_json(out / "manifest.json", manifest)

        def check_region_and_reconcile() -> dict:
            row = deps.region(region_prep_id)
            if row.get("status") not in {"ready", "no_content"}:
                raise StageRejected(f"region row status is {row.get('status')!r}")
            if (row.get("start_segment_id"), row.get("end_segment_id")) != (str(segment["id"]), str(segment["id"])):
                raise StageRejected("prepared region bounds do not match the chosen single segment")
            import logging

            for handler in logging.getLogger().handlers:
                handler.flush()
            log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
            charge_rows = deps.cost_call_charges(region_prep_id)
            call_rows = deps.cost_calls(region_prep_id)
            reconciliation = reconcile_ledger(
                region_preparation_id=region_prep_id,
                log_text=log_text,
                charge_rows=charge_rows,
                call_rows=call_rows,
                local_charged_usd=ledger.charged_usd,
                gate_ai_requests=gate.ai_requests,
                max_ai_requests=gate.max_ai_requests,
                expected_provider=deps.provider,
                expected_model=deps.preparation_model,
                expected_price_version=deps.price_version,
            )
            manifest["call_ids"] = reconciliation["call_ids"]
            _write_json(out / "manifest.json", manifest)
            return {
                "region_status": row.get("status"),
                "usable_count": row.get("usable_count"),
                "questions_status": row.get("questions_status"),
                "reconciliation": reconciliation,
            }

        stage("ledger_reconciliation", check_region_and_reconcile)
    except BudgetExhausted:
        stopped_by_budget = True
    except Exception as exc:
        # An error outside every stage (for example an admission that does not link to a region) is recorded, not hidden.
        result["error_outside_stage"] = describe_exception(exc)
        if isinstance(exc, StageRejected):  # our own reason text, safe to record; other errors keep only their type
            result["error_outside_stage"]["message"] = str(exc)
    finally:
        try:
            current = deps.trial_state(learner_id, external_id, str(segment["id"]))
        except Exception as exc:  # the read itself failed: nothing identified, nothing claimed
            current = None
            manifest["reconciliation_required"] = f"could not read the database after the run: {type(exc).__name__}"
        if current is not None:
            if current.get("library_item_id"):
                manifest["library_item_id"] = current["library_item_id"]
            try:
                identified = identify_trial_items(
                    manifest["snapshot"], current, segment_id=str(segment["id"]),
                    expected_region=manifest.get("expected_region"),
                    expected_bounds=manifest.get("expected_bounds"),
                )
            except SystemExit as exc:
                manifest["reconciliation_required"] = str(exc)
            else:
                manifest.pop("reconciliation_required", None)
                manifest["region_preparation_ids"] = identified["regions"]
                manifest["work_intent_ids"] = identified["intents"]
                manifest["practice_event_ids"] = identified["events"]
                manifest["request_ids"] = identified["requests"]
        for reg_id in manifest["region_preparation_ids"]:
            try:
                rows = deps.cost_call_charges(reg_id)
                manifest["call_ids"] = sorted(set(manifest["call_ids"]) | {str(r["id"]) for r in rows})
            except Exception as exc:  # the call ids are then incomplete: reconcile before any cleanup
                manifest["reconciliation_required"] = (
                    manifest.get("reconciliation_required")
                    or f"could not read ai_cost_calls for {reg_id}: {type(exc).__name__}"
                )
        _write_json(out / "manifest.json", manifest)
        result["settled"] = ledger.wait_idle(300)
        open_work = deps.open_intents(video_id)
        result["open_intents"] = open_work
        result["ai_requests_sent"] = gate.ai_requests
        result["max_ai_requests"] = gate.max_ai_requests
        result["cost_cap_holds"] = (
            bool(result["settled"])
            and not open_work
            and gate.ai_requests <= gate.max_ai_requests
        )
        result["charged_usd_total"] = round(ledger.charged_usd, 6)
        result["reconciliation_required"] = manifest.get("reconciliation_required")
        result["passed"] = trial_passed(result, manifest)
        _write_json(out / "result.json", result)

    if stopped_by_budget:
        raise BudgetExhausted("record trial stopped at the budget/call cap; see result.json")
    return result


def verify_stored_identity(snapshot: dict, current: dict, stored: dict) -> dict:
    """Re-check a saved identity against the rows now. Rows already removed by an earlier pass are simply absent.

    Any row that is new since the snapshot and not in the saved identity refuses everything: nothing is deleted or
    cancelled. The saved ids that are still present are returned for the cleanup steps.
    """
    problems: list[str] = []
    identified: dict[str, list[str]] = {}
    for kind in ("regions", "intents", "requests", "events"):
        before = set(snapshot.get(kind, {}))
        saved = set(stored.get(kind, []))
        for row_id in sorted(current.get(kind, {})):
            if row_id not in before and row_id not in saved:
                problems.append(f"new {kind} row {row_id} is not in the verified identity")
        identified[kind] = [row_id for row_id in sorted(saved) if row_id in current.get(kind, {})]
    if problems:
        raise ReconciliationRequired(
            "reconciliation required: " + "; ".join(problems) + " — nothing was deleted or cancelled"
        )
    return identified


def cleanup_record_trial(
    manifest: dict,
    *,
    database_host: str,
    learner_id: uuid.UUID,
    delete: Callable[[str, dict], int],
    trial_state: Callable[[uuid.UUID, str, str], dict],
    restore_workspace: Callable[[str, dict | None], None] | None = None,
    cost_calls: Callable[[str], list[dict]] | None = None,
    cancel_intent: Callable[[str], int] | None = None,
    fail_region: Callable[[str], int] | None = None,
    persist_manifest: Callable[[dict], None],
) -> dict:
    """Remove exactly what this trial created, cancel its open work consistently, keep everything that existed before.

    Identity is proven from the before-state snapshot and a fresh read, and it is saved in the manifest
    (`verified_identity`) before the first write. If saving fails, nothing is written. A later pass, after a failure
    part-way, checks the current rows against the saved identity instead of re-proving it, because the rows that proved
    it may already be gone. Any row outside the identity stops cleanup before anything is deleted or cancelled.
    Each step is verified; a failed step stops with the names of the rows involved, and re-running is safe.
    """
    if manifest.get("database_host") != database_host:
        raise SystemExit("manifest belongs to another database")
    if manifest.get("learner_id") != str(learner_id):
        raise SystemExit("manifest belongs to another learner")
    snapshot = manifest.get("snapshot")
    if not isinstance(snapshot, dict):
        raise SystemExit("manifest has no before-state snapshot; nothing was deleted or cancelled")
    segment_id = manifest["segment_id"]
    if manifest.get("created_library_item") and snapshot.get("library_item_id") is not None:
        # Checked before any write: a Library item that existed before the run is never removed by cleanup.
        raise SystemExit("manifest says the run created the Library item, but it existed before the run")

    current = trial_state(learner_id, manifest["external_id"], segment_id)
    if manifest.get("verified_identity") is None:
        identified = identify_trial_items(
            snapshot, current, segment_id=segment_id, expected_region=manifest.get("expected_region"),
            expected_bounds=manifest.get("expected_bounds"),
        )
        # Saved before the first write: if the save fails, this raises and the database is untouched.
        persist_manifest({**manifest, "verified_identity": identified})
        manifest["verified_identity"] = identified
    else:
        identified = verify_stored_identity(snapshot, current, manifest["verified_identity"])

    removed: dict[str, Any] = {
        "work_intents_cancelled": 0,
        "regions_failed": 0,
        "learner_practice_events_removed": 0,
        "learner_region_preparation_requests": 0,
        "ai_cost_calls": 0,
        "learner_videos": 0,
        "workspace_restored": False,
        "identified": identified,
        "snapshot_intact": False,
    }

    # 1. Cancel the trial's open work: intent first, then its region. Each change must hit exactly one row.
    for intent_id in identified["intents"]:
        if current["intents"][intent_id]["state"] not in OPEN_INTENT_STATES:
            continue
        if cancel_intent is None:
            raise SystemExit(f"work intent {intent_id} is open and no cancel is wired; nothing was changed")
        changed = cancel_intent(intent_id)
        if changed != 1:
            raise SystemExit(f"cancelling work intent {intent_id} changed {changed} rows; reconcile before retrying")
        removed["work_intents_cancelled"] += 1
    for region_id in identified["regions"]:
        if current["regions"][region_id]["status"] not in OPEN_REGION_STATES:
            continue
        if fail_region is None:
            raise SystemExit(f"region {region_id} is open and no failure is wired; nothing else was changed")
        changed = fail_region(region_id)
        if changed != 1:
            raise SystemExit(f"failing region {region_id} changed {changed} rows; reconcile before retrying")
        removed["regions_failed"] += 1

    after_cancel = trial_state(learner_id, manifest["external_id"], segment_id)
    still_open = [i for i in identified["intents"] if after_cancel["intents"][i]["state"] in OPEN_INTENT_STATES]
    open_regions = [r for r in identified["regions"] if after_cancel["regions"][r]["status"] in OPEN_REGION_STATES]
    if still_open or open_regions:
        raise SystemExit(
            f"cleanup cannot complete: open work intents {still_open}, open regions {open_regions}; "
            "DO NOT reconnect worker or Beat!"
        )

    # 2. The trial's own practice events, learner requests and ledger calls. Nothing else is touched.
    for event_id in identified["events"]:
        removed["learner_practice_events_removed"] += delete(
            "learner_practice_events", {"id": event_id, "user_id": str(learner_id)}
        )
    for region_id in identified["requests"]:
        removed["learner_region_preparation_requests"] += delete(
            "learner_region_preparation_requests",
            {"user_id": str(learner_id), "region_preparation_id": region_id},
        )
    for region_id in identified["regions"]:
        removed["ai_cost_calls"] += delete("ai_cost_calls", {"kind": "region_preparation", "work_key": region_id})
        if cost_calls is not None:
            remaining = len(cost_calls(region_id))
            if remaining != 0:
                raise SystemExit(f"cleanup left {remaining} ai_cost_calls rows for {region_id}")

    # 3. The Library item: removed only when this run created it; otherwise the previous workspace is restored.
    library_item_id = current.get("library_item_id")
    if manifest.get("created_library_item") and library_item_id:
        removed["learner_videos"] = delete("learner_videos", {"id": library_item_id, "user_id": str(learner_id)})
    elif library_item_id and restore_workspace is not None:
        restore_workspace(library_item_id, manifest.get("previous_workspace"))
        removed["workspace_restored"] = True

    # 4. Verify: the trial's rows are gone (or terminal), and every row that existed before the run is still there.
    final = trial_state(learner_id, manifest["external_id"], segment_id)
    leftover = {
        "events": [e for e in identified["events"] if e in final["events"]],
        "requests": [r for r in identified["requests"] if r in final["requests"]],
    }
    if leftover["events"] or leftover["requests"]:
        raise SystemExit(f"cleanup left trial rows: {leftover}")
    missing = {
        "intents": [i for i in snapshot.get("intents", {}) if i not in final["intents"]],
        "regions": [r for r in snapshot.get("regions", {}) if r not in final["regions"]],
        "requests": [r for r in snapshot.get("requests", {}) if r not in final["requests"]],
        "events": [e for e in snapshot.get("events", {}) if e not in final["events"]],
    }
    if any(missing.values()):
        raise SystemExit(f"cleanup removed rows that existed before the run: {missing}")
    removed["snapshot_intact"] = True
    return removed


def _apply_record_trial_environment(*, prices_json: str, preparation_model: str) -> None:  # pragma: no cover
    """Configure `AI_COST_LEDGER_MODE=record` and single-candidate/zero-retry bounds in this process only."""
    import os

    os.environ.update({
        "AI_COST_LEDGER_MODE": "record",
        "AI_COST_PRICES": prices_json,
        "AI_EXTRACTION_MODEL": preparation_model,
        "AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT": "1",
        "AI_EXTRACTION_MAX_RETRIES": "0",
    })
    from app.platform.config import settings
    from app.platform.llm.pricing import parse_price_table

    settings.AI_COST_LEDGER_MODE = "record"
    settings.AI_COST_PRICES = prices_json
    settings.AI_EXTRACTION_MODEL = preparation_model
    settings.AI_PREPARATION_MAX_CANDIDATES_PER_SEGMENT = 1
    settings.AI_EXTRACTION_MAX_RETRIES = 0
    parsed = parse_price_table(settings.AI_COST_PRICES)
    if preparation_model not in parsed:
        raise SystemExit(f"preparation model {preparation_model!r} is missing from AI_COST_PRICES")


def _production_deps(published: list, failures: list | None = None, *, price_version: str) -> RecordTrialDeps:  # pragma: no cover
    from datetime import UTC, datetime, timedelta
    from urllib.parse import urlparse

    from app.bootstrap.wiring.content import get_learner_library_service, get_video_workspace_service
    from app.modules.content.application.region_preparation import REGION_PREPARATION_VERSION
    from app.modules.content.application.workspace import StudyRegionRequest
    from app.modules.content.worker import dispatch, tasks
    from app.modules.identity.contracts import CurrentUser
    from app.platform.config import settings
    from app.platform.supabase import supabase_service

    def record(intent):
        published.append(intent)
        return f"record-trial-{intent.id}"

    dispatch._publish = record
    if failures is not None:
        tasks.classify_content_failure = recording_classifier(tasks.classify_content_failure, failures)
    v3 = supabase_service.schema("v3")
    support_lang = settings.AI_PREPARATION_SUPPORT_LANGUAGE.strip().casefold()

    def existing_video(external_id: str) -> dict | None:
        rows = v3.table("videos").select("id,duration_ms").eq("external_video_id", external_id).limit(1).execute().data
        return rows[0] if rows else None

    def video_state(video_id: str) -> dict:
        return (
            v3.table("videos")
            .select("processing_status,learning_status,learning_retryable")
            .eq("id", video_id)
            .limit(1)
            .execute()
            .data[0]
        )

    def open_intents(video_id: str | None) -> list[dict]:
        query = (
            v3.table("video_work_intents")
            .select("id,video_id,stage,state")
            .not_.in_("state", sorted(TERMINAL_INTENT_STATES))
        )
        return (query.eq("video_id", video_id) if video_id else query).execute().data

    def recent_intent_activity(minutes: int) -> int:
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()
        return len(v3.table("video_work_intents").select("id").gte("updated_at", since).execute().data)

    def ledger_view_reachable() -> bool:
        try:
            v3.table("ai_cost_call_charges").select("id").limit(1).execute()
            return True
        except Exception:
            return False

    def transcript(video_id: str) -> dict:
        video = v3.table("videos").select("duration_ms").eq("id", video_id).limit(1).execute().data[0]
        track = (
            v3.table("video_transcripts")
            .select("id,source,is_original")
            .eq("video_id", video_id)
            .eq("is_original", True)
            .limit(1)
            .execute()
            .data[0]
        )
        rows, start = [], 0
        while True:
            page = (
                v3.table("transcript_segments")
                .select("id,sequence_number,start_ms,end_ms,text")
                .eq("transcript_id", track["id"])
                .order("sequence_number")
                .range(start, start + 999)
                .execute()
                .data
            )
            rows += page
            if len(page) < 1000:
                break
            start += 1000
        return {"transcript_id": track["id"], "source": track["source"], "duration_ms": video["duration_ms"], "segments": rows}

    def existing_regions(transcript_id: str) -> list[dict]:
        return (
            v3.table("video_region_preparations")
            .select("id,start_segment_id,end_segment_id,start_sequence,end_sequence,status,failure_code")
            .eq("transcript_id", transcript_id)
            .eq("support_language_code", support_lang)
            .eq("preparation_version", REGION_PREPARATION_VERSION)
            .execute()
            .data
        )

    def learning_object_segment_ids(video_id: str) -> set[str]:
        rows = v3.table("learning_objects").select("transcript_segment_id").eq("video_id", video_id).execute().data
        return {str(r["transcript_segment_id"]) for r in rows if r.get("transcript_segment_id")}

    def learner_library_item(learner_id: uuid.UUID, video_id: str) -> str | None:
        rows = (
            v3.table("learner_videos")
            .select("id")
            .eq("user_id", str(learner_id))
            .eq("video_id", video_id)
            .limit(1)
            .execute()
            .data
        )
        return str(rows[0]["id"]) if rows else None

    def learner_workspace(learner_id: uuid.UUID, library_item_id: str) -> dict | None:
        rows = (
            v3.table("learner_video_workspaces")
            .select("position_ms,region_transcript_id,region_start_segment_id,region_end_segment_id")
            .eq("library_item_id", library_item_id)
            .eq("user_id", str(learner_id))
            .limit(1)
            .execute()
            .data
        )
        return rows[0] if rows else None

    def import_video(learner_id: uuid.UUID, url: str) -> dict:
        response = get_learner_library_service().import_video(CurrentUser(id=learner_id), url)
        return {"library_item_id": str(response.item.library_item_id), "video_id": str(response.item.video_id)}

    def save_region(learner_id: uuid.UUID, library_item_id: str, start_id: str, end_id: str) -> None:
        get_video_workspace_service().save_region(
            CurrentUser(id=learner_id),
            uuid.UUID(library_item_id),
            StudyRegionRequest(start_segment_id=uuid.UUID(start_id), end_segment_id=uuid.UUID(end_id)),
        )

    def run_region_task(intent_id: str) -> dict:
        return tasks.prepare_video_region.run(intent_id)

    def region(region_id: str) -> dict:
        return v3.table("video_region_preparations").select("*").eq("id", region_id).limit(1).execute().data[0]

    def cost_call_charges(region_id: str) -> list[dict]:
        return (
            v3.table("ai_cost_call_charges")
            .select("*")
            .eq("kind", "region_preparation")
            .eq("work_key", region_id)
            .order("requested_at")
            .execute()
            .data
        )

    def cost_calls(region_id: str) -> list[dict]:
        return (
            v3.table("ai_cost_calls")
            .select("id,scope_id,kind,provider,model,price_version,state,closed_at,http_status,prompt_tokens,output_tokens,total_tokens,actual_usd,charged_usd,reserved_usd,bound_violation,settle_conflict,work_key")
            .eq("kind", "region_preparation")
            .eq("work_key", region_id)
            .order("requested_at")
            .execute()
            .data
        )

    def trial_state(learner_id: uuid.UUID, external_id: str, segment_id: str) -> dict:
        """Read-only state of everything one trial touches, keyed by id. Used for the before-state and for cleanup."""
        video = existing_video(external_id)
        if video is None:
            return {"video_id": None, "library_item_id": None, "regions": {}, "requests": {}, "intents": {}, "events": {}}
        video_id = str(video["id"])
        item_id = learner_library_item(learner_id, video_id)
        region_rows = (
            v3.table("video_region_preparations").select(
                "id,status,transcript_id,start_segment_id,end_segment_id,support_language_code,preparation_version"
            ).eq("video_id", video_id).execute().data or []
        )
        regions = {
            str(row["id"]): {
                "status": row["status"],
                "transcript_id": str(row["transcript_id"]),
                "start_segment_id": str(row["start_segment_id"]),
                "end_segment_id": str(row["end_segment_id"]),
                "support_language_code": row["support_language_code"],
                "preparation_version": row["preparation_version"],
            }
            for row in region_rows
        }
        requests: dict[str, str] = {}
        if regions:
            request_rows = (
                v3.table("learner_region_preparation_requests").select("region_preparation_id")
                .eq("user_id", str(learner_id)).in_("region_preparation_id", list(regions)).execute().data or []
            )
            requests = {str(row["region_preparation_id"]): str(row["region_preparation_id"]) for row in request_rows}
        intent_rows = (
            v3.table("video_work_intents").select("id,stage,state,region_preparation_id")
            .eq("video_id", video_id).execute().data or []
        )
        intents = {
            str(row["id"]): {
                "stage": row["stage"],
                "state": row["state"],
                "region_preparation_id": None if row.get("region_preparation_id") is None
                else str(row["region_preparation_id"]),
            }
            for row in intent_rows
        }
        events: dict[str, str] = {}
        if item_id:
            event_rows = (
                v3.table("learner_practice_events").select("id,segment_id").eq("user_id", str(learner_id))
                .eq("library_item_id", item_id).eq("kind", "region_opened").execute().data or []
            )
            events = {str(row["id"]): str(row["segment_id"]) for row in event_rows}
        return {
            "video_id": video_id,
            "library_item_id": item_id,
            "regions": regions,
            "requests": requests,
            "intents": intents,
            "events": events,
        }

    def cancel_intent(intent_id: str) -> int:
        """Cancel one open work intent to a permanent failure that satisfies video_work_failure_metadata_chk.

        Clears the claim and lease so a stale worker's fenced writes are refused. Returns the rows changed (0 or 1).
        """
        now_iso = datetime.now(UTC).isoformat()
        rows = (
            v3.table("video_work_intents")
            .update({
                "state": "failed",
                "claim_token": None,
                "lease_expires_at": None,
                "next_retry_at": None,
                "failure_class": "permanent",
                "failure_code": "configuration_error",
                "last_error_at": now_iso,
                "completed_at": now_iso,
                "updated_at": now_iso,
            })
            .eq("id", intent_id)
            .in_("state", list(OPEN_INTENT_STATES))
            .execute()
            .data
        )
        return len(rows or [])

    def fail_region(region_id: str) -> int:
        """Mark one open region terminal, as the worker's permanent failure does. Returns the rows changed (0 or 1)."""
        now_iso = datetime.now(UTC).isoformat()
        rows = (
            v3.table("video_region_preparations")
            .update({
                "status": "failed",
                "failure_code": "preparation_failed",
                "retryable": False,
                "completed_at": now_iso,
                "updated_at": now_iso,
            })
            .eq("id", region_id)
            .in_("status", list(OPEN_REGION_STATES))
            .execute()
            .data
        )
        return len(rows or [])

    return RecordTrialDeps(
        environment=settings.ENVIRONMENT,
        database_host=urlparse(settings.SUPABASE_URL).netloc,
        ledger_mode=settings.AI_COST_LEDGER_MODE,
        provider=settings.AI_PROVIDER,
        preparation_model=settings.AI_EXTRACTION_MODEL or settings.AI_MODEL_NAME,
        price_version=price_version,
        existing_video=existing_video,
        video_state=video_state,
        open_intents=open_intents,
        recent_intent_activity=recent_intent_activity,
        ledger_view_reachable=ledger_view_reachable,
        transcript=transcript,
        existing_regions=existing_regions,
        learning_object_segment_ids=learning_object_segment_ids,
        learner_library_item=learner_library_item,
        learner_workspace=learner_workspace,
        import_video=import_video,
        save_region=save_region,
        run_region_task=run_region_task,
        region=region,
        cost_call_charges=cost_call_charges,
        cost_calls=cost_calls,
        trial_state=trial_state,
        cancel_intent=cancel_intent,
        fail_region=fail_region,
        published=published,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M2.3b small record trial on dev via PostgREST and Gemini")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="prepare one 1-segment region with AI_COST_LEDGER_MODE=record and reconcile")
    run.add_argument("--video-url", default=DEFAULT_VIDEO_URL)
    run.add_argument("--learner-id", type=uuid.UUID, default=DEFAULT_LEARNER_ID)
    run.add_argument("--expected-database-host", default=DEFAULT_DEV_DB_HOST)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--cap-usd", type=float, default=DEFAULT_CAP_USD)
    run.add_argument("--max-ai-requests", type=int, default=DEFAULT_MAX_AI_REQUESTS)
    run.add_argument("--preparation-model", default=DEFAULT_PREPARATION_MODEL)
    run.add_argument("--price-version", default=DEFAULT_PRICE_VERSION)
    run.add_argument("--preparation-input-usd-per-million", type=float, default=DEFAULT_INPUT_USD_PER_MILLION)
    run.add_argument("--preparation-output-usd-per-million", type=float, default=DEFAULT_OUTPUT_USD_PER_MILLION)
    run.add_argument("--preparation-max-input-tokens", type=int, default=DEFAULT_MAX_INPUT_TOKENS)
    run.add_argument("--preparation-max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS)
    run.add_argument(
        "--confirm-isolated",
        action="store_true",
        help="the operator states that no Celery worker or Beat is connected to this database",
    )
    run.add_argument("--execute", action="store_true", help="write the development database and call Gemini")

    clean = sub.add_parser("cleanup", help="remove test learner rows and trial ai_cost_calls rows from manifest.json")
    clean.add_argument("--out", type=Path, required=True)
    clean.add_argument("--learner-id", type=uuid.UUID, default=DEFAULT_LEARNER_ID)

    args = parser.parse_args(argv)

    if args.command == "cleanup":  # pragma: no cover - requires live database
        from urllib.parse import urlparse

        from app.platform.config import settings
        from app.platform.supabase import supabase_service

        v3 = supabase_service.schema("v3")

        def delete(table: str, match: dict) -> int:
            query = v3.table(table).delete()
            for col, val in match.items():
                query = query.eq(col, val)
            return len(query.execute().data or [])

        def restore_workspace(library_item_id: str, previous: dict | None) -> None:
            if previous is None:
                v3.table("learner_video_workspaces").delete().eq("library_item_id", library_item_id).eq(
                    "user_id", str(args.learner_id)
                ).execute()
            else:
                v3.table("learner_video_workspaces").update(previous).eq("library_item_id", library_item_id).eq(
                    "user_id", str(args.learner_id)
                ).execute()

        manifest = json.loads((args.out / "manifest.json").read_text(encoding="utf-8"))
        deps = _production_deps([], price_version=DEFAULT_PRICE_VERSION)
        removed = cleanup_record_trial(
            manifest,
            database_host=urlparse(settings.SUPABASE_URL).netloc,
            learner_id=args.learner_id,
            delete=delete,
            trial_state=deps.trial_state,
            restore_workspace=restore_workspace,
            cost_calls=deps.cost_calls,
            cancel_intent=deps.cancel_intent,
            fail_region=deps.fail_region,
            persist_manifest=lambda saved: _write_json(args.out / "manifest.json", saved),
        )
        print(json.dumps(removed, indent=2))
        return 0

    if Path(args.out).resolve().is_relative_to(BACKEND.parent):
        parser.error("--out must be outside the repository")
    match = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", args.video_url)
    if not match:
        parser.error("--video-url must be a YouTube watch URL")
    if args.max_ai_requests < 1 or args.max_ai_requests > 10:
        parser.error("--max-ai-requests must be between 1 and 10")

    pricing = {
        args.preparation_model: Pricing(
            args.preparation_input_usd_per_million,
            args.preparation_output_usd_per_million,
            args.preparation_max_input_tokens,
            args.preparation_max_output_tokens,
        )
    }
    prices_json = build_price_table_json(
        model=args.preparation_model,
        price_version=args.price_version,
        input_usd_per_million=args.preparation_input_usd_per_million,
        output_usd_per_million=args.preparation_output_usd_per_million,
        max_input_tokens=args.preparation_max_input_tokens,
        max_output_tokens=args.preparation_max_output_tokens,
    )
    model_price = pricing[args.preparation_model]
    print(
        f"{args.preparation_model} ({args.price_version}): "
        f"local gate worst-case reservation {model_price.worst_case_usd:.5f} USD/request; "
        f"PostgREST reservation 0.01360-0.01460 USD/request (max_tokens=1600..2000)"
    )
    print(
        f"cap {args.cap_usd:.2f} USD; max_ai_requests {args.max_ai_requests}; "
        f"1-segment region trial on {match.group(1)}; database {args.expected_database_host}"
    )
    if not args.execute:
        print("dry run: nothing written, no request sent")
        return 0

    _apply_record_trial_environment(prices_json=prices_json, preparation_model=args.preparation_model)  # pragma: no cover
    log_path = args.out / "backend.log"  # pragma: no cover
    log_to_file(log_path)  # pragma: no cover
    published: list = []  # pragma: no cover
    failures: list = []  # pragma: no cover
    deps = _production_deps(published, failures, price_version=args.price_version)  # pragma: no cover
    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)  # pragma: no cover
    gate = BoundedEgressGate(ledger, pricing, deps.database_host, max_ai_requests=args.max_ai_requests)  # pragma: no cover
    undo = gate.install()  # pragma: no cover
    try:  # pragma: no cover
        result = run_record_trial(
            deps=deps,
            ledger=ledger,
            gate=gate,
            learner_id=args.learner_id,
            video_url=args.video_url,
            external_id=match.group(1),
            expected_database_host=args.expected_database_host,
            out=args.out,
            log_path=log_path,
            confirmed_isolated=args.confirm_isolated,
        )
    finally:  # pragma: no cover
        undo()
        saved = (
            json.loads((args.out / "result.json").read_text(encoding="utf-8"))
            if (args.out / "result.json").exists()
            else {}
        )
        saved.update(classified_failures=failures, egress_refused=gate.refused)
        _write_json(args.out / "result.json", saved)
        result = saved
    print(json.dumps({k: v for k, v in result.items() if k != "stages"}, indent=2))  # pragma: no cover
    return 0 if result.get("passed") else 1  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())

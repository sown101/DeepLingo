"""Offline verification for `scripts/platform/smoke_ai_cost_record_dev.py` (no live DB, no Gemini calls)."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import uuid

import httpx
import pytest
from pydantic import BaseModel

from app.modules.content.domain.work_intents import VideoWorkIntent
from app.platform.llm.cost_context import ledger_scope
from app.platform.llm.cost_ledger import SupabaseAICostLedger
from app.platform.llm.cost_recording import build_recording_client
from app.platform.llm.usage import usage_scope
import scripts.platform.smoke_ai_cost_record_dev as trial

SCRIPT_PATH = Path(trial.__file__).resolve()
DB_HOST = trial.DEFAULT_DEV_DB_HOST
MODEL = trial.DEFAULT_PREPARATION_MODEL
PRICE_VERSION = trial.DEFAULT_PRICE_VERSION
PRICES_JSON = trial.build_price_table_json()
PRICING = {
    MODEL: trial.Pricing(
        trial.DEFAULT_INPUT_USD_PER_MILLION,
        trial.DEFAULT_OUTPUT_USD_PER_MILLION,
        trial.DEFAULT_MAX_INPUT_TOKENS,
        trial.DEFAULT_MAX_OUTPUT_TOKENS,
    )
}

# Exact column projections from migrations 20261021130000 and 20261021140000
VIEW_COLUMNS = frozenset({
    "id", "kind", "work_key", "scope_id", "provider", "model", "price_version",
    "requested_at", "expires_at", "charge_basis", "reserved_usd", "actual_usd",
    "late_actual_usd", "bound_violation", "charged_usd",
})
TABLE_COLUMNS = frozenset({
    "id", "scope_id", "kind", "provider", "model", "price_version",
    "requested_at", "reserved_usd", "expires_at", "state", "closed_at",
    "http_status", "prompt_tokens", "output_tokens", "total_tokens",
    "actual_usd", "charged_usd", "late_actual_usd", "bound_violation",
    "settle_conflict", "work_key",
})


class _DummyResponse(BaseModel):
    answer: str


class StrictFakePostgrestLedgerDB:
    """Strict in-memory PostgREST simulator ensuring table vs view column projection separation."""

    def __init__(self):
        self.calls: dict[str, dict] = {}
        self.rpc_invocations: list[tuple[str, dict]] = []

    def schema(self, name: str):
        assert name == "v3"
        return self

    def rpc(self, name: str, params: dict):
        self.rpc_invocations.append((name, dict(params)))
        if name == "reserve_ai_budget":
            call_id = params["p_id"]
            row = {
                "id": call_id,
                "scope_id": params.get("p_scope_id"),
                "kind": params["p_kind"],
                "work_key": params.get("p_work_key"),
                "provider": params["p_provider"],
                "model": params["p_model"],
                "price_version": params["p_price_version"],
                "state": "reserved",
                "requested_at": "2026-10-22T04:00:00Z",
                "expires_at": "2026-10-22T04:05:00Z",
                "reserved_usd": float(params["p_amount_usd"]),
                "actual_usd": None,
                "late_actual_usd": None,
                "charged_usd": 0.0,
                "bound_violation": False,
                "settle_conflict": False,
                "closed_at": None,
                "http_status": None,
                "prompt_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
            }
            self.calls[call_id] = row
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=dict(row)))
        if name == "settle_ai_budget":
            call_id = params["p_id"]
            row = self.calls[call_id]
            actual = params.get("p_actual_usd")
            reserved = row["reserved_usd"]
            charged = float(actual) if actual is not None else reserved
            row.update({
                "state": "settled",
                "actual_usd": float(actual) if actual is not None else None,
                "charged_usd": charged,
                "bound_violation": bool(actual is not None and float(actual) > reserved),
                "closed_at": "2026-10-22T04:00:02Z",
                "http_status": params.get("p_http_status"),
                "prompt_tokens": params.get("p_prompt_tokens"),
                "output_tokens": params.get("p_output_tokens"),
                "total_tokens": params.get("p_total_tokens"),
            })
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=dict(row)))
        raise AssertionError(f"unexpected RPC {name}")

    def charges_for_region(self, region_id: str, *, order_by: str = "requested_at") -> list[dict]:
        """Simulates `v3.ai_cost_call_charges` view. Raises error if ordering by non-existent created_at."""
        if order_by != "requested_at":
            raise ValueError(f"column {order_by!r} does not exist on view v3.ai_cost_call_charges")
        out = []
        for row in self.calls.values():
            if row["kind"] == "region_preparation" and str(row["work_key"]) == str(region_id):
                charge_basis = "settled" if row["state"] == "settled" else "open"
                view_row = {
                    "id": row["id"],
                    "kind": row["kind"],
                    "work_key": row["work_key"],
                    "scope_id": row["scope_id"],
                    "provider": row["provider"],
                    "model": row["model"],
                    "price_version": row["price_version"],
                    "requested_at": row["requested_at"],
                    "expires_at": row["expires_at"],
                    "charge_basis": charge_basis,
                    "reserved_usd": row["reserved_usd"],
                    "actual_usd": row["actual_usd"],
                    "late_actual_usd": row["late_actual_usd"],
                    "bound_violation": row["bound_violation"],
                    "charged_usd": row["charged_usd"],
                }
                assert set(view_row.keys()) == VIEW_COLUMNS
                out.append(view_row)
        return out

    def calls_for_region(self, region_id: str, *, order_by: str = "requested_at") -> list[dict]:
        """Simulates `v3.ai_cost_calls` table."""
        if order_by != "requested_at":
            raise ValueError(f"column {order_by!r} does not exist on table v3.ai_cost_calls")
        out = []
        for row in self.calls.values():
            if row["kind"] == "region_preparation" and str(row["work_key"]) == str(region_id):
                table_row = {k: v for k, v in row.items() if k in TABLE_COLUMNS}
                assert set(table_row.keys()) == TABLE_COLUMNS
                out.append(table_row)
        return out


def test_isolated_subprocess_dry_run_makes_no_network_or_db_calls(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT_PATH),
            "run",
            "--out",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "dry run: nothing written, no request sent" in proc.stdout
    assert "gemini-3.5-flash-lite (gemini-2026-10-20)" in proc.stdout
    assert not (tmp_path / "out").exists()


def test_bounded_egress_gate_enforces_hard_ai_request_limit_and_passes_db_host(tmp_path):
    ledger = trial.BudgetLedger(tmp_path / "ledger.json", cap_usd=5.0)
    gate = trial.BoundedEgressGate(ledger, PRICING, DB_HOST, max_ai_requests=2)
    sent: list[str] = []

    def fake_send(req: httpx.Request) -> httpx.Response:
        sent.append(str(req.url))
        if req.url.host == DB_HOST:
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(
            200,
            json={"usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}},
        )

    for _ in range(5):
        gate.handle(fake_send, httpx.Request("POST", f"https://{DB_HOST}/rest/v1/rpc/reserve_ai_budget"))
    assert gate.ai_requests == 0

    ai_req = httpx.Request(
        "POST",
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        json={"model": MODEL, "messages": []},
    )
    gate.handle(fake_send, ai_req)
    gate.handle(fake_send, ai_req)
    assert gate.ai_requests == 2

    with pytest.raises(trial.BudgetExhausted, match="hard AI call limit \\(2\\) reached"):
        gate.handle(fake_send, ai_req)
    assert gate.ai_requests == 2
    assert len(sent) == 7


def test_choose_single_uncovered_segment_skips_covered_and_existing_objects():
    segs = [
        {"id": "s1", "sequence_number": 1, "start_ms": 0, "end_ms": 3000, "text": "First covered segment text."},
        {"id": "s2", "sequence_number": 2, "start_ms": 3000, "end_ms": 6000, "text": "Second has learning object."},
        {"id": "s3", "sequence_number": 3, "start_ms": 6000, "end_ms": 9000, "text": "Short."},
        {"id": "s4", "sequence_number": 4, "start_ms": 9000, "end_ms": 12000, "text": "Fourth uncovered segment with enough text."},
    ]
    chosen = trial.choose_single_uncovered_segment(
        segs,
        existing_regions=[
            {"start_segment_id": "s1", "end_segment_id": "s1", "start_sequence": 1, "end_sequence": 1, "status": "ready", "failure_code": None}
        ],
        learning_object_segment_ids={"s2"},
    )
    assert chosen["id"] == "s4"


def test_view_schema_enforces_requested_at_and_rejects_created_at():
    fake_db = StrictFakePostgrestLedgerDB()
    with pytest.raises(ValueError, match="column 'created_at' does not exist on view v3.ai_cost_call_charges"):
        fake_db.charges_for_region("any-id", order_by="created_at")
    # requested_at succeeds
    assert fake_db.charges_for_region("any-id", order_by="requested_at") == []


@pytest.mark.parametrize("mode", ["linked", "stray", "unlinked"])
def test_full_in_process_record_trial_reconciles_strict_schema_and_logs(tmp_path, mode):
    out_dir = tmp_path / "trial_out"
    log_path = out_dir / "backend.log"
    trial.log_to_file(log_path)
    root_logger = logging.getLogger()

    fake_db = StrictFakePostgrestLedgerDB()
    postgrest_ledger = SupabaseAICostLedger(fake_db)
    local_ledger = trial.BudgetLedger(out_dir / "ledger.json", cap_usd=trial.DEFAULT_CAP_USD)
    gate = trial.BoundedEgressGate(local_ledger, PRICING, DB_HOST, max_ai_requests=5)

    video_id = str(uuid.uuid4())
    transcript_id = str(uuid.uuid4())
    segment_id = str(uuid.uuid4())
    region_id = uuid.uuid4()
    intent_id = uuid.uuid4()
    learner_id = trial.DEFAULT_LEARNER_ID
    published: list = []
    links = {} if mode == "unlinked" else {str(intent_id): str(region_id)}  # the database link intent -> region

    ai_usages = [
        {"prompt_tokens": 420, "completion_tokens": 110, "reasoning_tokens": 30, "max_tokens": 2000},
        {"prompt_tokens": 380, "completion_tokens": 80, "reasoning_tokens": 20, "max_tokens": 1600},
        {"prompt_tokens": 510, "completion_tokens": 140, "reasoning_tokens": 0, "max_tokens": 1600},
    ]
    call_index = [0]

    def fake_inner_send(request: httpx.Request) -> httpx.Response:
        u = ai_usages[call_index[0]]
        call_index[0] += 1
        total_tok = u["prompt_tokens"] + u["completion_tokens"] + u["reasoning_tokens"]
        payload = {
            "id": f"chatcmpl-{call_index[0]}",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": '{"answer":"ok"}'}}],
            "usage": {
                "prompt_tokens": u["prompt_tokens"],
                "completion_tokens": u["completion_tokens"],
                "total_tokens": total_tok,
                "completion_tokens_details": {"reasoning_tokens": u["reasoning_tokens"]},
            },
        }
        return httpx.Response(200, json=payload, request=request)

    rec_client = build_recording_client(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        mode="record",
        prices_raw=PRICES_JSON,
        provider=trial.DEFAULT_PROVIDER,
        ledger=lambda: postgrest_ledger,
        timeout_seconds=30.0,
    )
    assert rec_client is not None

    def run_region_task(i_id: str) -> dict:
        with usage_scope("region_preparation", region_id), ledger_scope("region_preparation", region_id):
            for u in ai_usages:
                req = httpx.Request(
                    "POST",
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    json={"model": MODEL, "max_tokens": u["max_tokens"], "messages": [{"role": "user", "content": "hi"}]},
                )
                budgeted = rec_client._transport_for_url(req.url)
                budgeted.inner = SimpleNamespace(
                    handle_request=lambda r: gate.handle(fake_inner_send, r),
                    close=lambda: None,
                )
                budgeted.handle_request(req)
                logging.getLogger("app.platform.llm.openai_compatible").info(
                    "llm_usage provider=openai_compatible model=%s response_model=%s "
                    "prompt_tokens=%s completion_tokens=%s reasoning_tokens=%s scope=%s at=2026-10-22T04:00:00Z",
                    MODEL,
                    _DummyResponse.__name__,
                    u["prompt_tokens"],
                    u["completion_tokens"],
                    u["reasoning_tokens"],
                    f"region_preparation:{region_id}",
                )
        return {
            "status": "ready",
            "video_id": video_id,
            "region_preparation_id": str(region_id),
            "work_intent_id": i_id,
            "usable_count": 1,
        }

    practice_events = []

    deps = trial.RecordTrialDeps(
        environment="development",
        database_host=DB_HOST,
        ledger_mode="record",
        provider=trial.DEFAULT_PROVIDER,
        preparation_model=MODEL,
        price_version=PRICE_VERSION,
        existing_video=lambda ext: {"id": video_id, "duration_ms": 120_000},
        video_state=lambda vid: {"processing_status": "transcript_ready", "learning_status": "ready", "learning_retryable": False},
        open_intents=lambda vid: [],
        recent_intent_activity=lambda mins: 0,
        ledger_view_reachable=lambda: True,
        transcript=lambda vid: {
            "transcript_id": transcript_id,
            "source": "ai",
            "duration_ms": 120_000,
            "segments": [
                {"id": segment_id, "sequence_number": 30, "start_ms": 60_000, "end_ms": 64_000, "text": "An uncovered sentence for testing."}
            ],
        },
        existing_regions=lambda tid: [],
        learning_object_segment_ids=lambda vid: set(),
        learner_library_item=lambda lid, vid: "lib-item-1",
        learner_workspace=lambda lid, item_id: {"position_ms": 12000, "region_transcript_id": None, "region_start_segment_id": None, "region_end_segment_id": None},
        import_video=lambda lid, url: pytest.fail("should reuse existing library item"),
        save_region=lambda lid, item_id, s_id, e_id: (
            published.append(VideoWorkIntent(id=intent_id, video_id=uuid.UUID(video_id), stage="region_preparation",
                                             generation=1, state="pending")),
            practice_events.append("event-1"),
        ),
        run_region_task=run_region_task,
        region=lambda rid: {
            "id": str(region_id),
            "status": "ready",
            "usable_count": 1,
            "questions_status": "ready",
            "transcript_id": str(transcript_id),
            "start_segment_id": segment_id,
            "end_segment_id": segment_id,
            "support_language_code": "vi",
            "preparation_version": "v1",
        },
        cost_call_charges=fake_db.charges_for_region,
        cost_calls=fake_db.calls_for_region,
        trial_state=trial_state_from(published, segment_id=segment_id, links=links, events=practice_events,
                                     transcript_id=str(transcript_id)),
        published=published,
    )
    if mode == "stray":  # a second new region appears after the run: the trial's identity cannot be proven
        base_state = deps.trial_state

        def with_stray(lid, ext, seg):
            state = base_state(lid, ext, seg)
            if published:
                state["regions"]["stray-region"] = {
                    "status": "ready", "transcript_id": str(transcript_id), "start_segment_id": segment_id,
                    "end_segment_id": segment_id, "support_language_code": "vi", "preparation_version": "v1"}
            return state

        deps.trial_state = with_stray

    try:
        result = trial.run_record_trial(
            deps=deps,
            ledger=local_ledger,
            gate=gate,
            learner_id=learner_id,
            video_url=trial.DEFAULT_VIDEO_URL,
            external_id="B-yFC4n6nfA",
            expected_database_host=DB_HOST,
            out=out_dir,
            log_path=log_path,
            confirmed_isolated=True,
        )
    finally:
        for h in root_logger.handlers[:]:
            if isinstance(h, logging.FileHandler):
                root_logger.removeHandler(h)
                h.close()

    if mode == "unlinked":
        # The admitted intent has no region in the database: the error is recorded outside the stages and fails the run.
        assert result["passed"] is False
        assert "has no linked region in the database" in result["error_outside_stage"]["message"]
        assert result["reconciliation_required"] and "is not this trial's region work" in result["reconciliation_required"]
        assert result["ai_requests_sent"] == 0
        written = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert written["passed"] is False and "has no linked region" in written["error_outside_stage"]["message"]
        return
    if mode == "stray":
        assert result["passed"] is False
        assert "unexpected new region stray-region" in result["reconciliation_required"]
        written = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert written["passed"] is False and "stray-region" in written["reconciliation_required"]
        assert json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["reconciliation_required"]
        return
    assert result["reconciliation_required"] is None and result["passed"] is True
    assert result["cost_cap_holds"] is True
    assert result["ai_requests_sent"] == 3
    rec = result["stages"]["ledger_reconciliation"]["value"]["reconciliation"]
    assert rec["call_count"] == 3
    assert rec["prompt_tokens_total"] == 420 + 380 + 510
    assert rec["output_tokens_total"] == (110 + 30) + (80 + 20) + 140
    assert rec["reserved_usd_total"] == pytest.approx(0.0146 + 0.0136 + 0.0136)
    expected_actual = ((420 + 380 + 510) * 0.30 + (140 + 100 + 140) * 2.50) / 1_000_000
    assert rec["actual_usd_total"] == pytest.approx(expected_actual, abs=1e-6)
    assert result["charged_usd_total"] == pytest.approx(expected_actual, abs=1e-6)


def test_reconcile_ledger_strictly_checks_separated_view_and_table_metadata():
    region_id = str(uuid.uuid4())
    call_id = str(uuid.uuid4())
    good_log = (
        f"INFO ai_cost_recorded call={call_id} kind=region_preparation work_key={region_id} "
        f"model={MODEL} outcome=200 reserve=reserved settle=settled actual_usd=0.00112 charged_usd=0.00112 "
        f"bound_violation=False attempts=1/1\n"
        f"INFO llm_usage provider=openai_compatible model={MODEL} response_model=LLMCandidateResponse "
        f"prompt_tokens=400 completion_tokens=300 reasoning_tokens=100 scope=region_preparation:{region_id} "
        f"at=2026-10-22T04:00:00Z\n"
    )
    # View row (ONLY the 15 columns of v3.ai_cost_call_charges)
    good_charge_row = {
        "id": call_id,
        "kind": "region_preparation",
        "work_key": region_id,
        "scope_id": None,
        "provider": trial.DEFAULT_PROVIDER,
        "model": MODEL,
        "price_version": PRICE_VERSION,
        "requested_at": "2026-10-22T04:00:00Z",
        "expires_at": "2026-10-22T04:05:00Z",
        "charge_basis": "settled",
        "reserved_usd": 0.0146,
        "actual_usd": 0.00112,
        "late_actual_usd": None,
        "bound_violation": False,
        "charged_usd": 0.00112,
    }
    # Table row (metadata from v3.ai_cost_calls)
    good_call_row = {
        "id": call_id,
        "state": "settled",
        "closed_at": "2026-10-22T04:00:02Z",
        "http_status": 200,
        "prompt_tokens": 400,
        "output_tokens": 400,
        "total_tokens": 800,
        "settle_conflict": False,
    }
    summary = trial.reconcile_ledger(
        region_preparation_id=region_id,
        log_text=good_log,
        charge_rows=[good_charge_row],
        call_rows=[good_call_row],
        local_charged_usd=0.00112,
        gate_ai_requests=1,
        max_ai_requests=5,
        expected_provider=trial.DEFAULT_PROVIDER,
        expected_model=MODEL,
        expected_price_version=PRICE_VERSION,
    )
    assert summary["call_count"] == 1

    # 1. Warning line present
    with pytest.raises(trial.StageRejected, match="warnings logged"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log + "WARNING ai_cost_unrecorded reason=unpriced_model\n",
            charge_rows=[good_charge_row],
            call_rows=[good_call_row],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )

    # 2. Non-null scope_id in record mode (checked on view)
    with pytest.raises(trial.StageRejected, match="non-null scope_id"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log,
            charge_rows=[{**good_charge_row, "scope_id": str(uuid.uuid4())}],
            call_rows=[good_call_row],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )

    # 3. State mismatch on table row
    with pytest.raises(trial.StageRejected, match="table row .* state='reserved'"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log,
            charge_rows=[good_charge_row],
            call_rows=[{**good_call_row, "state": "reserved"}],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )

    # 4. Token mismatch between llm_usage and table row
    with pytest.raises(trial.StageRejected, match="token mismatch"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log,
            charge_rows=[good_charge_row],
            call_rows=[{**good_call_row, "output_tokens": 300, "total_tokens": 700}],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )


EMPTY_STATE = {"video_id": "v1", "library_item_id": None, "regions": {}, "requests": {}, "intents": {}, "events": {}}


def trial_state_empty(lid, ext, seg):
    return {**EMPTY_STATE, "regions": {}, "intents": {}, "events": {}, "requests": {}}


class TrialDb:
    """In-memory stand-in for the rows the record trial touches. Mirrors the production statements' guards."""

    def __init__(self):
        self.regions: dict[str, dict] = {}
        self.intents: dict[str, dict] = {}
        self.events: dict[str, dict] = {}
        self.requests: dict[str, str] = {}
        self.calls: dict[str, dict] = {}
        self.deleted: list[tuple[str, dict]] = []

    def add_region(self, rid, start, end, status="ready", transcript="tr", language="vi", version="v1"):
        self.regions[rid] = {"status": status, "transcript_id": transcript, "start_segment_id": start,
                             "end_segment_id": end, "support_language_code": language, "preparation_version": version}

    def add_intent(self, iid, region, state, stage="region_preparation", failure_class=None):
        self.intents[iid] = {"stage": stage, "state": state, "region_preparation_id": region,
                             "claim_token": "tok" if state == "running" else None,
                             "lease_expires_at": "later" if state == "running" else None,
                             "failure_class": failure_class, "last_error_at": None, "next_retry_at": None}

    def add_event(self, eid, segment):
        self.events[eid] = {"segment_id": segment}

    def add_call(self, cid, region):
        self.calls[cid] = {"work_key": region}

    def trial_state(self, lid, ext, seg):
        return {
            "video_id": "v1", "library_item_id": "lib-1",
            "regions": {k: dict(v) for k, v in self.regions.items()},
            "requests": dict(self.requests),
            "intents": {k: {"stage": v["stage"], "state": v["state"], "region_preparation_id": v["region_preparation_id"]}
                        for k, v in self.intents.items()},
            "events": {k: v["segment_id"] for k, v in self.events.items()},
        }

    def delete(self, table, match):
        self.deleted.append((table, dict(match)))
        if table == "learner_practice_events" and match["id"] in self.events:
            del self.events[match["id"]]
            return 1
        if table == "learner_region_preparation_requests" and match["region_preparation_id"] in self.requests:
            del self.requests[match["region_preparation_id"]]
            return 1
        if table == "ai_cost_calls":
            gone = [c for c, v in self.calls.items() if v["work_key"] == match["work_key"]]
            for c in gone:
                del self.calls[c]
            return len(gone)
        return 0

    def cancel_intent(self, iid):
        row = self.intents.get(iid)
        if row is None or row["state"] not in trial.OPEN_INTENT_STATES:
            return 0
        row.update(state="failed", claim_token=None, lease_expires_at=None, next_retry_at=None,
                   failure_class="permanent", failure_code="configuration_error", last_error_at="now")
        return 1

    def fail_region(self, rid):
        row = self.regions.get(rid)
        if row is None or row["status"] not in trial.OPEN_REGION_STATES:
            return 0
        row["status"] = "failed"
        return 1

    def cost_calls(self, rid):
        return [{"id": c} for c, v in self.calls.items() if v["work_key"] == rid]


def trial_state_from(published, *, segment_id, links, events=(), transcript_id="tr"):
    """The run's before/after state: nothing before the admission; the admitted region, intent and events after it.

    `published` holds real VideoWorkIntent values, which carry no region. `links` maps each intent id to its region id,
    as the database row does; an unlinked intent reads back with no region.
    """
    def state(lid, ext, seg):
        if not published:
            return {**EMPTY_STATE, "regions": {}, "intents": {}, "events": {}, "requests": {}}
        linked_regions = {str(i.id): links.get(str(i.id)) for i in published}
        regions = {region: {"status": "ready", "transcript_id": transcript_id,
                            "start_segment_id": segment_id, "end_segment_id": segment_id,
                            "support_language_code": "vi", "preparation_version": "v1"}
                   for region in linked_regions.values() if region}
        intents = {str(i.id): {"stage": i.stage, "state": "completed", "region_preparation_id": linked_regions[str(i.id)]}
                   for i in published}
        return {"video_id": "v1", "library_item_id": "lib-item-1", "regions": regions, "intents": intents,
                "requests": {}, "events": {e: segment_id for e in events}}
    return state


def manifest_for(snapshot, *, segment="segB", **extra):
    base = {
        "database_host": DB_HOST, "learner_id": str(trial.DEFAULT_LEARNER_ID), "external_id": "B-yFC4n6nfA",
        "library_item_id": "lib-1", "created_library_item": False, "previous_workspace": None,
        "segment_id": segment, "snapshot": snapshot, "expected_bounds": BOUNDS,
    }
    base.update(extra)
    return base


def snapshot_of(db):
    return db.trial_state(None, None, None)


def cleanup(db, manifest, **overrides):
    kwargs = dict(delete=db.delete, trial_state=db.trial_state, restore_workspace=lambda *a: None,
                  cost_calls=db.cost_calls, cancel_intent=db.cancel_intent, fail_region=db.fail_region,
                  persist_manifest=lambda saved: None)
    kwargs.update(overrides)
    return trial.cleanup_record_trial(manifest, database_host=DB_HOST, learner_id=trial.DEFAULT_LEARNER_ID, **kwargs)


def seeded_with_old_rows():
    """Rows from before the run: an older region on segment A with a running intent, a request, and an event on
    segment B (the same segment as the trial) that must survive the cleanup."""
    db = TrialDb()
    db.add_region("R-old", "segA", "segA", status="ready")
    db.add_intent("I-old", "R-old", "running")
    db.requests["R-old"] = "R-old"
    db.add_event("E-old", "segB")
    return db


def add_trial_rows(db, *, state="pending", intent="I-new", region="R-new", event="E-new"):
    db.add_region(region, "segB", "segB", status="processing")
    db.add_intent(intent, region, state)
    db.requests[region] = region
    db.add_event(event, "segB")
    db.add_call("C-new", region)
    return region, intent, event


# --- the identity rule (pure) --------------------------------------------------------------------------------------

EXPECTED = {"region_id": "R-trial", "transcript_id": "tr", "start_segment_id": "segB", "end_segment_id": "segB",
            "support_language_code": "vi", "preparation_version": "v1"}
EXPECTED_NEW = dict(EXPECTED, region_id="R-new")  # the seeded-DB trial region (add_trial_rows)
EMPTY_SNAPSHOT = {"regions": {}, "intents": {}, "requests": {}, "events": {}}
BOUNDS = {"transcript_id": "tr", "start_segment_id": "segB", "end_segment_id": "segB"}


def _admitted_state(extra_regions=None, extra_intents=None, extra_requests=None):
    regions = {"R-trial": {"status": "processing", "transcript_id": "tr", "start_segment_id": "segB",
                           "end_segment_id": "segB", "support_language_code": "vi", "preparation_version": "v1"}}
    regions.update(extra_regions or {})
    intents = {"I-trial": {"stage": "region_preparation", "state": "pending", "region_preparation_id": "R-trial"}}
    intents.update(extra_intents or {})
    requests = {"R-trial": "R-trial"}
    requests.update(extra_requests or {})
    return {"regions": regions, "intents": intents, "requests": requests, "events": {"E-trial": "segB"}}


def _other_region(region_id="R-2", language="en", version="v9", intent=True):
    regions = {region_id: {"status": "pending", "transcript_id": "tr", "start_segment_id": "segB",
                           "end_segment_id": "segB", "support_language_code": language, "preparation_version": version}}
    intents = {f"I-{region_id}": {"stage": "region_preparation", "state": "pending", "region_preparation_id": region_id}} \
        if intent else {}
    return regions, intents


def test_the_admitted_region_alone_is_identified_with_its_exact_identity():
    got = trial.identify_trial_items(EMPTY_SNAPSHOT, _admitted_state(), segment_id="segB", expected_region=EXPECTED)
    assert got == {"regions": ["R-trial"], "intents": ["I-trial"], "requests": ["R-trial"], "events": ["E-trial"]}


def test_a_second_region_on_the_same_segment_with_its_own_intent_is_refused_not_cancelled():
    """The reproduction: same segment, its own intent, no request of the trial learner."""
    regions, intents = _other_region()
    with pytest.raises(trial.ReconciliationRequired, match="unexpected new region R-2"):
        trial.identify_trial_items(EMPTY_SNAPSHOT, _admitted_state(regions, intents), segment_id="segB",
                                   expected_region=EXPECTED)


@pytest.mark.parametrize("field,value", [("preparation_version", "v2"), ("support_language_code", "en"),
                                         ("transcript_id", "other")])
def test_an_admitted_region_whose_identity_differs_is_refused(field, value):
    state = _admitted_state()
    state["regions"]["R-trial"][field] = value
    with pytest.raises(trial.ReconciliationRequired, match=f"{field} does not match the admitted identity"):
        trial.identify_trial_items(EMPTY_SNAPSHOT, state, segment_id="segB", expected_region=EXPECTED)


def test_an_admitted_region_that_was_already_there_is_refused():
    snapshot = {**EMPTY_SNAPSHOT, "regions": {"R-trial": {}}}
    with pytest.raises(trial.ReconciliationRequired, match="is not a new row"):
        trial.identify_trial_items(snapshot, _admitted_state(), segment_id="segB", expected_region=EXPECTED)


def test_without_the_admitted_identity_a_region_is_proven_only_by_bounds_and_the_learners_request():
    got = trial.identify_trial_items(EMPTY_SNAPSHOT, _admitted_state(), segment_id="segB", expected_bounds=BOUNDS)
    assert got["regions"] == ["R-trial"]


def test_one_new_region_on_the_same_segment_without_a_learner_request_is_never_claimed():
    """Codex: no admitted identity and no request of the trial learner. Nothing is inferred from 'one new region'."""
    state = _admitted_state()
    state["requests"] = {}
    with pytest.raises(trial.ReconciliationRequired, match="not proven to be the trial's"):
        trial.identify_trial_items(EMPTY_SNAPSHOT, state, segment_id="segB", expected_bounds=BOUNDS)


def test_two_regions_that_both_prove_themselves_are_refused():
    state = _admitted_state({"R-2": {"status": "ready", "transcript_id": "tr", "start_segment_id": "segB",
                                    "end_segment_id": "segB", "support_language_code": "vi",
                                    "preparation_version": "v1"}}, extra_requests={"R-2": "R-2"})
    with pytest.raises(trial.ReconciliationRequired, match="2 regions prove themselves"):
        trial.identify_trial_items(EMPTY_SNAPSHOT, state, segment_id="segB", expected_bounds=BOUNDS)


def test_without_any_recorded_bounds_nothing_new_is_claimed():
    with pytest.raises(trial.ReconciliationRequired, match="not proven to be the trial's"):
        trial.identify_trial_items(EMPTY_SNAPSHOT, _admitted_state(), segment_id="segB")


def test_the_rule_identifies_exactly_the_new_rows_of_the_trials_own_region():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    got = trial.identify_trial_items(snap, db.trial_state(None, None, None), segment_id="segB",
                                     expected_region=EXPECTED_NEW)
    assert got == {"regions": ["R-new"], "intents": ["I-new"], "requests": ["R-new"], "events": ["E-new"]}


def test_an_unrelated_new_event_on_the_same_segment_count_refuses_everything():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    db.add_event("E-stranger", "segB")  # two new events for one admission: not provable
    with pytest.raises(trial.ReconciliationRequired, match="practice events for one admission"):
        trial.identify_trial_items(snap, db.trial_state(None, None, None), segment_id="segB",
                                   expected_region=EXPECTED_NEW)


def test_a_new_event_on_another_segment_refuses_everything():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    db.add_event("E-other", "segZ")
    with pytest.raises(trial.ReconciliationRequired, match="is not this trial's"):
        trial.identify_trial_items(snap, db.trial_state(None, None, None), segment_id="segB",
                                   expected_region=EXPECTED_NEW)


def test_a_second_region_with_its_own_intent_on_another_segment_refuses_everything():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    db.add_region("R-other", "segZ", "segZ")
    with pytest.raises(trial.ReconciliationRequired, match="unexpected new region R-other"):
        trial.identify_trial_items(snap, db.trial_state(None, None, None), segment_id="segB",
                                   expected_region=EXPECTED_NEW)


def test_an_extra_intent_on_the_trial_region_refuses_everything():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    db.add_intent("I-extra", "R-new", "pending")
    with pytest.raises(trial.ReconciliationRequired, match="has 2 new work intents"):
        trial.identify_trial_items(snap, db.trial_state(None, None, None), segment_id="segB",
                                   expected_region=EXPECTED_NEW)


def test_cleanup_refuses_a_second_region_on_the_same_segment_before_any_write():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state="pending")
    db.add_region("R-2", "segB", "segB", status="pending", language="en", version="v9")
    db.add_intent("I-2", "R-2", "pending")
    manifest = manifest_for(snap, expected_region=EXPECTED_NEW)
    with pytest.raises(trial.ReconciliationRequired, match="unexpected new region R-2"):
        cleanup(db, manifest)
    assert db.intents["I-2"]["state"] == "pending" and db.regions["R-2"]["status"] == "pending"
    assert db.intents["I-new"]["state"] == "pending" and db.deleted == []


def test_when_admission_created_nothing_another_partys_region_on_the_segment_is_kept_intact():
    """Codex: the trial created no region; another party's new region sits on the same segment with another language and
    version, and the trial learner has no request for it. Cleanup must stop before any mutation."""
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    db.add_region("R-theirs", "segB", "segB", status="pending", transcript="tr", language="en", version="v9")
    db.add_intent("I-theirs", "R-theirs", "pending")
    db.add_event("E-theirs", "segB")
    with pytest.raises(trial.ReconciliationRequired):
        cleanup(db, manifest_for(snap))
    assert db.regions["R-theirs"]["status"] == "pending"
    assert db.intents["I-theirs"]["state"] == "pending" and "E-theirs" in db.events
    assert db.deleted == [] and db.intents["I-old"]["state"] == "running"


def test_a_flagged_identity_fails_the_run_and_a_clean_one_passes():
    stages = {"ledger_reconciliation": {"status": "ok", "within_soft_time_limit": True}}
    ok = {"cost_cap_holds": True, "stages": stages}
    assert trial.trial_passed(ok, {}) is True
    assert trial.trial_passed(ok, {"reconciliation_required": "reconciliation required: x"}) is False
    assert trial.trial_passed({"cost_cap_holds": False, "stages": stages}, {}) is False


# --- cleanup: pending, running, retry; old rows kept; idempotent -------------------------------------------------------

@pytest.mark.parametrize("state", ["pending", "dispatched", "running"])
def test_cleanup_cancels_the_trials_open_work_with_a_consistent_failure_and_frees_the_region(state):
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state=state)
    removed = cleanup(db, manifest_for(snap))
    assert db.intents["I-new"]["state"] == "failed" and db.intents["I-new"]["claim_token"] is None
    assert db.intents["I-new"]["failure_class"] == "permanent" and db.intents["I-new"]["last_error_at"] is not None
    assert db.regions["R-new"]["status"] == "failed"
    assert removed["work_intents_cancelled"] == 1 and removed["regions_failed"] == 1 and removed["snapshot_intact"]


def test_cleanup_for_a_retry_pending_intent_ends_it_terminally_and_fails_its_region():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state="pending")
    db.intents["I-new"].update(failure_class="transient", next_retry_at="later")  # a retry was scheduled
    cleanup(db, manifest_for(snap))
    assert db.intents["I-new"]["state"] == "failed" and db.intents["I-new"]["next_retry_at"] is None
    assert db.regions["R-new"]["status"] == "failed"


def test_cleanup_keeps_old_events_requests_intents_and_regions_and_deletes_only_the_trials():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    cleanup(db, manifest_for(snap))
    assert "E-old" in db.events and "R-old" in db.requests and db.intents["I-old"]["state"] == "running"
    assert db.regions["R-old"]["status"] == "ready"
    assert "E-new" not in db.events and "R-new" not in db.requests and "C-new" not in db.calls
    assert all(entry[1].get("id") != "E-old" for entry in db.deleted)


def test_cleanup_works_without_the_manifest_id_lists_after_a_lost_response():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    manifest = manifest_for(snap)  # no region, intent or event lists: the answers were lost
    cleanup(db, manifest)
    assert db.intents["I-new"]["state"] == "failed" and "E-new" not in db.events and "E-old" in db.events


def test_cleanup_refuses_before_any_write_when_a_new_row_is_not_provably_the_trials():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    db.add_event("E-unknown", "segZ")
    with pytest.raises(trial.ReconciliationRequired):
        cleanup(db, manifest_for(snap))
    assert db.intents["I-new"]["state"] == "pending" and "E-new" in db.events and db.deleted == []


def test_cleanup_refuses_when_there_is_no_before_state():
    db = seeded_with_old_rows()
    add_trial_rows(db)
    with pytest.raises(SystemExit, match="no before-state snapshot"):
        cleanup(db, manifest_for(None))
    assert db.deleted == [] and db.intents["I-new"]["state"] == "pending"


def test_cleanup_stops_loudly_when_a_cancel_changes_no_row():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    with pytest.raises(SystemExit, match="changed 0 rows"):
        cleanup(db, manifest_for(snap), cancel_intent=lambda iid: 0)
    assert db.events and "E-new" in db.events and db.deleted == []  # nothing deleted after a failed cancel


def test_a_failure_between_cancelling_and_failing_the_region_is_completed_by_running_again():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)

    def broken_region(rid):
        raise OSError("connection reset while failing the region")

    with pytest.raises(OSError):
        cleanup(db, manifest_for(snap), fail_region=broken_region)
    assert db.intents["I-new"]["state"] == "failed" and db.regions["R-new"]["status"] == "processing"
    assert "E-new" in db.events  # the trial's rows are not removed while its work is still open
    cleanup(db, manifest_for(snap))
    assert db.regions["R-new"]["status"] == "failed" and "E-new" not in db.events and "E-old" in db.events


def test_repeated_cleanup_changes_nothing_the_second_time():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db)
    manifest = manifest_for(snap, expected_region=EXPECTED_NEW)  # the admitted identity a real run records
    first = cleanup(db, manifest)
    before = repr(db.intents), repr(db.regions), repr(db.events), repr(db.requests), repr(db.calls)
    second = cleanup(db, manifest)
    assert before == (repr(db.intents), repr(db.regions), repr(db.events), repr(db.requests), repr(db.calls))
    assert first["work_intents_cancelled"] == 1 and second["work_intents_cancelled"] == 0
    assert second["learner_practice_events_removed"] == 0 and second["snapshot_intact"]


def _flaky_calls_delete(db):
    """Deletes as the database does, except the first ai_cost_calls delete fails: the requests and events are gone by then."""
    pending = {"fail": True}

    def delete(table, match):
        if table == "ai_cost_calls" and pending.pop("fail", False):
            raise OSError("connection reset after the requests were removed")
        return db.delete(table, match)
    return delete


def test_a_lost_admission_response_and_a_failure_after_the_requests_are_removed_finish_from_the_saved_manifest(tmp_path):
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state="running")  # the admission ran but its response was lost: no admitted region is recorded
    path = tmp_path / "manifest.json"
    manifest = manifest_for(snap)  # only what was recorded before the first write

    def persist(saved):
        path.write_text(json.dumps(saved), encoding="utf-8")

    with pytest.raises(OSError):
        cleanup(db, manifest, delete=_flaky_calls_delete(db), persist_manifest=persist)
    assert "R-new" not in db.requests and "E-new" not in db.events  # removed before the failure
    assert db.regions["R-new"]["status"] == "failed" and db.intents["I-new"]["state"] == "failed"
    assert "C-new" in db.calls  # the failure stopped before the ledger calls

    reloaded = json.loads(path.read_text(encoding="utf-8"))
    assert reloaded["verified_identity"] == {"regions": ["R-new"], "intents": ["I-new"],
                                             "requests": ["R-new"], "events": ["E-new"]}
    removed = cleanup(db, reloaded, persist_manifest=persist)  # the request that proved the region is gone now
    assert removed["snapshot_intact"] and "C-new" not in db.calls
    assert "E-old" in db.events and "R-old" in db.requests and db.intents["I-old"]["state"] == "running"
    assert db.regions["R-old"]["status"] == "ready"


def test_when_the_identity_cannot_be_saved_nothing_in_the_database_is_written():
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state="running")

    def failing_save(saved):
        raise OSError("disk full")

    with pytest.raises(OSError):
        cleanup(db, manifest_for(snap), persist_manifest=failing_save)
    assert db.deleted == [] and db.calls and db.intents["I-new"]["state"] == "running"
    assert db.regions["R-new"]["status"] == "processing"


def test_a_row_that_appears_after_the_identity_was_saved_refuses_the_next_pass(tmp_path):
    db = seeded_with_old_rows()
    snap = snapshot_of(db)
    add_trial_rows(db, state="running")
    path = tmp_path / "manifest.json"

    def persist(saved):
        path.write_text(json.dumps(saved), encoding="utf-8")

    with pytest.raises(OSError):
        cleanup(db, manifest_for(snap), delete=_flaky_calls_delete(db), persist_manifest=persist)
    db.add_event("E-stranger", "segB")  # appears between the two passes
    with pytest.raises(trial.ReconciliationRequired, match="not in the verified identity"):
        cleanup(db, json.loads(path.read_text(encoding="utf-8")), persist_manifest=persist)
    assert "E-stranger" in db.events and db.intents["I-old"]["state"] == "running"


def test_cleanup_refuses_to_remove_a_library_item_that_existed_before_the_run():
    db = seeded_with_old_rows()
    snap = {**snapshot_of(db), "library_item_id": "lib-1"}
    add_trial_rows(db)
    with pytest.raises(SystemExit, match="existed before the run"):
        cleanup(db, manifest_for(snap, created_library_item=True))
    assert db.intents["I-new"]["state"] == "pending" and db.deleted == []


@pytest.mark.parametrize(
    "override,expected_msg",
    [
        ({"environment": "production"}, "development"),
        ({"database_host": "other.supabase.co"}, "not the expected"),
        ({"ledger_mode": "off"}, "AI_COST_LEDGER_MODE must be 'record'"),
        ({"open_intents": lambda vid: [{"id": "i1", "state": "pending"}]}, "open content work"),
        ({"recent_intent_activity": lambda mins: 1}, "changed in the last 60 minutes"),
        ({"ledger_view_reachable": lambda: False}, "v3.ai_cost_call_charges is not reachable"),
        ({"existing_video": lambda ext: None}, "not in the content catalog"),
        ({"video_state": lambda vid: {"processing_status": "processing"}}, "transcript is not ready"),
    ],
)
def test_preflight_refuses_before_writing_manifest(tmp_path, override, expected_msg):
    base = dict(
        environment="development",
        database_host=DB_HOST,
        ledger_mode="record",
        provider=trial.DEFAULT_PROVIDER,
        preparation_model=MODEL,
        price_version=PRICE_VERSION,
        existing_video=lambda ext: {"id": "v1", "duration_ms": 60_000},
        video_state=lambda vid: {"processing_status": "transcript_ready"},
        open_intents=lambda vid: [],
        recent_intent_activity=lambda mins: 0,
        ledger_view_reachable=lambda: True,
        transcript=lambda vid: {
            "transcript_id": "t1",
            "source": "ai",
            "duration_ms": 60_000,
            "segments": [{"id": "s1", "sequence_number": 1, "start_ms": 0, "end_ms": 4000, "text": "Enough text for one segment."}],
        },
        existing_regions=lambda tid: [],
        learning_object_segment_ids=lambda vid: set(),
        learner_library_item=lambda lid, vid: "lib-1",
        learner_workspace=lambda lid, item_id: None,
        import_video=lambda lid, url: {},
        save_region=lambda *a: None,
        run_region_task=lambda iid: {},
        region=lambda rid: {},
        cost_call_charges=lambda rid: [],
        cost_calls=lambda rid: [],
        trial_state=trial_state_empty,
        published=[],
    )
    base.update(override)
    deps = trial.RecordTrialDeps(**base)
    with pytest.raises(SystemExit, match=expected_msg):
        trial.preflight_record_trial(
            deps,
            external_id="B-yFC4n6nfA",
            expected_database_host=DB_HOST,
            confirmed_isolated=True,
        )


def test_exceeding_max_ai_requests_during_run_stops_and_marks_budget_stopped(tmp_path):
    out_dir = tmp_path / "stop_out"
    log_path = out_dir / "backend.log"
    local_ledger = trial.BudgetLedger(out_dir / "ledger.json", cap_usd=trial.DEFAULT_CAP_USD)
    gate = trial.BoundedEgressGate(local_ledger, PRICING, DB_HOST, max_ai_requests=1)
    published: list = []
    budget_intent = uuid.uuid4()

    def run_too_many_calls(intent_id: str) -> dict:
        ai_req = httpx.Request(
            "POST",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            json={"model": MODEL, "messages": []},
        )
        gate.handle(
            lambda r: httpx.Response(200, json={"usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}),
            ai_req,
        )
        gate.handle(
            lambda r: httpx.Response(200, json={"usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}),
            ai_req,
        )
        return {"status": "ready", "region_preparation_id": "reg-1"}

    deps = trial.RecordTrialDeps(
        environment="development",
        database_host=DB_HOST,
        ledger_mode="record",
        provider=trial.DEFAULT_PROVIDER,
        preparation_model=MODEL,
        price_version=PRICE_VERSION,
        existing_video=lambda ext: {"id": "v1", "duration_ms": 60_000},
        video_state=lambda vid: {"processing_status": "transcript_ready"},
        open_intents=lambda vid: [],
        recent_intent_activity=lambda mins: 0,
        ledger_view_reachable=lambda: True,
        transcript=lambda vid: {
            "transcript_id": "t1",
            "source": "ai",
            "duration_ms": 60_000,
            "segments": [{"id": "s1", "sequence_number": 1, "start_ms": 0, "end_ms": 4000, "text": "Enough text for one segment."}],
        },
        existing_regions=lambda tid: [],
        learning_object_segment_ids=lambda vid: set(),
        learner_library_item=lambda lid, vid: "lib-1",
        learner_workspace=lambda lid, item_id: None,
        import_video=lambda lid, url: {},
        save_region=lambda *a: published.append(
            VideoWorkIntent(id=budget_intent, video_id=uuid.uuid4(), stage="region_preparation", generation=1,
                            state="pending")
        ),
        run_region_task=run_too_many_calls,
        region=lambda rid: {"transcript_id": "t1", "start_segment_id": "s1", "end_segment_id": "s1",
                            "support_language_code": "vi", "preparation_version": "v1"},
        cost_call_charges=lambda rid: [{"id": "call-1"}],
        cost_calls=lambda rid: [{"id": "call-1"}],
        trial_state=trial_state_from(published, segment_id="s1", transcript_id="t1",
                                     links={str(budget_intent): "reg-1"}),
        published=published,
    )

    with pytest.raises(trial.BudgetExhausted, match="record trial stopped"):
        trial.run_record_trial(
            deps=deps,
            ledger=local_ledger,
            gate=gate,
            learner_id=trial.DEFAULT_LEARNER_ID,
            video_url=trial.DEFAULT_VIDEO_URL,
            external_id="B-yFC4n6nfA",
            expected_database_host=DB_HOST,
            out=out_dir,
            log_path=log_path,
            confirmed_isolated=True,
        )
    saved = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert saved["passed"] is False
    assert saved["stages"]["region_preparation"]["status"] == "budget_stopped"
    assert manifest["region_preparation_ids"] == ["reg-1"]
    assert manifest["call_ids"] == ["call-1"]

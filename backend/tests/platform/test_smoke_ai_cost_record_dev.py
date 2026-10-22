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


class _DummyResponse(BaseModel):
    answer: str


class FakePostgrestLedgerDB:
    """In-memory PostgREST RPC + `v3.ai_cost_call_charges` simulator for `SupabaseAICostLedger`."""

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
                "charge_basis": "open",
                "reserved_usd": float(params["p_amount_usd"]),
                "actual_usd": None,
                "late_actual_usd": None,
                "charged_usd": float(params["p_amount_usd"]),
                "bound_violation": False,
                "settle_conflict": False,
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
                "charge_basis": "settled",
                "actual_usd": float(actual) if actual is not None else None,
                "charged_usd": charged,
                "bound_violation": bool(actual is not None and float(actual) > reserved),
                "http_status": params.get("p_http_status"),
                "prompt_tokens": params.get("p_prompt_tokens"),
                "output_tokens": params.get("p_output_tokens"),
                "total_tokens": params.get("p_total_tokens"),
            })
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=dict(row)))
        raise AssertionError(f"unexpected RPC {name}")

    def charges_for_region(self, region_id: str) -> list[dict]:
        return [
            dict(row)
            for row in self.calls.values()
            if row["kind"] == "region_preparation" and str(row["work_key"]) == str(region_id)
        ]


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
    assert len(sent) == 7  # 5 DB calls + 2 allowed AI calls; the 3rd AI call was never sent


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


def test_full_in_process_record_trial_reconciles_logs_postgrest_and_local_ledger(tmp_path):
    out_dir = tmp_path / "trial_out"
    log_path = out_dir / "backend.log"
    trial.log_to_file(log_path)
    root_logger = logging.getLogger()

    fake_db = FakePostgrestLedgerDB()
    postgrest_ledger = SupabaseAICostLedger(fake_db)
    local_ledger = trial.BudgetLedger(out_dir / "ledger.json", cap_usd=trial.DEFAULT_CAP_USD)
    gate = trial.BoundedEgressGate(local_ledger, PRICING, DB_HOST, max_ai_requests=5)

    video_id = str(uuid.uuid4())
    transcript_id = str(uuid.uuid4())
    segment_id = str(uuid.uuid4())
    region_id = uuid.uuid4()
    learner_id = trial.DEFAULT_LEARNER_ID
    published: list = []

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

    def run_region_task(intent_id: str) -> dict:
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
            "work_intent_id": intent_id,
            "usable_count": 1,
        }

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
        save_region=lambda lid, item_id, s_id, e_id: published.append(
            SimpleNamespace(id=uuid.uuid4(), stage="region_preparation", region_preparation_id=region_id)
        ),
        run_region_task=run_region_task,
        region=lambda rid: {
            "id": str(region_id),
            "status": "ready",
            "usable_count": 1,
            "questions_status": "ready",
            "start_segment_id": segment_id,
            "end_segment_id": segment_id,
        },
        cost_call_charges=fake_db.charges_for_region,
        find_run_rows=lambda lid, ext: {"video_id": video_id, "library_item_id": "lib-item-1", "region_preparation_ids": [str(region_id)]},
        published=published,
    )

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

    assert result["passed"] is True
    assert result["cost_cap_holds"] is True
    assert result["ai_requests_sent"] == 3
    rec = result["stages"]["ledger_reconciliation"]["value"]["reconciliation"]
    assert rec["call_count"] == 3
    assert rec["prompt_tokens_total"] == 420 + 380 + 510
    assert rec["output_tokens_total"] == (110 + 30) + (80 + 20) + 140
    # 2 calls @ max_tokens=1600 (0.0136 USD) + 1 call @ max_tokens=2000 (0.0146 USD) = 0.0418 USD reserved in PostgREST
    assert rec["reserved_usd_total"] == pytest.approx(0.0146 + 0.0136 + 0.0136)
    expected_actual = ((420 + 380 + 510) * 0.30 + (140 + 100 + 140) * 2.50) / 1_000_000
    assert rec["actual_usd_total"] == pytest.approx(expected_actual, abs=1e-6)
    assert result["charged_usd_total"] == pytest.approx(expected_actual, abs=1e-6)


def test_reconcile_ledger_rejects_warnings_or_mismatches():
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
    good_row = {
        "id": call_id,
        "scope_id": None,
        "kind": "region_preparation",
        "work_key": region_id,
        "provider": trial.DEFAULT_PROVIDER,
        "model": MODEL,
        "price_version": PRICE_VERSION,
        "state": "settled",
        "charge_basis": "settled",
        "reserved_usd": 0.0146,
        "actual_usd": 0.00112,
        "charged_usd": 0.00112,
        "bound_violation": False,
        "settle_conflict": False,
        "http_status": 200,
        "prompt_tokens": 400,
        "output_tokens": 400,
        "total_tokens": 800,
    }
    summary = trial.reconcile_ledger(
        region_preparation_id=region_id,
        log_text=good_log,
        db_rows=[good_row],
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
            db_rows=[good_row],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )

    # 2. Non-null scope_id in record mode
    with pytest.raises(trial.StageRejected, match="non-null scope_id"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log,
            db_rows=[{**good_row, "scope_id": str(uuid.uuid4())}],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )

    # 3. Token mismatch between llm_usage and DB row
    with pytest.raises(trial.StageRejected, match="token mismatch"):
        trial.reconcile_ledger(
            region_preparation_id=region_id,
            log_text=good_log,
            db_rows=[{**good_row, "output_tokens": 300, "total_tokens": 700}],
            local_charged_usd=0.00112,
            gate_ai_requests=1,
            max_ai_requests=5,
            expected_provider=trial.DEFAULT_PROVIDER,
            expected_model=MODEL,
            expected_price_version=PRICE_VERSION,
        )


def test_cleanup_removes_new_region_and_ledger_rows_and_restores_workspace():
    learner = trial.DEFAULT_LEARNER_ID
    deleted: list[tuple[str, dict]] = []
    restored: list[tuple[str, dict | None]] = []
    manifest = {
        "database_host": DB_HOST,
        "learner_id": str(learner),
        "external_id": "B-yFC4n6nfA",
        "library_item_id": "lib-1",
        "created_library_item": False,
        "previous_workspace": {"position_ms": 5000, "region_transcript_id": None, "region_start_segment_id": None, "region_end_segment_id": None},
        "pre_existing_region_preparation_ids": ["old-reg"],
        "region_preparation_ids": ["new-reg"],
        "call_ids": ["c1", "c2"],
    }
    removed = trial.cleanup_record_trial(
        manifest,
        database_host=DB_HOST,
        learner_id=learner,
        delete=lambda table, match: deleted.append((table, match)) or 1,
        find_run_rows=lambda l, e: {"library_item_id": "lib-1", "region_preparation_ids": ["old-reg", "new-reg"]},
        restore_workspace=lambda item_id, prev: restored.append((item_id, prev)),
        cost_call_charges=lambda reg_id: [],
    )
    assert deleted == [
        ("learner_region_preparation_requests", {"user_id": str(learner), "region_preparation_id": "new-reg"}),
        ("ai_cost_calls", {"kind": "region_preparation", "work_key": "new-reg"}),
    ]
    assert restored == [("lib-1", manifest["previous_workspace"])]
    assert removed["workspace_restored"] is True
    assert removed["remaining_ai_cost_calls_for_region"] == 0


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
        find_run_rows=lambda lid, ext: {},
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
            SimpleNamespace(id=uuid.uuid4(), stage="region_preparation", region_preparation_id="reg-1")
        ),
        run_region_task=run_too_many_calls,
        region=lambda rid: {},
        cost_call_charges=lambda rid: [{"id": "call-1"}],
        find_run_rows=lambda lid, ext: {"library_item_id": "lib-1", "region_preparation_ids": ["reg-1"]},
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


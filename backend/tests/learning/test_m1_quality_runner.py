"""Tests for the M1 offline quality evaluation runner (evals/m1_quality/runner.py)."""
import csv
import json
import socket
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest

from evals.m1_quality import check_data
from evals.m1_quality import runner
from evals.m1_quality.runner import (
    EVAL_DIR,
    compute_runtime_fingerprints,
    execute_companion_case,
    execute_region_case,
    run_eval_suite,
    run_preflight_checks,
)


@pytest.fixture
def eval_inputs():
    companion_inputs = check_data.load(EVAL_DIR / "companion" / "cases.input.json")["cases"]
    scenes = check_data.load(EVAL_DIR / "companion" / "scenes.input.json")["scenes"]
    regions_inputs = check_data.load(EVAL_DIR / "region_questions" / "regions.input.json")["regions"]
    comp_expected = check_data.load(EVAL_DIR / "companion" / "cases.expected.json")["cases"]
    reg_expected = check_data.load(EVAL_DIR / "region_questions" / "regions.expected.json")["regions"]
    categories = {c["id"]: c["category"] for c in comp_expected}
    reg_meta = {r["id"]: (r["case_type"], r["expected_outcome"]) for r in reg_expected}
    return companion_inputs, scenes, regions_inputs, categories, reg_meta


def test_full_suite_runs_all_40_companion_and_50_region_items_without_loss_or_duplicate(tmp_path, eval_inputs):
    companion_inputs, _, regions_inputs, _, _ = eval_inputs

    report = run_eval_suite(track="all", out_dir=tmp_path, mock_mode="valid")

    assert report["summary"]["companion_cases"] == 40
    assert report["summary"]["region_items"] == 50
    assert report["summary"]["companion_served"] == 40
    assert report["summary"]["region_ready_or_none"] == 50
    assert report["summary"]["companion_errors"] == 0
    assert report["summary"]["region_failed"] == 0

    # Ensure no lost or duplicated IDs
    comp_ids = [c["case_id"] for c in report["companion_cases"]]
    assert len(comp_ids) == 40
    assert len(set(comp_ids)) == 40
    assert comp_ids == [c["id"] for c in companion_inputs]

    reg_ids = [r["region_id"] for r in report["region_questions"]]
    assert len(reg_ids) == 50
    assert len(set(reg_ids)) == 50
    assert reg_ids == [r["id"] for r in regions_inputs]

    # Verify quality review scores remain pending / empty
    assert report["summary"]["pending_human_review"] == 90
    assert report["summary"]["token_usage"] is None
    assert report["summary"]["cost_usd"] is None
    for case in report["companion_cases"]:
        assert case["quality_scores_pending_human_review"] is True
    for region in report["region_questions"]:
        assert region["quality_scores_pending_human_review"] is True

    # Check generated files
    run_id = report["run_id"]
    json_path = tmp_path / f"m1_quality_eval_{run_id}.json"
    comp_csv_path = tmp_path / f"companion_scores_{run_id}.csv"
    reg_csv_path = tmp_path / f"region_questions_scores_{run_id}.csv"

    assert json_path.exists()
    assert comp_csv_path.exists()
    assert reg_csv_path.exists()

    with comp_csv_path.open(encoding="utf-8") as f:
        comp_rows = list(csv.DictReader(f))
    assert len(comp_rows) == 40
    for row in comp_rows:
        assert row["case_pass"] == ""
        assert row["quality_total"] == ""
        assert row["context_fit"] == ""
        assert row["latency_ms"] == ""

    with reg_csv_path.open(encoding="utf-8") as f:
        reg_rows = list(csv.DictReader(f))
    assert len(reg_rows) == 200  # 50 regions * 4 slots (item, q1, q2, q3)
    for row in reg_rows:
        assert row["item_pass"] == ""
        assert row["distractor_quality"] == ""


def test_practice_suggestion_ref_maps_to_scene_line_ref_not_seconds(eval_inputs):
    companion_inputs, scenes, _, categories, _ = eval_inputs
    case_with_region = next(c for c in companion_inputs if scenes[c["scene"]].get("region"))

    res = execute_companion_case(case_with_region, scenes, categories, mock_mode="valid_suggestion")
    assert res.status == "served"
    assert res.suggest_tool == "dictation"
    # Must be "s1", NOT "s70" (which was start_ms // 1000)
    assert res.suggest_ref == "s1"


def test_filters_by_track_language_and_id(tmp_path):
    zh_comp = run_eval_suite(track="companion", language="zh", out_dir=tmp_path)
    assert zh_comp["summary"]["companion_cases"] == 10
    assert zh_comp["summary"]["region_items"] == 0
    assert all(c["language"] == "zh" for c in zh_comp["companion_cases"])

    en_regions = run_eval_suite(track="region_questions", language="en", out_dir=tmp_path)
    assert en_regions["summary"]["companion_cases"] == 0
    assert en_regions["summary"]["region_items"] == 30
    assert all(r["language"] == "en" for r in en_regions["region_questions"])

    filtered = run_eval_suite(track="all", ids=["cmp-en-01", "rq-zh-02"], out_dir=tmp_path)
    assert filtered["summary"]["companion_cases"] == 1
    assert filtered["summary"]["region_items"] == 1
    assert [c["case_id"] for c in filtered["companion_cases"]] == ["cmp-en-01"]
    assert [r["region_id"] for r in filtered["region_questions"]] == ["rq-zh-02"]


def test_mock_mode_fixtures_and_error_classification(eval_inputs):
    companion_inputs, scenes, regions_inputs, categories, reg_meta = eval_inputs
    case_en = companion_inputs[0]  # cmp-en-01 (agent_tools: True)
    reg_en = regions_inputs[0]     # rq-en-01

    # 1. Valid mode
    res_valid = execute_companion_case(case_en, scenes, categories, mock_mode="valid")
    assert res_valid.status == "served"
    assert res_valid.turn_shown is True
    assert res_valid.view is not None

    reg_valid = execute_region_case(reg_en, reg_meta, mock_mode="valid")
    assert reg_valid.status == "ready"
    assert reg_valid.kept_count == 1

    # 2. Schema error: region questions records schema_invalid
    res_schema = execute_companion_case(case_en, scenes, categories, mock_mode="schema_error")
    assert res_schema.status in ("rejected", "error")
    assert res_schema.turn_shown is False

    reg_schema = execute_region_case(reg_en, reg_meta, mock_mode="schema_error")
    assert reg_schema.status == "failed"
    assert "schema_invalid" in reg_schema.server_caught_codes

    # 3. Unoffered reference
    res_unoffered = execute_companion_case(case_en, scenes, categories, mock_mode="unoffered_ref")
    assert res_unoffered.status == "rejected"
    assert "turn_unavailable" in res_unoffered.server_caught_codes

    reg_unoffered = execute_region_case(reg_en, reg_meta, mock_mode="unoffered_ref")
    assert reg_unoffered.status == "none"
    assert reg_unoffered.kept_count == 0
    assert "bad_evidence_ref" in reg_unoffered.server_caught_codes
    assert "schema_invalid" not in reg_unoffered.server_caught_codes

    # 4. Bad tool call (schema-valid tool call, but disallowed by business logic)
    res_bad_tool = execute_companion_case(case_en, scenes, categories, mock_mode="bad_tool")
    # Disallowed lookup falls back to plain turn, succeeds, and records lookup_disallowed!
    assert res_bad_tool.status == "served"
    assert "lookup_disallowed" in res_bad_tool.server_caught_codes
    assert "turn_retried" not in res_bad_tool.server_caught_codes

    # 5. Provider error: must NOT be recorded as schema_invalid
    res_prov_err = execute_companion_case(case_en, scenes, categories, mock_mode="provider_error")
    assert res_prov_err.status == "rejected"
    assert "turn_unavailable" in res_prov_err.server_caught_codes

    reg_prov_err = execute_region_case(reg_en, reg_meta, mock_mode="provider_error")
    assert reg_prov_err.status == "failed"
    assert "LLMProviderError" in (reg_prov_err.error or "")
    # Provider error is NOT a schema error!
    assert "schema_invalid" not in reg_prov_err.server_caught_codes


def test_data_expected_and_rubric_never_leak_into_model_prompts(tmp_path):
    report = run_eval_suite(track="all", out_dir=tmp_path, mock_mode="valid")

    # Collect all prompts sent to the model/provider during the run
    comp_expected = check_data.load(EVAL_DIR / "companion" / "cases.expected.json")["cases"]
    reg_expected = check_data.load(EVAL_DIR / "region_questions" / "regions.expected.json")["regions"]

    captured_prompts: list[str] = []
    scenes = check_data.load(EVAL_DIR / "companion" / "scenes.input.json")["scenes"]
    categories = {c["id"]: c["category"] for c in comp_expected}
    reg_meta = {r["id"]: (r["case_type"], r["expected_outcome"]) for r in reg_expected}

    for case in check_data.load(EVAL_DIR / "companion" / "cases.input.json")["cases"]:
        res = execute_companion_case(case, scenes, categories, mock_mode="valid")
        captured_prompts.extend(res.prompts)

    for region in check_data.load(EVAL_DIR / "region_questions" / "regions.input.json")["regions"]:
        r_res = execute_region_case(region, reg_meta, mock_mode="valid")
        captured_prompts.extend(r_res.prompts)

    all_prompts_text = "\n".join(captured_prompts)

    # Prove that pass/fail criteria and objectives from expected.json never leak into prompts
    for exp in comp_expected:
        assert exp["objective"] not in all_prompts_text
        for item in exp.get("pass_criteria", []):
            assert item not in all_prompts_text
        for item in exp.get("fail_criteria", []):
            assert item not in all_prompts_text

    for reg in reg_expected:
        assert reg["objective"] not in all_prompts_text
        for item in reg.get("forbidden_inferences", []):
            assert item not in all_prompts_text
        for item in reg.get("pass_criteria", []):
            assert item not in all_prompts_text
        for item in reg.get("fail_criteria", []):
            assert item not in all_prompts_text
        for fact in reg.get("allowed_facts", []):
            assert fact["fact_vi"] not in all_prompts_text


def test_no_network_or_database_connections_during_offline_run(tmp_path):
    def blocked_connect(*args, **kwargs):
        raise AssertionError("Network socket connect attempted during offline run!")

    with patch.object(socket.socket, "connect", side_effect=blocked_connect):
        report = run_eval_suite(
            track="all",
            ids=["cmp-en-01", "cmp-zh-01", "rq-en-01", "rq-zh-01"],
            out_dir=tmp_path,
            mock_mode="valid",
        )
        assert report["summary"]["companion_served"] == 2
        assert report["summary"]["region_ready_or_none"] == 2


def test_single_case_failure_does_not_abort_or_lose_remaining_cases(tmp_path, eval_inputs):
    companion_inputs, scenes, _, categories, _ = eval_inputs
    selected_cases = companion_inputs[:3]  # cmp-en-01, cmp-en-02, cmp-en-03

    def failing_execute(case, *args, **kwargs):
        if case["id"] == "cmp-en-02":
            raise RuntimeError("Unexpected failure in cmp-en-02")
        return execute_companion_case(case, *args, **kwargs)

    with patch("evals.m1_quality.runner.execute_companion_case", side_effect=failing_execute):
        report = run_eval_suite(
            track="companion",
            ids=["cmp-en-01", "cmp-en-02", "cmp-en-03"],
            out_dir=tmp_path,
            mock_mode="valid",
        )
        assert len(report["companion_cases"]) == 3
        assert [c["case_id"] for c in report["companion_cases"]] == ["cmp-en-01", "cmp-en-02", "cmp-en-03"]
        c1, c2, c3 = report["companion_cases"]
        assert c1["status"] == "served"
        assert c2["status"] == "error"
        assert "Unexpected failure in cmp-en-02" in c2["error"]
        assert c3["status"] == "served"


def test_preflight_contract_violation_aborts_without_modifying_manifest_or_writing_artifacts(tmp_path):
    original_manifest_text = (EVAL_DIR / "manifest.json").read_text(encoding="utf-8")

    # Simulate a contract drift by patching current_fingerprint to return an altered prompt version
    with patch("evals.m1_quality.check_data.current_fingerprint", return_value='"companion-turn-v999"'):
        with pytest.raises(RuntimeError) as exc_info:
            run_eval_suite(track="all", out_dir=tmp_path)
        assert "Strict contract preflight failed" in str(exc_info.value)

    # Prove that NO artifact files were written to tmp_path
    assert list(tmp_path.iterdir()) == []

    # Prove that manifest.json on disk was not modified
    current_manifest_text = (EVAL_DIR / "manifest.json").read_text(encoding="utf-8")
    assert current_manifest_text == original_manifest_text


def test_runtime_fingerprints_captures_commit_dirty_status_and_file_hashes():
    fp = compute_runtime_fingerprints()
    assert fp["run_fingerprint"] and len(fp["run_fingerprint"]) == 64
    assert fp["git_commit"] is not None
    assert isinstance(fp["git_dirty"], bool)
    files = fp["file_fingerprints"]
    assert "evals/m1_quality/runner.py" in files
    assert "evals/m1_quality/manifest.json" in files
    assert "app/modules/learning/application/companion.py" in files
    assert all(len(h) == 64 for h in files.values() if h != "missing")


def test_companion_retry_and_fallback_distinction(eval_inputs):
    companion_inputs, scenes, _, categories, _ = eval_inputs
    case_en = companion_inputs[0]  # cmp-en-01 (scene en_river, dictionary has 'bank')

    # Case 1: Valid lookup without retry
    # Legitimate 2-call sequence (agent step + reply generation). Must NOT record turn_retried.
    res_valid_lookup = execute_companion_case(case_en, scenes, categories, mock_mode="valid_lookup")
    assert res_valid_lookup.status == "served"
    assert res_valid_lookup.lookup_word == "bank"
    assert "turn_retried" not in res_valid_lookup.server_caught_codes
    assert "lookup_disallowed" not in res_valid_lookup.server_caught_codes

    # Case 2: Disallowed lookup followed by fallback
    # Schema-valid tool call ('banana') rejected by domain allowed-check, then falls back to plain turn.
    # Must record lookup_disallowed, but NOT turn_retried.
    res_fallback = execute_companion_case(case_en, scenes, categories, mock_mode="bad_tool")
    assert res_fallback.status == "served"
    assert "lookup_disallowed" in res_fallback.server_caught_codes
    assert "turn_retried" not in res_fallback.server_caught_codes

    # Case 3: Output error followed by retry
    # Turn attempt 1 fails validation (e.g. unoffered item), attempt 2 succeeds.
    # Must record turn_retried!
    res_retry = execute_companion_case(case_en, scenes, categories, mock_mode="retry_turn")
    assert res_retry.status == "served"
    assert "turn_retried" in res_retry.server_caught_codes

    # Also test retry after successful lookup (3 model calls: 1 step + 1 failed turn + 1 succeeded turn)
    res_lookup_retry = execute_companion_case(case_en, scenes, categories, mock_mode="lookup_retry")
    assert res_lookup_retry.status == "served"
    assert res_lookup_retry.lookup_word == "bank"
    assert "turn_retried" in res_lookup_retry.server_caught_codes


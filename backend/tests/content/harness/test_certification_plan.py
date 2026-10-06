"""Offline plan guardrails; never substituted for hosted certification."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.content.qualification.certification_plan_v6b2f import (
    PROJECT,
    coverage,
    matrix,
    validate_matrix,
)


def test_complete_matrix():
    rows = matrix()
    validate_matrix(rows)
    assert len(rows) == 29
    assert all(r["status"] == "NOT RUN — 6B-2F" for r in rows)
    assert all(len(r["invariants"]) == 10 for r in rows)


@pytest.mark.parametrize("field", ["subsystem", "injected_fault", "before_recovery",
    "recovery_authority", "terminal_state", "duplicate_tolerance",
    "integrity_invariant", "evidence_source"])
def test_incomplete_plan_rejected(field):
    rows = matrix()
    rows[0][field] = ""
    with pytest.raises(ValueError, match="Incomplete"):
        validate_matrix(rows)


def test_duplicate_or_missing_scenario_rejected():
    rows = matrix()
    rows[-1] = rows[0]
    with pytest.raises(ValueError, match="Exactly"):
        validate_matrix(rows)


@pytest.mark.parametrize("round_name", ["6B-2B", "6B-2C", "6B-2D", "6B-2E", "6B-2E-R"])
def test_historical_round_cannot_certify_current(round_name):
    with pytest.raises(ValueError, match="Wrong round/project"):
        coverage({"round": round_name, "project_ref": PROJECT, "scenarios": matrix()})


def test_historical_artifacts_are_not_current_pass():
    rows = matrix()
    for row in rows:
        row.update(status="PASS", evidence_artifact="old.json", evidence_round="6B-2E-R")
    result = coverage({"round": "6B-2F", "project_ref": PROJECT, "scenarios": rows})
    assert len(result["missing_current_evidence"]) == 29
    assert result["live_verdict"] != "PASS"


def test_even_complete_index_is_not_live_proof():
    rows = matrix()
    for row in rows:
        row.update(status="PASS", evidence_artifact="review-required.json", evidence_round="6B-2F")
    result = coverage({"round": "6B-2F", "project_ref": PROJECT, "scenarios": rows})
    assert result["missing_current_evidence"] == []
    assert result["offline_only"] is True
    assert result["live_verdict"] == "NOT ESTABLISHED BY INDEX VALIDATION"


def test_wrong_project_rejected():
    with pytest.raises(ValueError, match="Wrong round/project"):
        coverage({"round": "6B-2F", "project_ref": "production", "scenarios": matrix()})


def test_cli_is_offline_plan_only():
    root = Path(__file__).resolve().parents[3]
    child = subprocess.run([sys.executable, "-m", "scripts.content.qualification.certification_plan_v6b2f", "plan"],
                           cwd=root, capture_output=True, text=True, timeout=10)
    assert child.returncode == 0
    result = json.loads(child.stdout)
    assert result["hosted_authorized"] is False
    assert len(result["scenarios"]) == 29


def test_cli_has_no_live_authorization_bypass():
    child = subprocess.run([sys.executable, "-m", "scripts.content.qualification.certification_plan_v6b2f", "live"],
                           capture_output=True, text=True, timeout=10)
    assert child.returncode == 2

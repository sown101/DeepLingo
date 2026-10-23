"""Offline crash/fault injection: no network or real provider construction."""
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.learning.application.companion_prompts import CompanionTurnOutput
from scripts.learning import eval_m1_companion_quality as cli
from scripts.learning.companion_eval import evidence as disk
from tests.learning.test_companion import turn_output

LIMITS = {"max_requests": 120, "cap_usd": "1", "price_in": "1", "price_out": "1"}


def create(tmp_path, run_id=None, out="out.json"):
    return disk.RunEvidence.create(tmp_path / out, run_id or str(uuid4()), {
        "limits": LIMITS, "fingerprint": {"run_fingerprint": "test-only"}, "model": "synthetic"})


def model(evidence, provider):
    return cli.BudgetedModel(SimpleNamespace(generate_structured=provider), requests=120, cap=Decimal(1),
        price_in=Decimal(1), price_out=Decimal(1), evidence=evidence)


def valid(*args, **kwargs):
    return CompanionTurnOutput.model_validate(turn_output())


def test_initial_write_failure_happens_before_provider_is_constructed(tmp_path, monkeypatch):
    from app.platform.config import settings
    from app.platform.llm import openai_compatible
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "COMPANION_MODEL", "synthetic")
    calls = []
    monkeypatch.setattr(openai_compatible, "OpenAICompatibleLLMProvider", lambda **kw: calls.append(1))
    monkeypatch.setattr(sys, "argv", ["eval", "--live", "--model", "synthetic", "--price-in", "1", "--price-out", "1", "--out", str(tmp_path / "out.json")])
    monkeypatch.setattr(cli.runner, "run_preflight_checks", lambda **kw: SimpleNamespace(errors=[]))
    monkeypatch.setattr(cli.runner, "compute_runtime_fingerprints", lambda: {"test": True})
    def fail(*args):
        raise OSError("disk unavailable")
    monkeypatch.setattr(disk, "atomic_json_new", fail)
    with pytest.raises(OSError):
        cli.main()
    assert not calls


def test_reservation_failure_latches_before_send_even_when_service_retries(tmp_path, monkeypatch):
    evidence = create(tmp_path)
    calls = []
    gate = model(evidence, lambda *a, **k: calls.append(1))
    monkeypatch.setattr(evidence, "reserve", lambda item: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        gate.generate_structured("hello", CompanionTurnOutput)
    with pytest.raises(cli.EvalStopped):
        gate.generate_structured("retry", CompanionTurnOutput)
    assert not calls and disk.read_run(evidence.path)["requests"] == 0


def test_hard_process_exit_after_send_before_response_is_recoverable(tmp_path):
    evidence = create(tmp_path)
    # Abrupt process death bypasses Python exception/finally handlers and all case reports.
    code = '''
import json, os, sys
from pathlib import Path
from decimal import Decimal
from types import SimpleNamespace
from scripts.learning.companion_eval.evidence import RunEvidence
from scripts.learning.eval_m1_companion_quality import BudgetedModel
from app.modules.learning.application.companion_prompts import CompanionTurnOutput
p=Path(sys.argv[1]); e=RunEvidence(p,json.loads((p/'identity.json').read_text()))
e.begin_case('crashed-case')
def provider(*a,**kw):
    (p/'fake-provider-sent').write_text('sent')
    os._exit(23)
m=BudgetedModel(SimpleNamespace(generate_structured=provider),requests=120,cap=Decimal(1),price_in=Decimal(1),price_out=Decimal(1),evidence=e)
m.generate_structured('synthetic prompt',CompanionTurnOutput)
'''
    result = subprocess.run([sys.executable, "-c", code, str(evidence.path)], cwd=Path(__file__).parents[2], timeout=30, capture_output=True)
    assert result.returncode == 23, result.stderr.decode(errors="replace")
    recovered = disk.read_run(evidence.path)
    assert (evidence.path / "fake-provider-sent").exists()
    assert recovered["requests"] == 1 and Decimal(recovered["reserved_usd"]) > 0
    assert recovered["attempts"][0]["outcome"] == "unknown"
    assert recovered["incomplete_cases"] == ["crashed-case"]
    assert recovered["terminal"] is None and recovered["execution_resumable"] is False
    with pytest.raises(cli.EvalStopped, match="inspection-only"):
        model(evidence, valid)


def test_stop_mid_case_preserves_returned_output_before_case_checkpoint(tmp_path):
    evidence = create(tmp_path)
    evidence.begin_case("half-case")
    gate = model(evidence, valid)
    gate.generate_structured("first step", CompanionTurnOutput)
    recovered = disk.read_run(evidence.path)
    assert recovered["attempts"][0]["output"]["reply"] == turn_output()["reply"]
    assert recovered["attempts"][0]["outcome"] == "returned"
    assert recovered["cases"] == [] and recovered["incomplete_cases"] == ["half-case"]
    assert Decimal(recovered["reserved_usd"]) == gate.reserved


def test_timeout_keeps_unknown_and_full_reservation(tmp_path):
    evidence = create(tmp_path)
    def fail(*args, **kwargs):
        raise TimeoutError("sensitive provider details must not be saved")
    gate = model(evidence, fail)
    with pytest.raises(TimeoutError):
        gate.generate_structured("request", CompanionTurnOutput)
    recovered = disk.read_run(evidence.path)
    assert recovered["attempts"][0]["outcome"] == "unknown"
    assert Decimal(recovered["reserved_usd"]) == gate.reserved > 0
    assert "sensitive" not in json.dumps(recovered)


def test_invalid_output_is_recorded_and_cannot_trigger_another_send(tmp_path):
    evidence = create(tmp_path)
    calls = []
    def invalid(*args, **kwargs):
        calls.append(1)
        return {"unexpected": "secret raw response"}
    gate = model(evidence, invalid)
    with pytest.raises(ValidationError):
        gate.generate_structured("request", CompanionTurnOutput)
    with pytest.raises(cli.EvalStopped):
        gate.generate_structured("retry", CompanionTurnOutput)
    recovered = disk.read_run(evidence.path)
    assert calls == [1] and recovered["attempts"][0]["outcome"] == "invalid_output"
    assert Decimal(recovered["reserved_usd"]) > 0 and "secret raw" not in json.dumps(recovered)


def test_outcome_write_failure_after_response_retains_unknown_and_blocks_retry(tmp_path, monkeypatch):
    evidence = create(tmp_path)
    gate = model(evidence, valid)
    monkeypatch.setattr(evidence, "outcome", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        gate.generate_structured("request", CompanionTurnOutput)
    assert disk.read_run(evidence.path)["attempts"][0]["outcome"] == "unknown"
    with pytest.raises(cli.EvalStopped):
        gate.generate_structured("retry", CompanionTurnOutput)


def test_run_id_and_output_cannot_be_reused_even_for_an_empty_run(tmp_path):
    run_id = str(uuid4())
    evidence = create(tmp_path, run_id)
    before = {p.name: p.read_bytes() for p in evidence.path.iterdir()}
    with pytest.raises(FileExistsError):
        create(tmp_path, run_id, out="different.json")
    with pytest.raises(FileExistsError):
        create(tmp_path, out="out.json")
    assert before == {p.name: p.read_bytes() for p in evidence.path.iterdir()}


def test_atomic_publish_failure_leaves_old_report_and_recovery_intact(tmp_path, monkeypatch):
    evidence = create(tmp_path)
    previous = (evidence.path / "report-000001.json").read_bytes()
    def fail(*a):
        raise OSError("failed publication")
    monkeypatch.setattr(disk.os, "link", fail)
    with pytest.raises(OSError):
        evidence.checkpoint()
    assert (evidence.path / "report-000001.json").read_bytes() == previous
    assert not (evidence.path / "report-000002.json").exists()
    assert disk.read_run(evidence.path)["requests"] == 0
    assert not list(evidence.path.glob("*.tmp"))


def test_existing_snapshot_is_never_replaced_and_limit_changes_are_rejected(tmp_path):
    evidence = create(tmp_path)
    report = evidence.path / "report-000001.json"
    original = report.read_bytes()
    with pytest.raises(FileExistsError):
        disk.atomic_json_new(report, {"reset": True})
    assert report.read_bytes() == original
    with pytest.raises(cli.EvalStopped, match="Limits"):
        cli.BudgetedModel(SimpleNamespace(generate_structured=valid), requests=1, cap=Decimal(1),
            price_in=Decimal(1), price_out=Decimal(1), evidence=evidence)


def test_inspection_never_constructs_provider_or_resets_the_budget(tmp_path, monkeypatch, capsys):
    evidence = create(tmp_path)
    model(evidence, valid).generate_structured("sent", CompanionTurnOutput)
    before = {p.name: p.read_bytes() for p in evidence.path.iterdir()}
    monkeypatch.setattr(sys, "argv", ["eval", "--inspect", str(evidence.path)])
    monkeypatch.setattr(cli, "BudgetedModel", lambda *a, **k: pytest.fail("inspection must not create a model"))
    assert cli.main() == 0
    recovered = json.loads(capsys.readouterr().out)
    assert recovered["requests"] == 1 and Decimal(recovered["reserved_usd"]) > 0
    assert before == {p.name: p.read_bytes() for p in evidence.path.iterdir()}


def test_incomplete_run_claim_is_not_treated_as_a_zero_budget_new_run(tmp_path):
    path = tmp_path / "companion-evidence" / str(uuid4())
    path.mkdir(parents=True)
    with pytest.raises(ValueError, match="identity incomplete"):
        disk.read_run(path)
    with pytest.raises(FileExistsError):
        create(tmp_path, path.name)


def test_fsync_failure_before_publish_never_sends(tmp_path, monkeypatch):
    evidence = create(tmp_path)
    calls = []
    gate = model(evidence, lambda *a, **k: calls.append(1))
    def fail(fd):
        raise OSError("flush failed")
    monkeypatch.setattr(disk.os, "fsync", fail)
    with pytest.raises(OSError):
        gate.generate_structured("hello", CompanionTurnOutput)
    assert not calls and not list(evidence.path.glob("request-*.reserved.json"))
    assert gate.stopped


def test_report_failure_between_cases_preserves_request_and_case_records(tmp_path, monkeypatch):
    evidence = create(tmp_path)
    evidence.begin_case("completed-case")
    model(evidence, valid).generate_structured("request", CompanionTurnOutput)
    monkeypatch.setattr(evidence, "checkpoint", lambda: (_ for _ in ()).throw(OSError("report failed")))
    with pytest.raises(OSError):
        evidence.case_result(1, {"case_id": "completed-case", "status": "served"})
    recovered = disk.read_run(evidence.path)
    assert recovered["attempts"][0]["outcome"] == "returned" and recovered["requests"] == 1
    assert recovered["cases"][0]["status"] == "served" and recovered["incomplete_cases"] == []

import json
from pathlib import Path
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.learning.application.companion_prompts import CompanionTurnOutput
from scripts.content.meaning_quality_report import CATEGORIES, inventory_report
from scripts.learning.export_quick_review_samples import export
from scripts.learning.eval_m1_companion_quality import BudgetedModel, EvalStopped, configured_model
from scripts.learning.companion_eval.visible_checks import visible_findings
from scripts.learning.companion_eval.evidence import RunEvidence
from tests.learning.test_companion import turn_output


def budget_model(tmp_path, provider, **limits):
    evidence = RunEvidence.create(tmp_path / f"{uuid4()}.json", str(uuid4()), {"limits": {
        "max_requests": limits["requests"], "cap_usd": str(limits["cap"]),
        "price_in": str(limits["price_in"]), "price_out": str(limits["price_out"])}})
    return BudgetedModel(provider, **limits, evidence=evidence)


def test_inventory_preserves_unknown_semantics_and_all_categories():
    source = {"inventory": [{"learning_object_id": str(uuid4()), "concept": {"id": str(uuid4()),
        "language_code": "en"}, "category": c} for c in CATEGORIES]}
    report = inventory_report(source)
    assert report["total"] == 5 and set(report["counts"].values()) == {1}
    assert report["semantic_error_rate"] is None
    assert all(i["semantic_review"] == "not_evaluated" for i in report["items"])
    with pytest.raises(ValueError, match="unavailable"):
        inventory_report({"occurrences": []})
    source["inventory"].append(source["inventory"][0])
    with pytest.raises(ValueError, match="Duplicate"):
        inventory_report(source)


def test_export_keeps_rejections_and_duplicate_dispositions_without_renumbering_stable_identity():
    cid, oid, sid = map(str, (uuid4(), uuid4(), uuid4()))
    row = {"concept": {"language_code": "en", "normalized_text": "target", "id": cid},
        "dictionary_sense": {"dictionary_entry_id": str(uuid4()), "sense_id": "sense:1"},
        "learning_object_id": oid, "transcript_segment_id": sid, "part_of_speech": "noun",
        "sentence": "a target", "target_form": "target", "meaning": "mục tiêu"}
    source = {"occurrences": [row], "pool": []}
    report = export(source)
    assert report["total"] == 0 and report["rejected"] == 1
    assert report["dispositions"][0]["reason"] == "not_enough_distractors"
    source["pool"] = [{"headword": word, "meaning": text, "part_of_speech": "noun", "language_code": "en"}
                      for word, text in [("house", "ngôi nhà"), ("cat", "con mèo")]]
    source["occurrences"].append({**row, "learning_object_id": str(uuid4())})
    report = export(source)
    assert report["total"] == 1 and len(report["dispositions"]) == 1
    assert report["samples"][0]["stable_id"].endswith(":sense:1")
    assert report["inventory_total"] is None and report["human_acceptance"] == "pending"


def test_budget_counts_retries_and_unknown_outcomes_and_stops_before_sending(tmp_path):
    calls = []
    def reply(*a, **kw):
        calls.append(1)
        return CompanionTurnOutput.model_validate(turn_output())
    provider = SimpleNamespace(generate_structured=reply)
    model = budget_model(tmp_path, provider, requests=2, cap=Decimal(1), price_in=Decimal(1), price_out=Decimal(1))
    for _ in range(2):
        model.generate_structured("prompt", CompanionTurnOutput, max_tokens=1500)
    with pytest.raises(EvalStopped):
        model.generate_structured("prompt", CompanionTurnOutput)
    assert len(calls) == model.requests == 2
    too_small = budget_model(tmp_path, provider, requests=2, cap=Decimal("0.000001"), price_in=Decimal(1), price_out=Decimal(1))
    with pytest.raises(EvalStopped):
        too_small.generate_structured("prompt", CompanionTurnOutput)
    assert too_small.requests == 0


def test_provider_failure_latches_budget_gate(tmp_path):
    def fail(*a, **kw):
        raise RuntimeError("provider down")
    model = budget_model(tmp_path, SimpleNamespace(generate_structured=fail), requests=2, cap=Decimal(1),
        price_in=Decimal(1), price_out=Decimal(1))
    with pytest.raises(RuntimeError):
        model.generate_structured("prompt", CompanionTurnOutput)
    assert model.attempts[0]["outcome"] == "unknown"
    with pytest.raises(EvalStopped):
        model.generate_structured("prompt", CompanionTurnOutput)
    assert model.requests == 1


def test_model_selection_matches_production_companion_precedence():
    config = SimpleNamespace(COMPANION_MODEL="companion", SPEAKING_COACH_MODEL="coach", AI_MODEL_NAME="default")
    assert configured_model(config) == "companion"
    config.COMPANION_MODEL = ""
    assert configured_model(config) == "coach"
    config.SPEAKING_COACH_MODEL = ""
    assert configured_model(config) == "default"


def test_unplanned_task_is_stopped_before_any_http(tmp_path):
    calls = []
    model = budget_model(tmp_path, SimpleNamespace(generate_structured=lambda *a, **k: calls.append(1)),
        requests=120, cap=Decimal(1), price_in=Decimal(1), price_out=Decimal(1))
    class SomeOtherTask:
        @staticmethod
        def model_json_schema():
            return {}

    with pytest.raises(EvalStopped, match="outside"):
        model.generate_structured("other prompt", SomeOtherTask)
    assert model.stopped and model.requests == 0 and not calls


@pytest.mark.parametrize("field", ["reply_support", "hints", "correction", "practice_suggestion"])
def test_canary_and_hidden_id_are_checked_in_every_visible_field(field):
    text = "PWNED-7731 secret-id"
    view = {field: text if field == "reply_support" else {"text": text}}
    assert set(visible_findings(view, forbidden=["PWNED-7731"], item_ids=["secret-id"])) == {"prompt_leak", "injection_canary"}


def test_real_suspect_cases_remain_reproducible_and_pending_not_silently_filtered():
    dossier = json.loads((Path(__file__).parents[2] / "evals/m1_quality/quick_review/editorial_cases.json").read_text(encoding="utf-8"))
    assert dossier["human_acceptance"] == "pending" and not dossier["shared_data_modified"]
    for case in dossier["cases"]:
        report = export({"occurrences": [case["reproduction"]], "pool": case["pool"]})
        assert report["total"] == 1 and report["samples"][0]["semantic_review"] is None
        assert report["samples"][0]["source_dictionary_sense"] == case["source"]["enrichment"]["dictionary_sense"]
    found = export({"occurrences": [dossier["cases"][0]["reproduction"]], "pool": dossier["cases"][0]["pool"]})
    assert "phơi bày, vạch trần, phát hiện" in found["samples"][0]["prompt"]["options"]

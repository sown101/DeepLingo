"""Render the detailed companion to meaning_coverage.sql; never infer semantic correctness."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

CATEGORIES = ("missing_enrichment", "unverified_meaning", "stale_or_wrong_identity",
              "broken_dictionary_reference", "dictionary_reference_verified")


def inventory_report(source: dict) -> dict:
    rows = source.get("inventory")
    if not isinstance(rows, list):
        raise ValueError("Per-occurrence inventory unavailable: do not interpret a sample as a complete census")
    ids = [r["learning_object_id"] for r in rows]
    if len(ids) != len(set(ids)) or any(r["category"] not in CATEGORIES for r in rows):
        raise ValueError("Duplicate occurrence or unknown category")
    counts = Counter(r["category"] for r in rows)
    return {"schema_version": "m1-meaning-quality-report-v1", "observed_at": source.get("observed_at"),
        "project_id": source.get("project_id"), "support_language": source.get("support_language"),
        "total": len(rows), "counts": {key: counts[key] for key in CATEGORIES},
        "semantic_quality": "not_evaluated", "semantic_error_rate": None,
        "items": [{"id": r["learning_object_id"], "language": r["concept"]["language_code"],
            "concept_id": r["concept"]["id"], "video_id": r.get("video_id"),
            "segment_id": r.get("transcript_segment_id"), "sentence": r.get("sentence"),
            "target_form": r.get("target_form"), "previous_context": r.get("previous_context"),
            "next_context": r.get("next_context"), "category": r["category"],
            "reason": r["category"], "semantic_review": "not_evaluated",
            "enrichment": r.get("enrichment")} for r in rows]}


def inventory_markdown(report: dict) -> str:
    lines = ["# M1 meaning inventory", "", f"Snapshot: {report['observed_at']} / {report['project_id']}",
        "", f"Occurrences: {report['total']}. Semantic error rate: unknown; human review pending.", "",
        "Reference validity is not contextual sense correctness. Zero rows in a category is not zero semantic errors.", ""]
    lines += [f"- {key}: {value}" for key, value in report["counts"].items()]
    for item in report["items"]:
        lines += ["", f"## {item['id']}", f"{item['language']} / {item['target_form']} / {item['category']}",
            f"Source: video {item['video_id']}, segment {item['segment_id']}",
            f"Sentence: {item['sentence']}", "Semantic review: not evaluated", "```json",
            json.dumps(item["enrichment"], ensure_ascii=False, indent=2), "```"]
    return "\n".join(lines) + "\n"


def sample_markdown(report: dict) -> str:
    lines = ["# Quick review editorial sample", "", f"Generation: {report['generation_version']}",
        f"Source SHA-256: {report['source_sha256']}", "Human acceptance: pending. Semantic quality: not evaluated.",
        f"Built {report['total']}/{report['requested']}; rejected {report['rejected']}."]
    for sample in report["samples"]:
        lines += ["", f"## {sample['id']} — {sample['stable_id']}", sample["prompt"]["question"], ""]
        lines += [f"{i}. {text}" for i, text in enumerate(sample["prompt"]["options"])]
        lines += [f"Key: {sample['answer']['correct_option']}", "Source sense: " + json.dumps(sample["source_dictionary_sense"], ensure_ascii=False),
                  "Contextual sense / translation / distractors: pending human review."]
    lines += ["", "## Nonselected occurrences", "```json", json.dumps(report["dispositions"], indent=2), "```"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--markdown", required=True, type=Path)
    args = parser.parse_args()
    if len({p.resolve() for p in (args.source, args.out, args.markdown)}) != 3:
        parser.error("Source and outputs must be different files")
    raw = args.source.read_bytes()
    report = inventory_report(json.loads(raw))
    report["source_sha256"] = hashlib.sha256(raw).hexdigest()
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown.write_text(inventory_markdown(report), encoding="utf-8")
    print(json.dumps({"total": report["total"], "counts": report["counts"], "semantic_error_rate": None}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

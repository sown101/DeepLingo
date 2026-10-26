"""Build an editorial sample from a read-only shared-content snapshot, without writes or AI.

This exercises the production question builder, not learner eligibility/ownership,
session persistence or assessment. Answers belong in this private review artifact only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from uuid import UUID

from app.modules.learning.domain.quick_review import (
    QUICK_REVIEW_GENERATION_VERSION, VIDEO_OCCURRENCE_SOURCE,
    QuickReviewQuestionUnavailable, build_quick_review_question, pick_meaning_distractors,
)


def export(source: dict, limit: int = 50) -> dict:
    if limit < 1:
        raise ValueError("limit must be positive")
    # Include available Chinese concepts first, then English; no invented translations.
    rows = sorted(source["occurrences"], key=lambda r: (r["concept"]["language_code"] != "zh", r["learning_object_id"]))
    samples, seen, dispositions = [], set(), []
    for row in rows:
        concept = row["concept"]
        sense = row["dictionary_sense"]
        identity = (concept["language_code"], sense["dictionary_entry_id"], sense["sense_id"])
        stable_id = "qr:" + row["learning_object_id"] + ":" + sense["sense_id"]
        if identity in seen:
            dispositions.append({"id": stable_id, "reason": "duplicate_sense", "learning_object_id": row["learning_object_id"]})
            continue
        if len(samples) >= limit:
            dispositions.append({"id": stable_id, "reason": "sample_limit", "learning_object_id": row["learning_object_id"]})
            continue
        pool = [(p["headword"], p["meaning"], p["part_of_speech"]) for p in source["pool"]
                if p["language_code"] == concept["language_code"]]
        try:
            distractors = pick_meaning_distractors(
                correct=row["meaning"], headword=concept["normalized_text"], pool=pool,
                order_seed="editorial:" + concept["id"], part_of_speech=row["part_of_speech"],
            )
            question = build_quick_review_question(
                concept_id=UUID(concept["id"]), language_code=concept["language_code"],
                sentence=row["sentence"], target_form=row["target_form"], correct_meaning=row["meaning"],
                distractors=distractors, example_source_kind=VIDEO_OCCURRENCE_SOURCE,
                seed=UUID(row["learning_object_id"]).int % (2**32),
                learning_object_id=UUID(row["learning_object_id"]),
                transcript_segment_id=UUID(row["transcript_segment_id"]),
            )
        except QuickReviewQuestionUnavailable as exc:
            dispositions.append({"id": stable_id, "reason": str(exc), "learning_object_id": row["learning_object_id"]})
            continue
        seen.add(identity)
        samples.append({"id": f"qr-sample-{len(samples)+1:02d}", "stable_id": stable_id,
                        "language": concept["language_code"], "enrichment_version": row.get("enrichment_version"),
                        "source_dictionary_sense": row["dictionary_sense"],
                        "prompt": question.prompt_payload, "answer": question.expected_response_payload,
                        "semantic_review": None, "ambiguity_review": None})
    return {"purpose": "editorial_sample_not_served_to_learners", "generation_version": QUICK_REVIEW_GENERATION_VERSION,
            "counts": dict(Counter(s["language"] for s in samples)), "total": len(samples),
            "requested": limit, "rejected": sum(d["reason"] not in {"duplicate_sense", "sample_limit"} for d in dispositions),
            "dispositions": dispositions, "eligible_occurrences": len(rows),
            "inventory_total": len(source["inventory"]) if "inventory" in source else None,
            "excluded_from_eligible": [{"learning_object_id": r["learning_object_id"], "reason": r["category"]}
                for r in source.get("inventory", []) if r["category"] != "dictionary_reference_verified"],
            "semantic_quality": "not_evaluated", "human_acceptance": "pending", "samples": samples}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    if len({p.resolve() for p in (args.source, args.out, args.markdown) if p}) != (3 if args.markdown else 2):
        parser.error("Output must not overwrite the source snapshot")
    raw = args.source.read_bytes()
    report = export(json.loads(raw), args.limit)
    report["source_sha256"] = hashlib.sha256(raw).hexdigest()
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        from scripts.content.meaning_quality_report import sample_markdown
        args.markdown.write_text(sample_markdown(report), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("total", "counts", "rejected", "human_acceptance")}))
    return 0 if report["total"] == report["requested"] and set(report["counts"]) == {"en", "zh"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

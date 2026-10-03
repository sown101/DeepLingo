"""Development-only hosted persistence smoke for trusted occurrence spans.

Requires ALLOW_TEST_SEEDING=true and SMOKE_EXPECTED_SUPABASE_PROJECT_REF.
Creates only labeled, disposable rows in the exact guarded project; cleanup is
attempted in finally even if an assertion fails. Never prints credentials.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402


def _guard() -> None:
    if (settings.ENVIRONMENT or "").strip().casefold() not in {"development", "dev", "local", "staging"}:
        raise RuntimeError("Development environment required")
    if os.getenv("ALLOW_TEST_SEEDING", "").strip().casefold() != "true":
        raise RuntimeError("ALLOW_TEST_SEEDING=true required")
    expected = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "").strip()
    actual = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    if not expected or not secrets.compare_digest(expected, actual):
        raise RuntimeError("Supabase project guard mismatch")
    if supabase_service is None:
        raise RuntimeError("Service-role client required")


def _table(name: str):
    return supabase_service.schema("v3").table(name)


def _insert_learning_object(*, concept_id: str, video_id: str, segment_id: str,
                            index: int, evidence: str, start: int, end: int) -> str:
    object_id = str(uuid4())
    _table("learning_objects").insert({
        "id": object_id,
        "concept_id": concept_id,
        "video_id": video_id,
        "transcript_segment_id": segment_id,
        "occurrence_index": index,
        "evidence_text": evidence,
        "start_codepoint": start,
        "end_codepoint": end,
        "start_ms": 1000,
        "end_ms": 4000,
        "difficulty_score": 0.2,
        "learning_value_score": 1,
        "ai_confidence": 1,
        "extraction_status": "verified",
        "source": "manual",
        "supported_activity_types": ["translation"],
        "raw_ai_diagnostics": {"fixture": "DEV_SMOKE_6A4"},
    }).execute()
    return object_id


def main() -> int:
    _guard()
    suffix = uuid4().hex[:12]
    video_id, transcript_id = str(uuid4()), str(uuid4())
    segment_ids = [str(uuid4()), str(uuid4())]
    concept_ids = [str(uuid4()) for _ in range(3)]
    result = {"status": "failed", "repeated": False, "polysemy": False,
              "invalid_insert_rejected": False, "text_mutation_rejected": False,
              "cleanup_completed": False}
    try:
        _table("videos").insert({
            "id": video_id, "source": "manual", "external_video_id": f"DEV_SMOKE_6A4_{suffix}",
            "original_language_code": "en", "title": "DEV_SMOKE_6A4 occurrence spans",
            "duration_ms": 60000, "processing_status": "learning_objects_ready",
            "metadata": {"fixture": "DEV_SMOKE_6A4"},
        }).execute()
        _table("video_transcripts").insert({
            "id": transcript_id, "video_id": video_id, "language_code": "en",
            "source": "manual", "is_original": True,
            "provider_metadata": {"fixture": "DEV_SMOKE_6A4"},
        }).execute()
        for sequence, (segment_id, source_text) in enumerate(zip(segment_ids, [
            "I put it off, then put it off again.", "The bank is beside the bank.",
        ], strict=True), start=1):
            _table("transcript_segments").insert({
                "id": segment_id, "transcript_id": transcript_id,
                "sequence_number": sequence, "start_ms": sequence * 1000,
                "end_ms": sequence * 1000 + 900, "text": source_text,
            }).execute()
        for concept_id, normalized, sense_key, concept_type in [
            (concept_ids[0], "put something off", "delay", "phrasal_verb"),
            (concept_ids[1], "bank", "financial institution", "vocabulary"),
            (concept_ids[2], "bank", "river edge", "vocabulary"),
        ]:
            _table("concepts").insert({
                "id": concept_id, "language_code": "en", "type": concept_type,
                "canonical_text": normalized, "normalized_text": normalized,
                "sense_key": sense_key, "difficulty_level": "A2",
                "difficulty_score": 0.2, "metadata": {"fixture": "DEV_SMOKE_6A4"},
            }).execute()
        for concept_id, segment_id, index, evidence, start, end in [
            (concept_ids[0], segment_ids[0], 1, "put it off", 2, 12),
            (concept_ids[0], segment_ids[0], 2, "put it off", 19, 29),
            (concept_ids[1], segment_ids[1], 1, "bank", 4, 8),
            (concept_ids[2], segment_ids[1], 1, "bank", 23, 27),
        ]:
            _insert_learning_object(
                concept_id=concept_id, video_id=video_id, segment_id=segment_id,
                index=index, evidence=evidence, start=start, end=end,
            )
        rows = (_table("learning_objects")
                .select("id,concept_id,transcript_segment_id,start_codepoint,end_codepoint,evidence_text")
                .eq("video_id", video_id).execute().data or [])
        repeated = [row for row in rows if row["concept_id"] == concept_ids[0]]
        banks = [row for row in rows if row["evidence_text"] == "bank"]
        result["repeated"] = (
            len(repeated) == 2 and len({row["id"] for row in repeated}) == 2
            and {(row["start_codepoint"], row["end_codepoint"]) for row in repeated}
            == {(2, 12), (19, 29)}
        )
        result["polysemy"] = (len(banks) == 2
                               and {row["concept_id"] for row in banks}
                               == set(concept_ids[1:]))
        try:
            _insert_learning_object(
                concept_id=concept_ids[0], video_id=video_id, segment_id=segment_ids[0],
                index=3, evidence="put it off", start=0, end=10,
            )
        except Exception:
            result["invalid_insert_rejected"] = True
        try:
            _table("transcript_segments").update({"text": "Changed text"}).eq("id", segment_ids[0]).execute()
        except Exception:
            result["text_mutation_rejected"] = True
        if all(result[key] for key in (
            "repeated", "polysemy", "invalid_insert_rejected", "text_mutation_rejected",
        )):
            result["status"] = "passed"
    finally:
        try:
            _table("learning_objects").delete().eq("video_id", video_id).execute()
            _table("concepts").delete().in_("id", concept_ids).execute()
            _table("videos").delete().eq("id", video_id).execute()
            result["cleanup_completed"] = True
        finally:
            print("SMOKE_RESULT " + json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "passed" and result["cleanup_completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

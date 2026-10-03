"""Bounded fixture lifecycle for the 5L-3 authenticated Android smoke.

The runtime state file contains temporary credentials and must live outside the
repository (normally under ``%TEMP%``). Commands print summaries only; they
never print credentials, JWTs, email addresses, or persistent identifiers.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from app.domain.services.occurrence_spans import resolve_occurrence_span  # noqa: E402


MODES = (
    "concept_to_meaning",
    "text_to_meaning",
    "production_prompt",
    "audio_to_text",
    "meaning_to_concept",
)


def _guard() -> None:
    if settings.ENVIRONMENT != "development":
        raise RuntimeError("5L-3 fixtures require ENVIRONMENT=development")
    if os.getenv("ALLOW_TEST_SEEDING", "").strip().casefold() != "true":
        raise RuntimeError("Set ALLOW_TEST_SEEDING=true")
    project_ref = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    expected = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "").strip()
    if not expected or not secrets.compare_digest(project_ref, expected):
        raise RuntimeError("Configured Supabase project does not match the explicit smoke target")
    if supabase_service is None or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Supabase service client is unavailable")


def _table(name: str):
    return supabase_service.schema("v3").table(name)


def _rows(query) -> list[dict]:
    return query.execute().data or []


def _headers() -> dict[str, str]:
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def _read_state(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_state(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def setup(path: Path) -> dict:
    suffix = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)
    # Keep credentials ADB-keyboard-safe while retaining an unmistakable
    # development-only display label in Auth metadata.
    email = f"devandroid{suffix}@example.invalid"
    password = secrets.token_hex(16)
    with httpx.Client(timeout=30) as client:
        response = client.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users",
            headers=_headers(),
            json={
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"display_name": f"DEV_E2E_ANDROID_{suffix}"},
            },
        )
    if response.status_code not in {200, 201}:
        raise RuntimeError(f"Temporary Auth user creation failed ({response.status_code})")
    state = {
        "suffix": suffix,
        "user_id": response.json()["id"],
        "email": email,
        "password": password,
        "fixture": {},
    }
    _write_state(path, state)
    return {"status": "created", "label": "DEV_E2E_ANDROID", "credentials_printed": False}


def _id_block() -> list[str]:
    # Sequential UUIDs make equal-score review selection deterministic.
    start = uuid4().int & ~0xFF
    return [str(UUID(int=start + offset)) for offset in range(1, 32)]


def _remove_partial_content(suffix: str) -> None:
    """Remove only content bearing this smoke run's unique marker."""
    concepts = _rows(
        _table("concepts")
        .select("id")
        .like("normalized_text", f"dev e2e android {suffix} %")
    )
    for concept in concepts:
        _table("concepts").delete().eq("id", concept["id"]).execute()
    videos = _rows(
        _table("videos")
        .select("id")
        .eq("title", f"DEV_E2E_ANDROID_{suffix}")
    )
    for video in videos:
        _table("videos").delete().eq("id", video["id"]).execute()


def seed(path: Path) -> dict:
    state = _read_state(path)
    user_id = state["user_id"]
    profile = _rows(_table("profiles").select("id").eq("id", user_id).limit(1))
    preference = _rows(
        _table("user_language_preferences")
        .select("language_code,support_language_code")
        .eq("user_id", user_id)
        .eq("language_code", "en")
        .limit(1)
    )
    if not profile or preference != [{"language_code": "en", "support_language_code": "vi"}]:
        raise RuntimeError("Real onboarding profile is not complete for en/vi")

    _remove_partial_content(state["suffix"])

    ids = _id_block()
    video_id, transcript_id = ids[0], ids[1]
    _table("videos").insert(
        {
            "id": video_id,
            "source": "youtube",
            "external_video_id": "jNQXAC9IVRw",
            "original_language_code": "en",
            "title": f"DEV_E2E_ANDROID_{state['suffix']}",
            "duration_ms": 19000,
            "processing_status": "learning_objects_ready",
            "metadata": {"fixture": "DEV_E2E_ANDROID", "suffix": state["suffix"]},
        }
    ).execute()
    _table("video_transcripts").insert(
        {
            "id": transcript_id,
            "video_id": video_id,
            "language_code": "en",
            "source": "manual",
            "is_original": True,
            "provider_metadata": {"fixture": "DEV_E2E_ANDROID"},
        }
    ).execute()

    specs = (
        ("concept_to_meaning", "phrasal_verb", "look forward to", "looking forward to", "I am looking forward to the weekend.", "mong chờ điều gì đó", "Tôi đang mong chờ cuối tuần."),
        ("text_to_meaning", "phrasal_verb", "put something off", "putting it off", "I kept putting it off.", "trì hoãn việc gì đó", "Tôi cứ trì hoãn việc đó."),
        ("production_prompt", "phrasal_verb", "carry something out", "carried the plan out", "They carried the plan out.", "thực hiện điều gì đó", "Họ đã thực hiện kế hoạch."),
        ("audio_to_text", "expression", "in front of", "in front of", "All right, so here we are in front of the elephants.", "ở phía trước", "Được rồi, chúng ta đang ở trước những con voi."),
        ("meaning_to_concept", "vocabulary", "putting", "putting", "I kept putting it off.", "đang trì hoãn", "Tôi cứ trì hoãn việc đó."),
    )
    fixture_rows = []
    now = datetime.now(UTC)
    for index, spec in enumerate(specs):
        mode, concept_type, canonical, evidence, source_text, meaning, translation = spec
        concept_id = ids[2 + index * 4]
        segment_id = ids[3 + index * 4]
        learning_object_id = ids[4 + index * 4]
        review_state_id = ids[5 + index * 4]
        start_ms = 1000 if mode == "audio_to_text" else 5000 + index * 2000
        end_ms = 5000 if mode == "audio_to_text" else start_ms + 1500
        _table("transcript_segments").insert(
            {
                "id": segment_id,
                "transcript_id": transcript_id,
                "sequence_number": index + 1,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text": source_text,
            }
        ).execute()
        _table("segment_translations").insert(
            {
                "transcript_segment_id": segment_id,
                "language_code": "vi",
                "text": translation,
                "source": "manual",
                "confidence": 1,
                "provider_metadata": {"fixture": "DEV_E2E_ANDROID"},
            }
        ).execute()
        _table("concepts").insert(
            {
                "id": concept_id,
                "language_code": "en",
                "type": concept_type,
                "canonical_text": canonical,
                "normalized_text": f"dev e2e android {state['suffix']} {index}",
                "sense_key": meaning.casefold(),
                "difficulty_level": "A2",
                "difficulty_score": 0.2,
                "metadata": {"fixture": "DEV_E2E_ANDROID", "mode": mode},
            }
        ).execute()
        start_codepoint, end_codepoint = resolve_occurrence_span(source_text, evidence)
        _table("learning_objects").insert(
            {
                "id": learning_object_id,
                "concept_id": concept_id,
                "video_id": video_id,
                "transcript_segment_id": segment_id,
                "occurrence_index": 1,
                "evidence_text": evidence,
                "start_codepoint": start_codepoint,
                "end_codepoint": end_codepoint,
                "previous_context": "DEV_E2E_ANDROID previous context.",
                "next_context": "DEV_E2E_ANDROID next context.",
                "start_ms": start_ms,
                "end_ms": end_ms,
                "difficulty_score": 0.2,
                "learning_value_score": 1,
                "ai_confidence": 1,
                "extraction_status": "verified",
                "source": "manual",
                "supported_activity_types": [],
                "raw_ai_diagnostics": {
                    "fixture": "DEV_E2E_ANDROID",
                    "enrichment": {
                        "source_language_code": "en",
                        "target_language_code": "vi",
                        "contextual_meaning": meaning,
                        "translation": translation,
                    },
                },
            }
        ).execute()
        _table("concept_mastery").insert(
            {
                "user_id": user_id,
                "concept_id": concept_id,
                "recognition": 0,
                "comprehension": 0,
                "listening": 0,
                "recall": 0,
                "production": 0,
                "speaking": 0,
                "overall": 0,
                "confidence": 0,
                "state": "unknown",
                "sample_count": 0,
                "version": 0,
            }
        ).execute()
        _table("review_states").insert(
            {
                "id": review_state_id,
                "user_id": user_id,
                "concept_id": concept_id,
                "review_mode": mode,
                "stability": 0,
                "difficulty": 0,
                "elapsed_days": 0,
                "scheduled_days": 0,
                "reps": 0,
                "lapses": 0,
                "fsrs_state": "new",
                "due_at": (now - timedelta(minutes=5)).isoformat(),
                "version": 0,
            }
        ).execute()
        fixture_rows.append(
            {"mode": mode, "concept_id": concept_id, "review_state_id": review_state_id}
        )
    state["fixture"] = {
        "video_id": video_id,
        "transcript_id": transcript_id,
        "rows": fixture_rows,
    }
    _write_state(path, state)
    return {"status": "seeded", "modes": list(MODES), "profile_verified": True}


def snapshot(path: Path) -> dict:
    state = _read_state(path)
    user_id = state["user_id"]
    rows = state.get("fixture", {}).get("rows", [])
    concept_ids = [row["concept_id"] for row in rows]
    review_ids = [row["review_state_id"] for row in rows]
    attempts = _rows(_table("attempts").select("id,status").eq("user_id", user_id))
    attempt_ids = [row["id"] for row in attempts]
    assessments = []
    if attempt_ids:
        assessments = _rows(_table("assessments").select("id,attempt_id,assessor_type,overall_score").in_("attempt_id", attempt_ids))
    mastery = []
    if concept_ids:
        mastery = _rows(_table("concept_mastery").select("concept_id,recognition,recall,listening,comprehension,production,sample_count,version").eq("user_id", user_id).in_("concept_id", concept_ids))
    reviews = []
    events = []
    if review_ids:
        reviews = _rows(_table("review_states").select("id,review_mode,fsrs_state,reps,lapses,due_at,last_reviewed_at,version").eq("user_id", user_id).in_("id", review_ids))
        events = _rows(_table("review_events").select("review_state_id,review_mode,rating,assessment_id").in_("review_state_id", review_ids))
    skills = _rows(_table("learner_skill_states").select("skill,score,confidence,sample_count,version").eq("user_id", user_id).eq("language_code", "en"))
    applications = _rows(_table("assessment_applications").select("id,status,assessment_id,attempt_id").eq("user_id", user_id))
    sessions = _rows(_table("learning_sessions").select("id,status").eq("user_id", user_id).eq("type", "review"))
    materializations = _rows(
        _table("review_materializations")
        .select("activity_type,status,metadata")
        .eq("user_id", user_id)
        .order("created_at")
    )
    return {
        "attempts": len(attempts),
        "assessments": len(assessments),
        "assessment_applications": len(applications),
        "review_events": len(events),
        "sessions": [row["status"] for row in sessions],
        "materializations": [
            {
                "activity_type": row["activity_type"],
                "status": row["status"],
                "last_failure_reason": (row.get("metadata") or {}).get("last_failure_reason"),
            }
            for row in materializations
        ],
        "mastery": sorted([{k: v for k, v in row.items() if k != "concept_id"} for row in mastery], key=lambda row: str(row)),
        "skills": sorted(skills, key=lambda row: row["skill"]),
        "review_states": sorted([{k: v for k, v in row.items() if k != "id"} for row in reviews], key=lambda row: row["review_mode"]),
        "event_modes": sorted(row["review_mode"] for row in events),
        "event_assessment_links": sum(bool(row.get("assessment_id")) for row in events),
    }


def diagnose_generation(path: Path) -> dict:
    """Generate and validate one failed AI activity without persisting its answer."""
    from app.api.routers.v3_learner import get_activity_generation_service
    from app.domain.models.auth import CurrentUser
    from app.domain.services.activity_validation import ActivityValidationService

    state = _read_state(path)
    materializations = _rows(
        _table("review_materializations")
        .select("session_activity_id,activity_type,status")
        .eq("user_id", state["user_id"])
        .eq("status", "failed")
        .order("created_at")
        .limit(1)
    )
    if not materializations:
        raise RuntimeError("No failed review materialization is available to diagnose")
    materialization = materializations[0]
    generation_service = get_activity_generation_service()
    current_user = CurrentUser(id=state["user_id"])
    result = generation_service.generate(
        current_user,
        UUID(materialization["session_activity_id"]),
    )
    if result.generated_activity is None:
        return {
            "status": result.status,
            "activity_type": materialization["activity_type"],
            "generated": False,
            "messages": result.messages,
        }
    validation = ActivityValidationService(
        generation_service=generation_service,
    ).validate(
        current_user,
        UUID(materialization["session_activity_id"]),
        result.generated_activity,
    )
    return {
        "status": validation.status.value,
        "activity_type": materialization["activity_type"],
        "generated": True,
        "checks": validation.checks.model_dump(mode="json"),
        "reasons": validation.reasons,
        "answer_exposed": False,
    }


def cleanup(path: Path) -> dict:
    if not path.exists():
        return {"status": "already_clean"}
    state = _read_state(path)
    user_id = state["user_id"]
    fixture = state.get("fixture", {})
    errors: list[str] = []
    for table_name in ("assessment_applications", "review_materializations"):
        try:
            _table(table_name).delete().eq("user_id", user_id).execute()
        except Exception as exc:
            errors.append(f"{table_name}:{type(exc).__name__}")
    try:
        attempts = _rows(_table("attempts").select("id").eq("user_id", user_id))
        for attempt in attempts:
            _table("assessments").delete().eq("attempt_id", attempt["id"]).execute()
        _table("attempts").delete().eq("user_id", user_id).execute()
    except Exception as exc:
        errors.append(f"attempts:{type(exc).__name__}")
    for row in fixture.get("rows", []):
        try:
            _table("review_events").delete().eq("review_state_id", row["review_state_id"]).execute()
        except Exception as exc:
            errors.append(f"review_events:{type(exc).__name__}")
    try:
        sessions = _rows(_table("learning_sessions").select("id").eq("user_id", user_id))
        for session in sessions:
            _table("session_activities").delete().eq("session_id", session["id"]).execute()
        _table("learning_sessions").delete().eq("user_id", user_id).execute()
    except Exception as exc:
        errors.append(f"sessions:{type(exc).__name__}")
    for table_name in ("review_states", "concept_mastery", "learner_skill_states", "user_language_preferences"):
        try:
            _table(table_name).delete().eq("user_id", user_id).execute()
        except Exception as exc:
            errors.append(f"{table_name}:{type(exc).__name__}")
    try:
        _table("profiles").delete().eq("id", user_id).execute()
    except Exception as exc:
        errors.append(f"profiles:{type(exc).__name__}")
    for row in fixture.get("rows", []):
        try:
            _table("concepts").delete().eq("id", row["concept_id"]).execute()
        except Exception as exc:
            errors.append(f"concepts:{type(exc).__name__}")
    if fixture.get("video_id"):
        try:
            _table("videos").delete().eq("id", fixture["video_id"]).execute()
        except Exception as exc:
            errors.append(f"videos:{type(exc).__name__}")
    try:
        _remove_partial_content(state["suffix"])
    except Exception as exc:
        errors.append(f"partial_content:{type(exc).__name__}")
    with httpx.Client(timeout=30) as client:
        response = client.delete(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers=_headers(),
        )
    if response.status_code not in {200, 204, 404}:
        errors.append(f"auth:HTTP{response.status_code}")
    if not errors:
        path.unlink(missing_ok=True)
    return {"status": "clean" if not errors else "cleanup_failed", "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=("setup", "seed", "snapshot", "diagnose-generation", "cleanup"),
    )
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    _guard()
    result = {
        "setup": setup,
        "seed": seed,
        "snapshot": snapshot,
        "diagnose-generation": diagnose_generation,
        "cleanup": cleanup,
    }[args.command](args.state)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("status") not in {"cleanup_failed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

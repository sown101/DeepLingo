"""Guarded development-only Concept API/Android fixture lifecycle.

Commands: smoke (prepare, verify, cleanup), prepare, verify, cleanup.
Prepare writes temporary learner-only credentials to the given state path for
an Android smoke; cleanup removes all exact fixture IDs and the state file.
Never print credentials, JWTs, or service-role keys.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from app.main import app  # noqa: E402

API_PREFIX = f"{settings.API_V1_STR}/v3"


def _guard() -> None:
    if (settings.ENVIRONMENT or "").strip().casefold() not in {"development", "dev", "local", "staging"}:
        raise RuntimeError("Development environment required")
    if os.getenv("ALLOW_TEST_SEEDING", "").strip().casefold() != "true":
        raise RuntimeError("ALLOW_TEST_SEEDING=true required")
    expected = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "").strip()
    actual = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    if not expected or not secrets.compare_digest(expected, actual):
        raise RuntimeError("Supabase project guard mismatch")
    if supabase_service is None or not settings.SUPABASE_SERVICE_ROLE_KEY or not settings.SUPABASE_KEY:
        raise RuntimeError("Development Supabase clients are not configured")


def _table(name):
    return supabase_service.schema("v3").table(name)


def _service_headers():
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def _auth_user(client: httpx.Client, suffix: str, role: str) -> dict:
    email = f"deeplingo.concept.{role}.{suffix}@example.invalid"
    password = secrets.token_hex(16)
    response = client.post(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users",
        headers=_service_headers(),
        json={"email": email, "password": password, "email_confirm": True,
              "user_metadata": {"display_name": f"DEV_SMOKE_6A5_{role}_{suffix}"}},
    )
    if response.status_code not in {200, 201}:
        raise RuntimeError(f"Temporary Auth user creation failed ({response.status_code})")
    return {"id": response.json()["id"], "email": email, "password": password}


def _token(client: httpx.Client, user: dict) -> str:
    response = client.post(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": settings.SUPABASE_KEY},
        json={"email": user["email"], "password": user["password"]},
    )
    if response.status_code != 200:
        raise RuntimeError(f"Temporary Auth sign-in failed ({response.status_code})")
    return response.json()["access_token"]


def _require(response, expected: int = 200):
    if response.status_code != expected:
        raise RuntimeError(f"Concept smoke API response {response.status_code}, expected {expected}")
    return response.json()


def _concept(state: dict, *, normalized: str, sense_key: str, concept_type: str) -> str:
    concept_id = str(uuid4())
    _table("concepts").insert({
        "id": concept_id, "language_code": "en", "type": concept_type,
        "canonical_text": normalized, "normalized_text": normalized,
        "sense_key": sense_key,
        "metadata": {"fixture": "DEV_SMOKE_6A5", "suffix": state["suffix"]},
    }).execute()
    state["concept_ids"].append(concept_id)
    return concept_id


def _learning_object(state: dict, *, concept_id: str, video_id: str, segment: dict,
                     evidence: str, start: int, index: int, meaning: str) -> str:
    object_id = str(uuid4())
    source_text = segment["text"]
    end = start + len(evidence)
    if source_text[start:end] != evidence:
        raise RuntimeError("Fixture occurrence does not match trusted source")
    sense = (_table("concepts").select("sense_key").eq("id", concept_id).limit(1).execute().data or [])[0]["sense_key"]
    _table("learning_objects").insert({
        "id": object_id, "concept_id": concept_id, "video_id": video_id,
        "transcript_segment_id": segment["id"], "occurrence_index": index,
        "evidence_text": evidence, "start_codepoint": start, "end_codepoint": end,
        "start_ms": segment["start_ms"], "end_ms": segment["end_ms"],
        "difficulty_score": 0.2, "learning_value_score": 1,
        "ai_confidence": 1, "extraction_status": "verified", "source": "manual",
        "supported_activity_types": ["translation"],
        "raw_ai_diagnostics": {
            "fixture": "DEV_SMOKE_6A5",
            "enrichment": {
                "concept_id": concept_id, "concept_sense_key": sense,
                "source_language_code": "en", "target_language_code": "vi",
                "contextual_meaning": meaning,
                "explanation": "Development-only contextual explanation for this selected occurrence.",
                "provider": "manual_fixture", "model": "none", "rubric": "hidden fixture marker",
            },
        },
    }).execute()
    state["learning_object_ids"].append(object_id)
    return object_id


def _video(state: dict, *, source: str, external_id: str, title: str, segments: list[dict]) -> tuple[str, list[dict]]:
    video_id, transcript_id = str(uuid4()), str(uuid4())
    _table("videos").insert({
        "id": video_id, "source": source, "external_video_id": external_id,
        "original_language_code": "en", "title": title,
        "duration_ms": 19000, "processing_status": "learning_objects_ready",
        "metadata": {"fixture": "DEV_SMOKE_6A5", "suffix": state["suffix"]},
    }).execute()
    state["video_ids"].append(video_id)
    _table("video_transcripts").insert({
        "id": transcript_id, "video_id": video_id, "language_code": "en",
        "source": "manual", "is_original": True,
        "provider_metadata": {"fixture": "DEV_SMOKE_6A5"},
    }).execute()
    copies = []
    for index, segment in enumerate(segments, start=1):
        row = {
            "id": str(uuid4()), "transcript_id": transcript_id,
            "sequence_number": index, "start_ms": segment["start_ms"],
            "end_ms": segment["end_ms"], "text": segment["text"],
        }
        _table("transcript_segments").insert(row).execute()
        copies.append(row)
    association = _table("learner_videos").insert({
        "user_id": state["owner"]["id"], "video_id": video_id,
    }).execute().data[0]
    state["library_item_ids"].append(association["id"])
    return video_id, copies


def prepare(state: dict) -> None:
    with httpx.Client(timeout=30) as auth_client:
        state["owner"] = _auth_user(auth_client, state["suffix"], "owner")
        state["other"] = _auth_user(auth_client, state["suffix"], "other")
        token = _token(auth_client, state["owner"])
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as api:
        _require(api.post(f"{API_PREFIX}/learner/me/initialize", headers=headers,
                          json={"language_codes": ["en"], "create_profile": True}))
        _require(api.put(f"{API_PREFIX}/learner/me/language-profile", headers=headers,
                         json={"learning_language": "en", "support_language": "vi"}))
    # Copy the already persisted, real YouTube transcript text; never invent
    # a transcript for a public video to make the Android proof appear real.
    original = (_table("videos").select("id,external_video_id")
                .eq("source", "youtube").eq("external_video_id", "jNQXAC9IVRw")
                .neq("title", f"DEV_SMOKE_6A5_{state['suffix']}").limit(1).execute().data or [])
    if not original:
        raise RuntimeError("Trusted development YouTube source is unavailable")
    tracks = (_table("video_transcripts").select("id").eq("video_id", original[0]["id"])
              .eq("is_original", True).limit(1).execute().data or [])
    if not tracks:
        raise RuntimeError("Trusted development YouTube transcript is unavailable")
    original_segments = (_table("transcript_segments").select("id,text,start_ms,end_ms")
                         .eq("transcript_id", tracks[0]["id"])
                         .order("sequence_number").execute().data or [])
    if len(original_segments) < 2 or original_segments[0]["text"].count("elephants") != 1:
        raise RuntimeError("Expected unique trusted YouTube occurrence is unavailable")
    if original_segments[1]["text"].count("really") < 2:
        raise RuntimeError("Expected repeated trusted YouTube occurrence is unavailable")
    real_video, real_segments = original[0]["id"], original_segments
    association = _table("learner_videos").insert({
        "user_id": state["owner"]["id"], "video_id": real_video,
    }).execute().data[0]
    state["library_item_ids"].append(association["id"])
    animal = _concept(state, normalized="elephant", sense_key="large trunked animal", concept_type="vocabulary")
    intensifier = _concept(state, normalized="really", sense_key="intensifier", concept_type="vocabulary")
    source = real_segments[0]["text"]
    state["android_object_id"] = _learning_object(
        state, concept_id=animal, video_id=real_video, segment=real_segments[0],
        evidence="elephants", start=source.index("elephants"), index=1,
        meaning="những con voi trong cảnh này",
    )
    source = real_segments[1]["text"]
    starts = [offset for offset in range(len(source)) if source.startswith("really", offset)]
    for index, start in enumerate(starts[:2], start=1):
        _learning_object(state, concept_id=intensifier, video_id=real_video,
                         segment=real_segments[1], evidence="really", start=start,
                         index=index, meaning="nhấn mạnh mức độ")

    manual_video, manual_segments = _video(
        state, source="manual", external_id=f"DEV_SMOKE_6A5_{state['suffix']}",
        title=f"DEV_SMOKE_6A5_POLYSEMY_{state['suffix']}",
        segments=[{"text": "The bank is beside the bank.", "start_ms": 0, "end_ms": 4000}],
    )
    finance = _concept(state, normalized="bank", sense_key="financial institution", concept_type="vocabulary")
    river = _concept(state, normalized="bank", sense_key="river edge", concept_type="vocabulary")
    state["finance_id"] = _learning_object(
        state, concept_id=finance, video_id=manual_video, segment=manual_segments[0],
        evidence="bank", start=4, index=1, meaning="tổ chức tài chính",
    )
    state["river_id"] = _learning_object(
        state, concept_id=river, video_id=manual_video, segment=manual_segments[0],
        evidence="bank", start=23, index=1, meaning="bờ sông",
    )


def verify(state: dict) -> dict:
    with httpx.Client(timeout=30) as auth_client:
        owner_token = _token(auth_client, state["owner"])
        other_token = _token(auth_client, state["other"])
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    real_item, manual_item = state["library_item_ids"]
    path = lambda item, lo: f"{API_PREFIX}/learner/me/library/videos/{item}/learning-objects/{lo}/concept"
    with TestClient(app) as api:
        playback_response = api.get(
            f"{API_PREFIX}/learner/me/library/videos/{real_item}/playback", headers=owner_headers)
        if playback_response.status_code != 200:
            detail = playback_response.json().get("detail", {})
            raise RuntimeError(f"Real-video playback contract failed ({playback_response.status_code}, "
                               f"{detail.get('code') if isinstance(detail, dict) else 'unknown'})")
        real = _require(api.get(path(real_item, state["android_object_id"]), headers=owner_headers))
        finance = _require(api.get(path(manual_item, state["finance_id"]), headers=owner_headers))
        river = _require(api.get(path(manual_item, state["river_id"]), headers=owner_headers))
        _require(api.get(path(real_item, state["android_object_id"]), headers=other_headers), 404)
        _require(api.get(path(real_item, uuid4()), headers=owner_headers), 404)
        transcript = _require(api.get(
            f"{API_PREFIX}/learner/me/library/videos/{real_item}/transcript", headers=owner_headers))
    local_base = os.getenv("SMOKE_LOCAL_API_BASE_URL", "").rstrip("/")
    if local_base:
        with httpx.Client(timeout=15) as local_client:
            response = local_client.get(
                f"{local_base}/learner/me/library/videos/{real_item}/playback",
                headers=owner_headers,
            )
        if response.status_code != 200:
            detail = response.json().get("detail", {})
            raise RuntimeError(f"Loopback playback failed ({response.status_code}, "
                               f"{detail.get('code') if isinstance(detail, dict) else 'unknown'})")
    if real["occurrence_text"] != "elephants" or real["contextual_meaning"] != "những con voi trong cảnh này":
        raise RuntimeError("Real-video occurrence did not resolve exact contextual meaning")
    if finance["contextual_meaning"] != "tổ chức tài chính" or river["contextual_meaning"] != "bờ sông":
        raise RuntimeError("Hosted polysemy did not resolve distinct meanings")
    if finance["learning_object_id"] == river["learning_object_id"]:
        raise RuntimeError("Polysemy collapsed distinct LearningObjects")
    hidden = {"concept_id", "sense_key", "raw_ai_diagnostics", "rubric", "provider", "model", "confidence"}
    if hidden & set(real) or hidden & set(finance) or hidden & set(river):
        raise RuntimeError("Internal authority leaked into Concept response")
    if not any(item["learning_object_id"] == state["android_object_id"]
               for segment in transcript["segments"] for item in segment["learning_objects"]):
        raise RuntimeError("Trusted occurrence was not exposed in learner transcript")
    return {"status": "passed", "real_video_occurrence": True,
            "polysemy": True, "cross_user_404": True, "missing_404": True,
            "authority_leak": False}


def cleanup(state: dict) -> bool:
    errors = []
    for object_id in state.get("learning_object_ids", []):
        try:
            _table("learning_objects").delete().eq("id", object_id).execute()
        except Exception as exc:
            errors.append(f"learning_objects:{type(exc).__name__}")
    for item_id in state.get("library_item_ids", []):
        try:
            _table("learner_videos").delete().eq("id", item_id).execute()
        except Exception as exc:
            errors.append(f"learner_videos:{type(exc).__name__}")
    for concept_id in state.get("concept_ids", []):
        try:
            _table("concepts").delete().eq("id", concept_id).execute()
        except Exception as exc:
            errors.append(f"concepts:{type(exc).__name__}")
    for video_id in state.get("video_ids", []):
        try:
            _table("videos").delete().eq("id", video_id).execute()
        except Exception as exc:
            errors.append(f"videos:{type(exc).__name__}")
    for role in ("owner", "other"):
        user = state.get(role)
        if user is None:
            continue
        for table in ("learner_skill_states", "user_language_preferences", "profiles"):
            try:
                _table(table).delete().eq("user_id" if table != "profiles" else "id", user["id"]).execute()
            except Exception as exc:
                errors.append(f"{table}:{type(exc).__name__}")
        try:
            with httpx.Client(timeout=30) as auth_client:
                response = auth_client.delete(
                    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user['id']}",
                    headers=_service_headers(),
                )
            if response.status_code not in {200, 204, 404}:
                errors.append(f"auth:HTTP{response.status_code}")
        except Exception as exc:
            errors.append(f"auth:{type(exc).__name__}")
    return not errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("smoke", "prepare", "verify", "cleanup"))
    parser.add_argument("--state", type=Path)
    args = parser.parse_args()
    _guard()
    if args.mode in {"verify", "cleanup"}:
        if args.state is None or not args.state.is_file():
            raise RuntimeError("Existing exact state path required")
        state = json.loads(args.state.read_text(encoding="utf-8"))
        if state.get("fixture") != "DEV_SMOKE_6A5":
            raise RuntimeError("Refusing unknown fixture state")
        if args.mode == "verify":
            print("SMOKE_RESULT " + json.dumps(verify(state), sort_keys=True))
            return 0
        completed = cleanup(state)
        if completed:
            args.state.unlink()
            defines = args.state.with_suffix(".defines.json")
            if defines.is_file():
                defines.unlink()
        print("SMOKE_RESULT " + json.dumps({"cleanup_completed": completed}, sort_keys=True))
        return 0 if completed else 1

    state = {"fixture": "DEV_SMOKE_6A5", "suffix": uuid4().hex[:12],
             "video_ids": [], "concept_ids": [], "learning_object_ids": [], "library_item_ids": []}
    prepared = False
    result = {"status": "failed"}
    try:
        prepare(state)
        result = verify(state)
        if args.mode == "prepare":
            if args.state is None or args.state.exists() or args.state.with_suffix(".defines.json").exists():
                raise RuntimeError("Fresh exact state path required for Android fixture")
            defines = args.state.with_suffix(".defines.json")
            try:
                args.state.write_text(json.dumps(state), encoding="utf-8")
                defines.write_text(json.dumps({
                    "DEEPLINGO_API_BASE_URL": os.getenv(
                        "SMOKE_ANDROID_API_BASE_URL", "http://10.0.2.2:8000/api/v1/v3"),
                    "SUPABASE_URL": settings.SUPABASE_URL,
                    "SUPABASE_PUBLISHABLE_KEY": settings.SUPABASE_KEY,
                    "SMOKE_EMAIL": state["owner"]["email"],
                    "SMOKE_PASSWORD": state["owner"]["password"],
                    "SMOKE_LIBRARY_ITEM": state["library_item_ids"][0],
                    "SMOKE_LEARNING_OBJECT": state["android_object_id"],
                }), encoding="utf-8")
            except Exception:
                for path in (args.state, defines):
                    if path.is_file():
                        path.unlink()
                raise
            prepared = True
            print("SMOKE_RESULT " + json.dumps({**result, "status": "prepared", "cleanup_completed": False},
                                               sort_keys=True))
            return 0
        prepared = True
        return 0
    finally:
        if args.mode == "smoke" or not prepared:
            completed = cleanup(state)
            print("SMOKE_RESULT " + json.dumps({**result,
                "status": "passed" if prepared and completed else "failed",
                "cleanup_completed": completed}, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())

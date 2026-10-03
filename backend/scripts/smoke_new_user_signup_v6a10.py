"""Guarded, two-stage real Android signup for the 6A-10 product audit.

The state file is in the OS temp directory and contains credentials. This
script prints only a path and status, never credentials, tokens, or email.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = ROOT.parent / "deeplingo_app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.api.routers.v3_learner import get_activity_generation_service  # noqa: E402
from app.domain.models.auth import CurrentUser  # noqa: E402
from app.services.ai.providers import OpenAICompatibleLLMProvider  # noqa: E402
from smoke_android_product_loop import _guard, _headers, _table  # noqa: E402


def _state_path(value: str) -> Path:
    path = Path(value).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if path.parent != temp_root or not path.name.startswith("deeplingo-v6a10-"):
        raise RuntimeError("State must be a deeplingo-v6a10-*.json file directly in OS temp")
    if path.suffix != ".json":
        raise RuntimeError("State must be JSON")
    return path


def prepare(path: Path) -> None:
    if path.exists():
        raise RuntimeError("Use a fresh state path")
    suffix = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)
    state = {
        "run": "V6A10_NEW_USER",
        "email": f"son1012005+deeplingo-v6a10-{suffix}@gmail.com",
        "password": secrets.token_hex(16),
        "signup_passed": False,
    }
    with path.open("x", encoding="utf-8") as stream:
        json.dump(state, stream)
    print(json.dumps({"status": "prepared", "state_path": str(path)}), flush=True)


def signup(path: Path, device_id: str) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("run") != "V6A10_NEW_USER" or state.get("signup_passed"):
        raise RuntimeError("State is not a fresh V6A10 signup")
    flutter = shutil.which("flutter.bat") or shutil.which("flutter")
    if not flutter:
        raise RuntimeError("Flutter executable was not found on PATH")
    command = [
        flutter,
        "test",
        "integration_test/new_user_signup_v6a10_test.dart",
        f"--device-id={device_id}",
        "--reporter=compact",
        "--dart-define=DEEPLINGO_API_BASE_URL=http://10.0.2.2:8000/api/v1/v3",
        f"--dart-define=SUPABASE_URL={settings.SUPABASE_URL}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={settings.SUPABASE_KEY}",
        f"--dart-define=V6A10_E2E_EMAIL={state['email']}",
        f"--dart-define=V6A10_E2E_PASSWORD={state['password']}",
    ]
    outcome = subprocess.run(
        subprocess.list2cmdline(command),
        cwd=APP_ROOT,
        check=False,
        shell=True,
    )
    if outcome.returncode:
        raise RuntimeError(f"Android signup failed (exit {outcome.returncode})")
    state["signup_passed"] = True
    path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "signup_passed", "confirmation_required": True}), flush=True)


def confirmed(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("run") != "V6A10_NEW_USER" or not state.get("signup_passed"):
        raise RuntimeError("The guarded Android signup has not passed")
    with httpx.Client(timeout=30) as client:
        response = client.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
            headers={"apikey": settings.SUPABASE_KEY},
            json={"email": state["email"], "password": state["password"]},
        )
    if response.status_code != 200:
        print(json.dumps({"status": "not_confirmed", "http_status": response.status_code}), flush=True)
        raise RuntimeError("New learner cannot authenticate yet")
    user = response.json().get("user") or {}
    if not user.get("email_confirmed_at") or not user.get("id"):
        raise RuntimeError("Auth did not return a confirmed learner")
    state["user_id"] = user["id"]
    state["confirmed"] = True
    path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "confirmed", "learner_created": True}), flush=True)


def baseline(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if not state.get("confirmed") or not state.get("user_id"):
        raise RuntimeError("Confirmed learner is required")
    user_id = state["user_id"]
    tables = (
        "learner_videos",
        "learning_sessions",
        "attempts",
        "assessment_applications",
        "concept_mastery",
        "learner_skill_states",
        "review_states",
    )
    counts = {
        table: len(_table(table).select("*").eq("user_id", user_id).execute().data or [])
        for table in tables
    }
    if any(counts.values()):
        raise RuntimeError(f"New learner has unexpected pedagogical state: {counts}")
    print(json.dumps({"status": "clean_new_learner", "counts": counts}, sort_keys=True), flush=True)


def auth_probe(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if not state.get("confirmed"):
        raise RuntimeError("Confirmed learner is required")
    with httpx.Client(timeout=30) as client:
        auth = client.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
            headers={"apikey": settings.SUPABASE_KEY},
            json={"email": state["email"], "password": state["password"]},
        )
        if auth.status_code != 200:
            print(json.dumps({"auth_http": auth.status_code}), flush=True)
            raise RuntimeError("Password grant failed")
        response = client.get(
            "http://127.0.0.1:8000/api/v1/v3/learner/me/language-profile",
            headers={"Authorization": f"Bearer {auth.json()['access_token']}"},
        )
    print(json.dumps({"auth_http": auth.status_code, "api_http": response.status_code,
                      "api_error": response.json() if response.status_code != 200 else None}), flush=True)


def snapshot(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if not state.get("confirmed") or not state.get("user_id"):
        raise RuntimeError("Confirmed learner is required")
    user_id = state["user_id"]
    def owned(table: str) -> list[dict]:
        return _table(table).select("*").eq("user_id", user_id).execute().data or []
    library = owned("learner_videos")
    sessions = owned("learning_sessions")
    attempts = owned("attempts")
    applications = owned("assessment_applications")
    mastery = owned("concept_mastery")
    skills = owned("learner_skill_states")
    review_states = owned("review_states")
    activities = [
        row
        for session in sessions
        for row in (_table("session_activities").select("*").eq("session_id", session["id"]).execute().data or [])
    ]
    assessments = [
        row
        for attempt in attempts
        for row in (_table("assessments").select("*").eq("attempt_id", attempt["id"]).execute().data or [])
    ]
    events = [
        row
        for review in review_states
        for row in (_table("review_events").select("*").eq("review_state_id", review["id"]).execute().data or [])
    ]
    assessment_ids = [row.get("id") for row in assessments]
    application_assessment_ids = [row.get("assessment_id") for row in applications]
    event_assessment_ids = [row.get("assessment_id") for row in events]
    summary = {
        "library": len(library),
        "sessions": len(sessions),
        "session_statuses": [row.get("status") for row in sessions],
        "session_types": [row.get("type") for row in sessions],
        "activities": len(activities),
        "activity_types": [row.get("activity_type") for row in activities],
        "attempts": len(attempts),
        "assessments": len(assessments),
        "applications": len(applications),
        "mastery": len(mastery),
        "skill_states": len(skills),
        "review_states": [
            {"mode": row.get("review_mode"), "version": row.get("version"), "due_at": row.get("due_at")}
            for row in review_states
        ],
        "review_events": len(events),
        "duplicate_assessments": len(assessment_ids) != len(set(row.get("attempt_id") for row in assessments)),
        "duplicate_applications": len(application_assessment_ids) != len(set(application_assessment_ids)),
        "duplicate_events": len(event_assessment_ids) != len(set(event_assessment_ids)),
        "application_without_assessment": bool(set(application_assessment_ids) - set(assessment_ids)),
    }
    print(json.dumps({"status": "snapshot", "summary": summary}, sort_keys=True), flush=True)


def review_probe(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    sessions = (
        _table("learning_sessions")
        .select("id,type,status")
        .eq("user_id", state["user_id"])
        .execute()
        .data or []
    )
    reviews = [row for row in sessions if row.get("type") == "review"]
    if not reviews:
        raise RuntimeError("No owned Review session exists")
    session = reviews[-1]
    with httpx.Client(timeout=45) as client:
        auth = client.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
            headers={"apikey": settings.SUPABASE_KEY},
            json={"email": state["email"], "password": state["password"]},
        )
        if auth.status_code != 200:
            raise RuntimeError("Password grant failed")
        response = client.get(
            f"http://127.0.0.1:8000/api/v1/v3/learner/me/review-sessions/{session['id']}/next",
            headers={"Authorization": f"Bearer {auth.json()['access_token']}"},
        )
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    current = body.get("current_activity") or {}
    print(json.dumps({
        "status": "review_probe", "http": response.status_code,
        "session_status": session.get("status"),
        "next_status": body.get("status"),
        "activity_type": current.get("activity_type"),
        "messages": [str(item)[:200] for item in (body.get("messages") or [])],
        "detail": body.get("detail") if response.status_code >= 400 else None,
    }, sort_keys=True), flush=True)


def generation_probe(path: Path, model: str | None) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    rows = (
        _table("review_materializations")
        .select("session_activity_id,activity_type,status")
        .eq("user_id", state["user_id"])
        .execute()
        .data or []
    )
    failed = [row for row in rows if row.get("status") == "failed"]
    if not failed:
        raise RuntimeError("No failed owned Review reservation exists")
    row = failed[-1]
    user = CurrentUser(id=UUID(state["user_id"]), role="authenticated", email=None, claims={})
    service = get_activity_generation_service()
    if model:
        service.generator.ai.provider = OpenAICompatibleLLMProvider(model_name=model)
    result = service.generate(user, UUID(row["session_activity_id"]))
    print(json.dumps({
        "status": "generation_probe",
        "activity_type": row.get("activity_type"),
        "generation_status": result.status,
        "messages": [str(item)[:200] for item in result.messages],
        "error_types": result.metadata.get("errors"),
        "provider": result.metadata.get("provider"),
        "model": result.metadata.get("model"),
    }, sort_keys=True), flush=True)


def concept_example(path: Path, learning_object_id: str) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    associations = (
        _table("learner_videos")
        .select("video_id")
        .eq("user_id", state["user_id"])
        .execute()
        .data or []
    )
    if len(associations) != 1:
        raise RuntimeError("Expected exactly one learner Library association")
    objects = (
        _table("learning_objects")
        .select("id,video_id,concept_id,evidence_text,start_codepoint,end_codepoint")
        .eq("id", learning_object_id)
        .eq("video_id", associations[0]["video_id"])
        .execute()
        .data or []
    )
    if len(objects) != 1:
        raise RuntimeError("LearningObject is not on the learner's video")
    item = objects[0]
    concepts = (
        _table("concepts")
        .select("id,canonical_text,sense_key")
        .eq("id", item["concept_id"])
        .execute()
        .data or []
    )
    if len(concepts) != 1:
        raise RuntimeError("Concept is missing")
    print(json.dumps({
        "status": "trusted_concept_example",
        "evidence_text": item["evidence_text"],
        "span": [item["start_codepoint"], item["end_codepoint"]],
        "canonical_text": concepts[0]["canonical_text"],
        "sense_key": concepts[0]["sense_key"],
        "learning_object_id": item["id"],
        "concept_id": item["concept_id"],
    }, sort_keys=True), flush=True)


def cleanup(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    user_id = state.get("user_id")
    if (
        state.get("run") != "V6A10_NEW_USER"
        or not state.get("product_passed")
        or not str(state.get("email", "")).startswith("son1012005+deeplingo-v6a10-")
        or not user_id
    ):
        raise RuntimeError("Refusing cleanup of unverified V6A10 temporary learner")
    UUID(user_id)
    owned = lambda table: _table(table).select("*").eq("user_id", user_id).execute().data or []
    review_ids = [row["id"] for row in owned("review_states")]
    attempt_ids = [row["id"] for row in owned("attempts")]
    session_ids = [row["id"] for row in owned("learning_sessions")]
    for review_id in review_ids:
        _table("review_events").delete().eq("review_state_id", review_id).execute()
    for table in ("assessment_applications", "review_materializations"):
        _table(table).delete().eq("user_id", user_id).execute()
    for attempt_id in attempt_ids:
        _table("assessments").delete().eq("attempt_id", attempt_id).execute()
    _table("attempts").delete().eq("user_id", user_id).execute()
    for session_id in session_ids:
        _table("session_activities").delete().eq("session_id", session_id).execute()
    _table("learning_sessions").delete().eq("user_id", user_id).execute()
    for table in (
        "review_states", "concept_mastery", "learner_skill_states",
        "saved_concepts", "learner_videos", "user_language_preferences",
    ):
        _table(table).delete().eq("user_id", user_id).execute()
    _table("profiles").delete().eq("id", user_id).execute()
    with httpx.Client(timeout=30) as client:
        response = client.delete(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers=_headers(),
        )
        if response.status_code not in {200, 204, 404}:
            raise RuntimeError(f"Auth cleanup failed (HTTP {response.status_code})")
        check = client.get(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers=_headers(),
        )
    if check.status_code != 404:
        raise RuntimeError(f"Auth cleanup verification failed (HTTP {check.status_code})")
    tables = (
        "assessment_applications", "review_materializations", "attempts",
        "learning_sessions", "review_states", "concept_mastery",
        "learner_skill_states", "saved_concepts", "learner_videos",
        "user_language_preferences",
    )
    remaining = {table: len(owned(table)) for table in tables}
    if any(remaining.values()):
        raise RuntimeError(f"Learner-owned cleanup incomplete: {remaining}")
    path.unlink()
    print(json.dumps({
        "status": "clean", "auth_removed": True, "owned_rows_remaining": 0,
        "shared_video_preserved": True,
    }, sort_keys=True), flush=True)


def product(path: Path, device_id: str) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    if not state.get("confirmed") or not state.get("user_id"):
        raise RuntimeError("Confirmed learner is required")
    flutter = shutil.which("flutter.bat") or shutil.which("flutter")
    if not flutter:
        raise RuntimeError("Flutter executable was not found on PATH")
    preferences = (
        _table("user_language_preferences")
        .select("language_code,support_language_code")
        .eq("user_id", state["user_id"])
        .execute()
        .data or []
    )
    onboarded = any(
        row.get("language_code") == "en" and row.get("support_language_code") == "vi"
        for row in preferences
    )
    sessions = (
        _table("learning_sessions")
        .select("status,goal")
        .eq("user_id", state["user_id"])
        .execute()
        .data or []
    )
    practice_completed = any(
        row.get("status") == "completed"
        and isinstance(row.get("goal"), dict)
        and row["goal"].get("origin") == "video_learning"
        for row in sessions
    )
    command = [
        flutter,
        "test",
        "integration_test/full_new_user_product_v6a10_test.dart",
        f"--device-id={device_id}",
        "--reporter=compact",
        "--dart-define=DEEPLINGO_API_BASE_URL=http://10.0.2.2:8000/api/v1/v3",
        f"--dart-define=SUPABASE_URL={settings.SUPABASE_URL}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={settings.SUPABASE_KEY}",
        f"--dart-define=V6A10_E2E_EMAIL={state['email']}",
        f"--dart-define=V6A10_E2E_PASSWORD={state['password']}",
        f"--dart-define=V6A10_E2E_ONBOARDED={str(onboarded).lower()}",
        f"--dart-define=V6A10_E2E_PRACTICE_COMPLETED={str(practice_completed).lower()}",
    ]
    outcome = subprocess.run(
        subprocess.list2cmdline(command),
        cwd=APP_ROOT,
        check=False,
        shell=True,
    )
    if outcome.returncode:
        raise RuntimeError(f"Android product flow failed (exit {outcome.returncode})")
    state["product_passed"] = True
    path.write_text(json.dumps(state), encoding="utf-8")
    print(json.dumps({"status": "product_passed"}), flush=True)


def main() -> int:
    _guard()
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("prepare", "signup", "confirmed", "baseline", "auth-probe", "snapshot", "review-probe", "generation-probe", "concept-example", "product", "cleanup"))
    parser.add_argument("--state", required=True)
    parser.add_argument("--device-id", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--learning-object-id", default="")
    args = parser.parse_args()
    path = _state_path(args.state)
    if args.command == "prepare":
        prepare(path)
    elif args.command in {"signup", "product"}:
        if not args.device_id:
            raise RuntimeError("--device-id is required")
        if args.command == "signup":
            signup(path, args.device_id)
        else:
            product(path, args.device_id)
    elif args.command == "confirmed":
        confirmed(path)
    elif args.command == "auth-probe":
        auth_probe(path)
    elif args.command == "snapshot":
        snapshot(path)
    elif args.command == "review-probe":
        review_probe(path)
    elif args.command == "generation-probe":
        generation_probe(path, args.model or None)
    elif args.command == "concept-example":
        if not args.learning_object_id:
            raise RuntimeError("--learning-object-id is required")
        concept_example(path, args.learning_object_id)
    elif args.command == "cleanup":
        cleanup(path)
    else:
        baseline(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

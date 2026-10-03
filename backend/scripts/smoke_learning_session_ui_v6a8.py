"""Guarded Android V2 end-to-end proof for 6A-8 Video Learning Sessions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = ROOT.parent / "deeplingo_app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from smoke_android_product_loop import (  # noqa: E402
    _guard,
    _rows,
    _table,
    cleanup,
    setup,
)


VIDEO_URL = "https://www.youtube.com/watch?v=arj7oStGLkU"
EXPECTED_VIDEO_ID = "f9c4c2ee-6a4d-4354-86a3-f24b908c0d27"
LEARNING_FLOW_TEST = "integration_test/learning_session_product_flow_test.dart"


def _json(response: httpx.Response, expected: int = 200):
    if response.status_code != expected:
        raise RuntimeError(f"E2E setup API returned HTTP {response.status_code}")
    return response.json()


def _auth_token(state: dict) -> str:
    response = httpx.post(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": settings.SUPABASE_KEY},
        json={"email": state["email"], "password": state["password"]},
        timeout=30,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Temporary learner sign-in failed (HTTP {response.status_code})")
    return response.json()["access_token"]


def _prepare_library_item(state: dict, api_base: str, token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=api_base, timeout=75) as api:
        _json(
            api.post(
                "/learner/me/initialize",
                headers=headers,
                json={"language_codes": ["en"], "create_profile": True},
            )
        )
        _json(
            api.put(
                "/learner/me/language-profile",
                headers=headers,
                json={"learning_language": "en", "support_language": "vi"},
            )
        )
        imported = _json(
            api.post(
                "/learner/me/library/videos",
                headers=headers,
                json={"url": VIDEO_URL},
            ),
            expected=202,
        )
    item = imported["item"]
    if (item["video_id"] != EXPECTED_VIDEO_ID or item["learning_status"] != "ready"
            or item["processing_status"] != "ready"):
        raise RuntimeError("The naturally prepared shared video is not ready for learning")
    state["library_item_id"] = item["library_item_id"]
    state["video_id"] = item["video_id"]
    return item


def _verify_backend(state: dict, token: str, api_base: str) -> dict:
    user_id = state["user_id"]
    sessions = _rows(
        _table("learning_sessions")
        .select("id,status,goal")
        .eq("user_id", user_id)
        .eq("type", "practice")
    )
    matching = [
        row for row in sessions
        if (row.get("goal") or {}).get("origin") == "video_learning"
        and (row.get("goal") or {}).get("video_id") == state["video_id"]
    ]
    if len(matching) != 1 or matching[0]["status"] != "completed":
        raise RuntimeError("Expected exactly one completed authoritative video session")
    session_id = matching[0]["id"]
    activities = _rows(
        _table("session_activities")
        .select("id,activity_type,concept_id,position")
        .eq("session_id", session_id)
        .order("position")
    )
    if [row["activity_type"] for row in activities] != ["cloze", "dictation"]:
        raise RuntimeError("The default session did not execute CLOZE then DICTATION")

    attempts = _rows(_table("attempts").select("id,activity_id").eq("user_id", user_id))
    activity_ids = {row["id"] for row in activities}
    session_attempts = [row for row in attempts if row["activity_id"] in activity_ids]
    if len(session_attempts) != 2:
        raise RuntimeError("Expected one Attempt for each session activity")
    attempt_ids = [row["id"] for row in session_attempts]
    assessments = _rows(
        _table("assessments").select("id,attempt_id")
        .in_("attempt_id", attempt_ids)
    )
    if len(assessments) != 2 or len({row["attempt_id"] for row in assessments}) != 2:
        raise RuntimeError("Expected one Assessment per Attempt")
    assessment_ids = [row["id"] for row in assessments]
    applications = _rows(
        _table("assessment_applications").select("id,assessment_id")
        .eq("user_id", user_id)
        .in_("assessment_id", assessment_ids)
    )
    if len(applications) != 2 or len({row["assessment_id"] for row in applications}) != 2:
        raise RuntimeError("AssessmentApplication persistence is missing or duplicated")

    concept_ids = [row["concept_id"] for row in activities]
    mastery = _rows(
        _table("concept_mastery").select("concept_id")
        .eq("user_id", user_id).in_("concept_id", concept_ids)
    )
    if {row["concept_id"] for row in mastery} != set(concept_ids):
        raise RuntimeError("Mastery was not persisted for both learned Concepts")
    skills = _rows(_table("learner_skill_states").select("skill").eq("user_id", user_id))
    review_states = _rows(
        _table("review_states").select("id,concept_id,due_at")
        .eq("user_id", user_id).in_("concept_id", concept_ids)
    )
    if not skills or not review_states:
        raise RuntimeError("First-learning Skill or ReviewState handoff is missing")
    state_ids = [row["id"] for row in review_states]
    events = _rows(
        _table("review_events").select("id,review_state_id,assessment_id")
        .in_("review_state_id", state_ids)
    )
    if not events:
        raise RuntimeError("The first-learning FSRS transition did not create ReviewEvent")
    if len({(row["review_state_id"], row["assessment_id"]) for row in events}) != len(events):
        raise RuntimeError("Assessment replay duplicated a ReviewEvent")

    queue_visible = False
    queue_details: dict = {"http_status": None}
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=api_base, timeout=60) as api:
        for retry in range(18):
            response = api.get(
                "/learner/me/review-queue",
                headers=headers,
                params={"max_items": 50, "target_language_code": "en"},
            )
            if response.status_code in {500, 503}:
                time.sleep(5)
                continue
            queue = _json(response)
            queue_details = {
                "http_status": response.status_code,
                "available_count": queue.get("available_count"),
                "due_count": queue.get("due_count"),
                "new_count": queue.get("new_count"),
                "preview_concept_ids": [item.get("concept_id") for item in queue.get("preview", [])],
            }
            queue_visible = any(
                item["concept_id"] in concept_ids for item in queue.get("preview", [])
            )
            if queue_visible or queue_details["available_count"] > 0:
                break
            if retry < 17:
                time.sleep(5)
    due_state_recorded = all(row.get("due_at") for row in review_states)
    due_now_count = sum(
        datetime.fromisoformat(row["due_at"].replace("Z", "+00:00")) <= datetime.now(UTC)
        for row in review_states
    )
    if not queue_visible and not due_state_recorded:
        raise RuntimeError("Learned Concepts are neither review-visible nor scheduled with due_at")
    return {
        "session_status": matching[0]["status"],
        "activities": [row["activity_type"] for row in activities],
        "attempts": len(session_attempts),
        "assessments": len(assessments),
        "applications": len(applications),
        "mastery": len(mastery),
        "skills": len(skills),
        "review_states": len(review_states),
        "review_events": len(events),
        "review_queue_visible": queue_visible,
        "review_queue": queue_details,
        "due_at_recorded": due_state_recorded,
        "review_states_due_now": due_now_count,
        "review_due_at": [row["due_at"] for row in review_states],
    }


def _run_flutter(state: dict, api_base: str, device_id: str) -> int:
    flutter = shutil.which("flutter.bat") or shutil.which("flutter")
    if not flutter:
        raise RuntimeError("Flutter executable was not found on PATH")
    command = [
        flutter, "test", LEARNING_FLOW_TEST,
        f"--device-id={device_id}",
        f"--dart-define=DEEPLINGO_API_BASE_URL={api_base}",
        f"--dart-define=SUPABASE_URL={settings.SUPABASE_URL}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={settings.SUPABASE_KEY}",
        f"--dart-define=V6A8_E2E_EMAIL={state['email']}",
        f"--dart-define=V6A8_E2E_PASSWORD={state['password']}",
        f"--dart-define=V6A8_E2E_LIBRARY_ITEM_ID={state['library_item_id']}",
    ]
    return subprocess.run(
        subprocess.list2cmdline(command),
        cwd=APP_ROOT,
        check=False,
        shell=True,
    ).returncode


def _clear_emulator_app_data(device_id: str) -> None:
    sdk = Path(
        os.getenv(
            "ANDROID_HOME",
            str(Path.home() / "AppData" / "Local" / "Android" / "sdk"),
        )
    )
    adb = sdk / "platform-tools" / "adb.exe"
    if not adb.is_file():
        raise RuntimeError("Android SDK adb.exe was not found")
    device_state = subprocess.run(
        [str(adb), "-s", device_id, "get-state"],
        check=False,
        capture_output=True,
        text=True,
    )
    if device_state.returncode != 0 or device_state.stdout.strip() != "device":
        raise RuntimeError("The dedicated Android smoke device is not online")
    packages = subprocess.run(
        [str(adb), "-s", device_id, "shell", "pm", "list", "packages", "com.deeplingo.deeplingo_app"],
        check=False,
        capture_output=True,
        text=True,
    )
    if packages.returncode != 0:
        raise RuntimeError("Could not query installed apps on the Android smoke device")
    if "package:com.deeplingo.deeplingo_app" not in packages.stdout:
        return
    result = subprocess.run(
        [str(adb), "-s", device_id, "shell", "pm", "clear", "com.deeplingo.deeplingo_app"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or "Success" not in result.stdout:
        raise RuntimeError("Could not clear the dedicated Android smoke app state")


def main() -> int:
    _guard()
    state_path_value = os.getenv("V6A8_E2E_STATE_PATH", "").strip()
    device_id = os.getenv("V6A8_ANDROID_DEVICE_ID", "").strip()
    if not state_path_value or not device_id:
        raise RuntimeError("V6A8_E2E_STATE_PATH and V6A8_ANDROID_DEVICE_ID are required")
    state_path = Path(state_path_value)
    if not state_path.parent.is_dir() or state_path.exists():
        raise RuntimeError("Use a fresh smoke state path under an existing temporary directory")
    if not APP_ROOT.is_dir() or supabase_service is None:
        raise RuntimeError("Flutter V2 or hosted development Supabase is unavailable")

    api_base = os.getenv(
        "SMOKE_ANDROID_API_BASE_URL",
        "http://10.0.2.2:8000/api/v1/v3",
    ).rstrip("/")
    host_api_base = os.getenv(
        "SMOKE_HOST_API_BASE_URL",
        "http://127.0.0.1:8000/api/v1/v3",
    ).rstrip("/")
    state: dict | None = None
    result: dict = {"status": "failed"}
    flutter_status: int | None = None
    try:
        setup(state_path)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        token = _auth_token(state)
        item = _prepare_library_item(state, host_api_base, token)
        state["library_item_id"] = item["library_item_id"]
        state["video_id"] = item["video_id"]
        state_path.write_text(json.dumps(state), encoding="utf-8")

        _clear_emulator_app_data(device_id)
        flutter_status = _run_flutter(state, api_base, device_id)
        if flutter_status != 0:
            raise RuntimeError(f"Android Flutter product-flow test failed with exit {flutter_status}")
        persisted = _verify_backend(state, token, host_api_base)
        result = {"status": "passed", "persistence": persisted}
    finally:
        cleanup_result = {"status": "not_created"}
        if state is not None and state_path.is_file():
            try:
                item_id = state.get("library_item_id")
                if item_id:
                    _table("learner_videos").delete().eq("id", item_id).eq(
                        "user_id", state["user_id"],
                    ).execute()
                cleanup_result = cleanup(state_path)
            except Exception as exc:
                cleanup_result = {"status": "cleanup_failed", "error_type": type(exc).__name__}
        try:
            _clear_emulator_app_data(device_id)
        except Exception as exc:
            cleanup_result = {
                "status": "cleanup_failed",
                "error_type": type(exc).__name__,
            }
        result["cleanup"] = cleanup_result["status"]
        print("V6A8_ANDROID_SMOKE " + json.dumps(result, sort_keys=True), flush=True)
        if cleanup_result["status"] not in {"clean", "already_clean"}:
            raise RuntimeError("Guarded Android smoke cleanup did not complete")
    return 0 if result.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

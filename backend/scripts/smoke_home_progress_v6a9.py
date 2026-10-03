"""Guarded Android proof for 6A-9 Home/Progress on the development stack."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = ROOT.parent / "deeplingo_app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from smoke_android_product_loop import _guard, _table, cleanup, setup  # noqa: E402
from smoke_learning_session_ui_v6a8 import (  # noqa: E402
    _auth_token,
    _clear_emulator_app_data,
    _prepare_library_item,
    _verify_backend,
)


def _run_flutter(state: dict, api_base: str, device_id: str) -> int:
    flutter = shutil.which("flutter.bat") or shutil.which("flutter")
    if not flutter:
        raise RuntimeError("Flutter executable was not found on PATH")
    command = [
        flutter,
        "test",
        "integration_test/home_progress_product_flow_test.dart",
        f"--device-id={device_id}",
        f"--dart-define=DEEPLINGO_API_BASE_URL={api_base}",
        f"--dart-define=SUPABASE_URL={settings.SUPABASE_URL}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={settings.SUPABASE_KEY}",
        f"--dart-define=V6A9_E2E_EMAIL={state['email']}",
        f"--dart-define=V6A9_E2E_PASSWORD={state['password']}",
        f"--dart-define=V6A9_E2E_LIBRARY_ITEM_ID={state['library_item_id']}",
    ]
    return subprocess.run(
        subprocess.list2cmdline(command),
        cwd=APP_ROOT,
        check=False,
        shell=True,
    ).returncode


def main() -> int:
    _guard()
    state_value = os.getenv("V6A9_E2E_STATE_PATH", "").strip()
    device_id = os.getenv("V6A9_ANDROID_DEVICE_ID", "").strip()
    if not state_value or not device_id:
        raise RuntimeError("V6A9_E2E_STATE_PATH and V6A9_ANDROID_DEVICE_ID are required")
    state_path = Path(state_value)
    if not state_path.parent.is_dir() or state_path.exists():
        raise RuntimeError("Use a fresh state path under an existing temporary directory")
    if not APP_ROOT.is_dir() or supabase_service is None:
        raise RuntimeError("Flutter V2 or hosted development Supabase is unavailable")

    api_base = os.getenv(
        "SMOKE_ANDROID_API_BASE_URL", "http://10.0.2.2:8000/api/v1/v3"
    ).rstrip("/")
    host_api_base = os.getenv(
        "SMOKE_HOST_API_BASE_URL", "http://127.0.0.1:8000/api/v1/v3"
    ).rstrip("/")
    state: dict | None = None
    result: dict = {"status": "failed"}
    try:
        setup(state_path)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        token = _auth_token(state)
        item = _prepare_library_item(state, host_api_base, token)
        state["library_item_id"] = item["library_item_id"]
        state["video_id"] = item["video_id"]
        state_path.write_text(json.dumps(state), encoding="utf-8")

        _clear_emulator_app_data(device_id)
        if _run_flutter(state, api_base, device_id) != 0:
            raise RuntimeError("Android Home/Progress integration test failed")
        persisted = _verify_backend(state, token, host_api_base)
        with httpx.Client(base_url=host_api_base, timeout=30) as api:
            response = api.get(
                "/learner/me/skills",
                headers={"Authorization": f"Bearer {token}"},
            )
            if response.status_code != 200:
                raise RuntimeError(f"Learner skill read failed (HTTP {response.status_code})")
            assessed_skills = sum(
                row["sample_count"] > 0 for row in response.json()
            )
        if assessed_skills == 0:
            raise RuntimeError("Completed practice produced no assessed skill state")
        result = {
            "status": "passed",
            "activities": persisted["activities"],
            "mastery_count": persisted["mastery"],
            "assessed_skill_count": assessed_skills,
            "review_queue_visible": persisted["review_queue_visible"],
        }
    finally:
        cleanup_status = "not_created"
        if state is not None and state_path.is_file():
            try:
                if state.get("library_item_id"):
                    _table("learner_videos").delete().eq(
                        "id", state["library_item_id"]
                    ).eq("user_id", state["user_id"]).execute()
                cleanup_status = cleanup(state_path)["status"]
            except Exception as exc:
                cleanup_status = f"failed:{type(exc).__name__}"
        try:
            _clear_emulator_app_data(device_id)
        except Exception as exc:
            cleanup_status = f"failed:{type(exc).__name__}"
        result["cleanup"] = cleanup_status
        print("V6A9_ANDROID_SMOKE " + json.dumps(result, sort_keys=True), flush=True)
        if cleanup_status not in {"clean", "already_clean"}:
            raise RuntimeError("Guarded Android cleanup did not complete")
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Guarded 6A-3 hosted import/RLS smoke; temporary credentials stay outside git.

Run setup, check, cleanup with --state pointing into a temporary directory.
Only setup/check create fixtures; cleanup removes known smoke memberships/users.
Real public video content is retained: it may become shared while smoke runs.
"""
import argparse
import json
import logging
import os
import sys
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.smoke_supabase_security import (  # noqa: E402
    API_PREFIX, _cleanup, _create_auth_user, _guard, _headers, _sign_in,
)
from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from app.main import app  # noqa: E402
from app.services.content.factory import build_content_ingestion_service  # noqa: E402


def save(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state), encoding="utf-8")


def table(name):
    return supabase_service.schema("v3").table(name)


def expect(response, status=200):
    if response.status_code != status:
        raise RuntimeError(f"Unexpected smoke HTTP {response.status_code}")
    return response.json()


def setup(path):
    if path.exists():
        raise RuntimeError("State exists; cleanup it before a new setup")
    state = {"users": [], "tokens": [], "credentials": [], "items": []}
    save(path, state)
    with httpx.Client(timeout=30) as client:
        for label in ("a", "b"):
            user, email, password = _create_auth_user(client, f"video.{uuid4().hex}.{label}")
            state["users"].append(str(user))
            save(path, state)
            token = _sign_in(client, email, password)
            state["tokens"].append(token)
            state["credentials"].append({"email": email, "password": password})
            save(path, state)
    api = TestClient(app)
    for token in state["tokens"]:
        auth = {"Authorization": f"Bearer {token}"}
        expect(api.post(f"{API_PREFIX}/learner/me/initialize", headers=auth,
                        json={"language_codes": ["en"], "create_profile": True}))
        expect(api.put(f"{API_PREFIX}/learner/me/language-profile", headers=auth,
                       json={"learning_language": "en", "support_language": "vi"}))
    ingestion = build_content_ingestion_service(supabase_service)
    video, created = ingestion.prepare_video("https://youtu.be/jNQXAC9IVRw")
    state["video_id"] = str(video.id)
    state["created_content"] = created
    save(path, state)
    if created:
        ingestion.process_video(video.id, target_language="vi")
    for token in state["tokens"]:
        auth = {"Authorization": f"Bearer {token}"}
        result = expect(api.post(f"{API_PREFIX}/learner/me/library/videos", headers=auth,
                                json={"url": "https://youtu.be/jNQXAC9IVRw"}), 202)
        state["items"].append(result["item"]["library_item_id"])
        save(path, state)
    # Public key + disposable learner credentials only; NEVER a service-role key.
    defines = {"DEEPLINGO_API_BASE_URL": "http://10.0.2.2:8000/api/v1/v3",
               "SUPABASE_URL": settings.SUPABASE_URL,
               "SUPABASE_PUBLISHABLE_KEY": settings.SUPABASE_KEY,
               "SMOKE_EMAIL": state["credentials"][0]["email"],
               "SMOKE_PASSWORD": state["credentials"][0]["password"],
               "SMOKE_LIBRARY_ITEM": state["items"][0]}
    save(path.with_name("flutter-defines.json"), defines)
    return {"status": "ready", "real_youtube_caption_ingestion": created, "credentials_printed": False}


def check(path):
    state = json.loads(path.read_text(encoding="utf-8"))
    api = TestClient(app)
    token_a, token_b = state["tokens"]
    item_a, item_b = state["items"]
    base = f"{API_PREFIX}/learner/me/library/videos"
    auth_a = {"Authorization": f"Bearer {token_a}"}
    auth_b = {"Authorization": f"Bearer {token_b}"}
    assert item_a != item_b
    repeated = expect(api.post(base, headers=auth_a, json={"url": "https://youtu.be/jNQXAC9IVRw"}), 202)
    assert repeated["item"]["library_item_id"] == item_a
    for endpoint in ("playback", "transcript"):
        assert api.get(f"{base}/{item_a}/{endpoint}").status_code == 401
        assert api.get(f"{base}/{item_a}/{endpoint}", headers=auth_b).status_code == 404
        expect(api.get(f"{base}/{item_a}/{endpoint}", headers=auth_a))
    transcript = expect(api.get(f"{base}/{item_a}/transcript", headers=auth_a))
    assert transcript["segments"]
    with httpx.Client(timeout=30) as client:
        root = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/learner_videos"
        headers = _headers(settings.SUPABASE_KEY, token_a, profile="v3")
        own = expect(client.get(root, headers=headers, params={"select": "id", "id": f"eq.{item_a}"}))
        cross = expect(client.get(root, headers=headers, params={"select": "id", "id": f"eq.{item_b}"}))
        assert len(own) == 1 and cross == []
        denied = client.post(root, headers=headers,
                             json={"user_id": state["users"][0], "video_id": state["video_id"]})
        assert denied.status_code in (401, 403)
    return {"status": "pass", "real_jwt": True, "import_idempotent": True,
            "rls_cross_user_denied": True, "direct_insert_denied": True,
            "player_transcript_ownership": True, "segments": len(transcript["segments"]),
            "translations": sum(s["translation"] is not None for s in transcript["segments"]),
            "romanizations": sum(bool(s["romanizations"]) for s in transcript["segments"])}


def cleanup(path):
    if not path.exists():
        return {"status": "already_clean"}
    state = json.loads(path.read_text(encoding="utf-8"))
    with httpx.Client(timeout=30) as client:
        for token in state["tokens"]:
            response = client.post(f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/logout?scope=global",
                                   headers=_headers(settings.SUPABASE_KEY, token))
            if response.status_code not in (200, 204, 401, 403):
                raise RuntimeError("Smoke session revocation failed")
        for user in state["users"]:
            table("learner_videos").delete().eq("user_id", user).execute()
        result = _cleanup(client, [UUID(user) for user in state["users"]])
    if result["completed"]:
        path.unlink()
        path.with_name("flutter-defines.json").unlink(missing_ok=True)
    return {"status": "clean" if result["completed"] else "cleanup_failed",
            "users_removed": result["users_removed"], "shared_video_retained": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["setup", "check", "cleanup"])
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    _guard()
    if settings.ENVIRONMENT != "development":
        raise RuntimeError("Video smoke requires development")
    if args.state.resolve().is_relative_to(ROOT.parent):
        raise RuntimeError("Credential state must be outside the project")
    logging.disable(logging.CRITICAL)
    try:
        result = {"setup": setup, "check": check, "cleanup": cleanup}[args.command](args.state)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__, "credentials_printed": False}))
        return 1
    print(json.dumps(result))
    return 0 if result["status"] != "cleanup_failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

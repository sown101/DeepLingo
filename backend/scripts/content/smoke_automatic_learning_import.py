"""Guarded real YouTube import through an isolated background Celery worker.

The in-process memory broker is development smoke transport only. Production
continues to use configured Redis and is not made synchronous by this script.
No LearningObject, Concept, or transcript is manually seeded.
"""

import json
import logging
import os
import secrets
import time
from threading import Thread

import httpx
from fastapi.testclient import TestClient
from supabase import create_client

from smoke_concept_interaction import (
    API_PREFIX, _auth_user, _guard, _require, _table, _token, cleanup,
)
from app.bootstrap.worker import celery_app
from app.platform.config import settings
from app.main import app
from app.modules.content.worker import tasks as worker_module


URL = "https://www.youtube.com/watch?v=5MgBikgcWnY"


def main() -> int:
    _guard()
    if os.getenv("ALLOW_DEV_LEARNING_PREPARATION") != "true":
        raise RuntimeError("Explicit development preparation flag required")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    celery_app.conf.update(
        broker_url="memory://", result_backend="cache+memory://",
        task_always_eager=False, worker_prefetch_multiplier=1,
    )
    worker = celery_app.Worker(pool="solo", concurrency=1, loglevel="WARNING")

    def run_worker():
        # The API and embedded worker must not concurrently reuse one HTTP/2
        # Supabase client; normal deployment uses separate processes already.
        worker_module.supabase_service = create_client(
            settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY,
        )
        worker.start()

    thread = Thread(target=run_worker, daemon=True, name="v6a6-memory-worker")
    thread.start()
    state = {"owner": None, "library_item_ids": []}
    try:
        with httpx.Client(timeout=30) as auth_client:
            state["owner"] = _auth_user(auth_client, secrets.token_hex(4), "auto")
            token = _token(auth_client, state["owner"])
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(app) as api:
            _require(api.post(
                f"{API_PREFIX}/learner/me/initialize", headers=headers,
                json={"language_codes": ["en"], "create_profile": True},
            ))
            _require(api.put(
                f"{API_PREFIX}/learner/me/language-profile", headers=headers,
                json={"learning_language": "en", "support_language": "vi"},
            ))
            imported = _require(api.post(
                f"{API_PREFIX}/learner/me/library/videos", headers=headers,
                json={"url": URL},
            ), 202)
            item = imported["item"]
            item_id = item["library_item_id"]
            saw_content_ready_learning_pending = False
            deadline = time.monotonic() + 480
            while time.monotonic() < deadline:
                item = _require(api.get(
                    f"{API_PREFIX}/learner/me/library/videos/{item_id}", headers=headers,
                ))
                if item["processing_status"] == "ready" and item["learning_status"] in {
                    "not_started", "processing",
                }:
                    saw_content_ready_learning_pending = True
                if item["processing_status"] == "failed" or item["learning_status"] in {
                    "ready", "no_content", "failed",
                }:
                    break
                time.sleep(2)
            else:
                raise RuntimeError("Automatic preparation did not reach a terminal state")
            if item["processing_status"] != "ready" or item["learning_status"] != "ready":
                raise RuntimeError(
                    f"Automatic preparation ended content={item['processing_status']} "
                    f"learning={item['learning_status']}"
                )
            transcript = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item_id}/transcript",
                headers=headers,
            ))
            occurrences = [
                (segment, occurrence)
                for segment in transcript["segments"]
                for occurrence in segment["learning_objects"]
            ]
            if not occurrences:
                raise RuntimeError("Ready video has no trusted LearningObject annotation")
            segment, occurrence = occurrences[0]
            concept = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item_id}"
                f"/learning-objects/{occurrence['learning_object_id']}/concept",
                headers=headers,
            ))
            start, end = occurrence["start_codepoint"], occurrence["end_codepoint"]
            if (segment["text"][start:end] != concept["occurrence_text"]
                    or not concept["contextual_meaning"].strip()):
                raise RuntimeError("Automatically prepared Concept context is invalid")
            print("SMOKE_RESULT " + json.dumps({
                "new_video_import": imported["command_status"],
                "content_status": item["processing_status"],
                "learning_status": item["learning_status"],
                "content_ready_before_learning": saw_content_ready_learning_pending,
                "learning_object_count": item["learning_object_count"],
                "trusted_occurrences": len(occurrences),
                "natural_concept_200": True,
                "broker": "isolated_memory_worker",
            }))
            return 0
    finally:
        worker.stop()
        thread.join(timeout=10)
        if state["owner"] is not None:
            rows = (_table("learner_videos").select("id")
                    .eq("user_id", state["owner"]["id"]).execute().data or [])
            state["library_item_ids"] = [row["id"] for row in rows]
        if not cleanup(state):
            raise RuntimeError("Disposable automatic-import learner cleanup failed")


if __name__ == "__main__":
    raise SystemExit(main())

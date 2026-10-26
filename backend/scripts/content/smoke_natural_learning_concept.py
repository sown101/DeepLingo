"""Verify naturally prepared YouTube LearningObjects through real learner Auth/API.

Creates only a disposable Auth learner and Library association. It never
seeds or deletes global Video, Concept, or LearningObject content.
"""

import argparse
import json
import logging
import secrets
from uuid import UUID

import httpx
from fastapi.testclient import TestClient

from smoke_concept_interaction import (
    API_PREFIX, _auth_user, _guard, _require, _table, _token, cleanup,
)
from app.main import app


VIDEO_ID = UUID("e50428fc-1299-4e53-bf98-3683f7dcd30f")
URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video-id", type=UUID, default=VIDEO_ID)
    parser.add_argument("--url", default=URL)
    args = parser.parse_args()
    _guard()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    state = {"owner": None, "library_item_ids": []}
    try:
        with httpx.Client(timeout=30) as auth_client:
            state["owner"] = _auth_user(auth_client, secrets.token_hex(4), "natural")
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
                json={"url": args.url},
            ), 202)
            item = imported["item"]
            if item["video_id"] != str(args.video_id) or item["processing_status"] != "ready":
                raise RuntimeError("Imported video is not the expected watch-ready global content")
            if item["learning_status"] != "ready" or item["learning_object_count"] < 1:
                raise RuntimeError("Natural learning preparation is not ready")
            transcript = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item['library_item_id']}/transcript",
                headers=headers,
            ))
            occurrences = [
                (segment, occurrence)
                for segment in transcript["segments"]
                for occurrence in segment["learning_objects"]
            ]
            if not occurrences:
                raise RuntimeError("No naturally prepared transcript annotation")
            if len(occurrences) != item["learning_object_count"]:
                raise RuntimeError("Visible annotations do not match usable enriched count")
            segment, occurrence = occurrences[0]
            concept = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item['library_item_id']}"
                f"/learning-objects/{occurrence['learning_object_id']}/concept",
                headers=headers,
            ))
            start, end = occurrence["start_codepoint"], occurrence["end_codepoint"]
            if (segment["text"][start:end] != concept["occurrence_text"]
                    or not concept["contextual_meaning"].strip()
                    or concept["support_language_code"] != "vi"):
                raise RuntimeError("Natural Concept context is not exact and learner-ready")
            hidden = {"concept_id", "sense_key", "raw_ai_diagnostics", "provider", "model", "confidence"}
            if hidden & set(concept):
                raise RuntimeError("Concept authority leaked")
            print("SMOKE_RESULT " + json.dumps({
                "import": "reused_global_video", "learning_status": item["learning_status"],
                "learning_object_count": item["learning_object_count"],
                "visible_occurrences": len(occurrences),
                "natural_occurrence": True, "concept_200": True,
                "contextual_meaning": True, "authority_leak": False,
            }))
            return 0
    finally:
        if state["owner"] is not None:
            rows = (_table("learner_videos").select("id")
                    .eq("user_id", state["owner"]["id"]).execute().data or [])
            state["library_item_ids"] = [row["id"] for row in rows]
        if not cleanup(state):
            raise RuntimeError("Disposable natural Concept smoke cleanup failed")


if __name__ == "__main__":
    raise SystemExit(main())

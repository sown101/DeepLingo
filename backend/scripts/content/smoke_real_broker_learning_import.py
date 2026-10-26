"""Guarded 6A-6C smoke through separate HTTP, Redis, and Celery processes.

Run only against the development Supabase project. This script creates a
disposable learner, never seeds global content, and retains natural public
video content after deleting the learner association and account.
"""

import argparse
import json
import logging
import secrets
import time

import httpx

from smoke_concept_interaction import (
    API_PREFIX, _auth_user, _guard, _require, _table, _token, cleanup,
)
from app.bootstrap.worker import celery_app
from app.platform.config import settings
from app.modules.content.infrastructure.sources import YouTubeContentProvider
from app.modules.content.worker.tasks import prepare_video_learning_content


def report(**fields):
    print("BROKER_SMOKE " + json.dumps(fields, sort_keys=True), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.youtube.com/watch?v=eIho2S0ZahI")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    _guard()
    if settings.ENVIRONMENT != "development":
        raise RuntimeError("This real-broker smoke is development-only")
    if not celery_app.conf.broker_url.startswith(("redis://", "rediss://")):
        raise RuntimeError("A configured external Redis broker is required")
    if celery_app.conf.task_always_eager:
        raise RuntimeError("Eager Celery execution is prohibited for this smoke")
    external_id = YouTubeContentProvider().extract_external_video_id(args.url)
    existing = (_table("videos").select("id").eq("source", "youtube")
                .eq("external_video_id", external_id).limit(1).execute().data or [])
    if existing:
        raise RuntimeError("Fixture already exists as global content; choose a fresh video")

    logging.getLogger("httpx").setLevel(logging.WARNING)
    state = {"owner": None, "library_item_ids": []}
    token = None
    try:
        with httpx.Client(timeout=30) as auth_client:
            state["owner"] = _auth_user(auth_client, secrets.token_hex(4), "broker")
            token = _token(auth_client, state["owner"])
        headers = {"Authorization": f"Bearer {token}"}
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=45) as api:
            _require(api.post(f"{API_PREFIX}/learner/me/initialize", headers=headers,
                              json={"language_codes": ["en"], "create_profile": True}))
            _require(api.put(f"{API_PREFIX}/learner/me/language-profile", headers=headers,
                             json={"learning_language": "en", "support_language": "vi"}))
            imported = _require(api.post(f"{API_PREFIX}/learner/me/library/videos",
                                         headers=headers, json={"url": args.url}), 202)
            item = imported["item"]
            item_id, video_id = item["library_item_id"], item["video_id"]
            state["library_item_ids"].append(item_id)
            report(phase="import", command_status=imported["command_status"],
                   video_id=video_id, content=item["processing_status"],
                   learning=item["learning_status"])
            seen = set()
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                item = _require(api.get(f"{API_PREFIX}/learner/me/library/videos/{item_id}",
                                        headers=headers))
                status = (item["processing_status"], item["learning_status"])
                if status not in seen:
                    seen.add(status)
                    report(phase="state", content=status[0], learning=status[1],
                           usable_count=item["learning_object_count"])
                if status[0] == "failed" or status[1] in {"ready", "no_content", "failed"}:
                    break
                time.sleep(2)
            else:
                raise RuntimeError("Timed out waiting for broker-backed preparation")
            if item["processing_status"] != "ready" or item["learning_status"] != "ready":
                raise RuntimeError(f"Unexpected terminal state: {status}")
            if item["learning_object_count"] < 1:
                raise RuntimeError("Ready video has no usable LearningObjects")

            tracks = (_table("video_transcripts").select("id").eq("video_id", video_id)
                      .eq("is_original", True).execute().data or [])
            if len(tracks) != 1:
                raise RuntimeError("Expected one persisted original transcript")
            segments = (_table("transcript_segments").select("id")
                        .eq("transcript_id", tracks[0]["id"]).execute().data or [])
            if not segments:
                raise RuntimeError("No persisted transcript segments")
            objects = (_table("learning_objects")
                       .select("id,concept_id,transcript_segment_id,start_codepoint,end_codepoint,evidence_text,raw_ai_diagnostics")
                       .eq("video_id", video_id).execute().data or [])
            if not objects:
                raise RuntimeError("No natural LearningObjects persisted")
            report(phase="persisted", transcript_segments=len(segments),
                   raw_learning_objects=len(objects), usable_count=item["learning_object_count"])

            transcript = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item_id}/transcript", headers=headers))
            occurrences = [(segment, occurrence)
                           for segment in transcript["segments"]
                           for occurrence in segment["learning_objects"]]
            if not occurrences:
                raise RuntimeError("No visible trusted occurrence")
            segment, occurrence = occurrences[0]
            start, end = occurrence["start_codepoint"], occurrence["end_codepoint"]
            bound = next((row for row in objects
                          if row["id"] == occurrence["learning_object_id"]), None)
            if not bound or not bound["concept_id"] or not bound["transcript_segment_id"]:
                raise RuntimeError("Natural occurrence is not Concept and transcript bound")
            if (segment["segment_id"] != bound["transcript_segment_id"]
                    or segment["text"][start:end] != bound["evidence_text"]):
                raise RuntimeError("Occurrence span is not source-exact")
            diagnostics = bound["raw_ai_diagnostics"] or {}
            if not (diagnostics.get("enrichment") or
                    (diagnostics.get("enrichments") or {}).get("vi")):
                raise RuntimeError("Natural occurrence has no prepared enrichment")
            concept = _require(api.get(
                f"{API_PREFIX}/learner/me/library/videos/{item_id}"
                f"/learning-objects/{occurrence['learning_object_id']}/concept",
                headers=headers))
            if (not concept["contextual_meaning"].strip()
                    or not (concept.get("explanation") or "").strip()
                    or concept["source_segment_text"] != segment["text"]
                    or concept["occurrence_text"] != segment["text"][start:end]):
                raise RuntimeError("Natural Concept response lacks exact source context")
            report(phase="concept", http_status=200, trusted_occurrences=len(occurrences),
                   contextual_meaning=True, explanation=True, source_context=True)

            before = len(objects)
            duplicate = prepare_video_learning_content.delay(video_id)
            report(phase="duplicate_sent", task_id=duplicate.id)
            time.sleep(8)
            after = (_table("learning_objects").select("id").eq("video_id", video_id)
                     .execute().data or [])
            if len(after) != before:
                raise RuntimeError("Duplicate delivery changed LearningObject count")
            report(phase="duplicate_checked", before=before, after=len(after))
            report(phase="passed", video_id=video_id, learning_status="ready")
            return 0
    finally:
        if token:
            try:
                with httpx.Client(timeout=30) as auth_client:
                    auth_client.post(f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/logout?scope=global",
                                     headers={"apikey": settings.SUPABASE_KEY,
                                              "Authorization": f"Bearer {token}"})
            except httpx.HTTPError:
                pass
        if state["owner"] is not None:
            rows = (_table("learner_videos").select("id")
                    .eq("user_id", state["owner"]["id"]).execute().data or [])
            state["library_item_ids"] = [row["id"] for row in rows]
        completed = cleanup(state)
        report(phase="cleanup", completed=completed)
        if not completed:
            raise RuntimeError("Disposable learner cleanup failed")


if __name__ == "__main__":
    raise SystemExit(main())

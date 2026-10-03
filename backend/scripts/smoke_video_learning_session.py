"""Guarded natural-content 6A-7 smoke; no Concept/ReviewState fixture seeding."""

import json
import logging
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smoke_concept_interaction import (  # noqa: E402
    API_PREFIX, _auth_user, _guard, _require, _table, _token, cleanup,
)
from app.core.config import settings  # noqa: E402


VIDEO_URL = "https://www.youtube.com/watch?v=arj7oStGLkU"
VIDEO_ID = "f9c4c2ee-6a4d-4354-86a3-f24b908c0d27"


class TransientAuthClient(httpx.Client):
    """Bounded retry for intermittent development Auth/DB gateway failures."""

    def request(self, method, url, **kwargs):
        path = str(url)
        safe_start_or_next = (
            "/learning-sessions" in path or "/video-learning-sessions/" in path
            or path.endswith("/assess") or "/review-queue" in path
        )
        for retry in range(4):
            response = super().request(method, url, **kwargs)
            transient = response.status_code == 401 or (
                response.status_code == 503 and safe_start_or_next
            ) or (response.status_code == 500 and (
                path.endswith("/assess") or (method.upper() == "GET" and "/review-queue" in path)
            ))
            if not transient or retry == 3:
                return response
            time.sleep(2 * (retry + 1))


def report(**fields):
    print("VIDEO_SESSION_SMOKE " + json.dumps(fields, sort_keys=True), flush=True)


def main() -> int:
    _guard()
    if settings.ENVIRONMENT != "development" or settings.AI_PROVIDER != "openrouter":
        raise RuntimeError("This natural-content smoke requires the qualified development provider")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    state = {"owner": None, "library_item_ids": []}
    token = None
    try:
        with httpx.Client(timeout=30) as auth_client:
            state["owner"] = _auth_user(auth_client, secrets.token_hex(4), "video-session")
            token = _token(auth_client, state["owner"])
        user_id = state["owner"]["id"]
        headers = {"Authorization": f"Bearer {token}"}

        def refresh_token():
            nonlocal token
            for retry in range(4):
                try:
                    with httpx.Client(timeout=30) as auth_client:
                        token = _token(auth_client, state["owner"])
                    headers["Authorization"] = f"Bearer {token}"
                    return
                except (httpx.HTTPError, RuntimeError):
                    if retry == 3:
                        raise
                    time.sleep(2 * (retry + 1))

        with TransientAuthClient(base_url="http://127.0.0.1:8000", timeout=75) as api:
            _require(api.post(f"{API_PREFIX}/learner/me/initialize", headers=headers,
                              json={"language_codes": ["en"], "create_profile": True}))
            _require(api.put(f"{API_PREFIX}/learner/me/language-profile", headers=headers,
                             json={"learning_language": "en", "support_language": "vi"}))
            imported = _require(api.post(f"{API_PREFIX}/learner/me/library/videos", headers=headers,
                                         json={"url": VIDEO_URL}), 202)
            item = imported["item"]
            if item["video_id"] != VIDEO_ID or item["learning_status"] != "ready":
                raise RuntimeError("Existing natural video was not learning-ready")
            item_id = item["library_item_id"]
            state["library_item_ids"].append(item_id)
            report(phase="library", learning=item["learning_status"], usable=item["learning_object_count"])

            path = f"{API_PREFIX}/learner/me/library/videos/{item_id}/learning-sessions"
            def start_with_transport_retry(_):
                for attempt in range(2):
                    response = api.post(path, headers=headers)
                    if response.status_code != 503 or attempt == 1:
                        return response
                    time.sleep(2)

            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(start_with_transport_retry, range(2)))
            starts = [_require(response) for response in responses]
            if starts[0]["session_id"] != starts[1]["session_id"]:
                raise RuntimeError("Double tap created duplicate video sessions")
            if starts[0]["activity_count"] < 2:
                raise RuntimeError("Default video practice did not select multiple activities")
            session_id = starts[0]["session_id"]
            persisted_sessions = (_table("learning_sessions").select("id,goal")
                                  .eq("user_id", user_id).eq("type", "practice").execute().data or [])
            matching = [row for row in persisted_sessions if (row["goal"] or {}).get("video_id") == VIDEO_ID]
            if len(matching) != 1 or matching[0]["id"] != session_id:
                raise RuntimeError("Double tap did not preserve one durable video session")
            persisted_activities = (_table("session_activities").select("id,position")
                                    .eq("session_id", session_id).execute().data or [])
            if (len(persisted_activities) != starts[0]["activity_count"]
                    or len({row["position"] for row in persisted_activities}) != len(persisted_activities)):
                raise RuntimeError("Double tap duplicated or misordered SessionActivities")
            resumed = _require(api.post(path, headers=headers))
            if resumed["session_id"] != session_id or resumed["created"]:
                raise RuntimeError("Timeout retry did not resume the same active session")
            initial_states = (_table("review_states").select("id").eq("user_id", user_id)
                              .execute().data or [])
            if initial_states:
                raise RuntimeError("Session start created ReviewState before assessment")
            report(phase="start", same_session=True, activities=starts[0]["activity_count"])

            seen_concepts = set()
            seen_activity_types = set()
            for position in range(starts[0]["activity_count"]):
                next_result = None
                for materialization_attempt in range(4):
                    refresh_token()
                    next_result = _require(api.get(
                        f"{API_PREFIX}/learner/me/video-learning-sessions/{session_id}/next",
                        headers=headers,
                    ))
                    if next_result["status"] != "materialization_failed":
                        break
                    report(phase="materialization_retry", position=position + 1,
                           attempt=materialization_attempt + 1)
                    time.sleep(5 * (materialization_attempt + 1))
                if next_result["status"] != "active" or not next_result.get("current_activity"):
                    raise RuntimeError(f"Activity {position + 1} was not executable: {next_result['status']}")
                delivered = next_result["current_activity"]["activity"]
                activity_id = delivered["session_activity_id"]
                activity_type = delivered["activity_type"]
                seen_activity_types.add(activity_type)
                if "expected_response" in json.dumps(next_result).casefold():
                    raise RuntimeError("Next response exposed expected-response authority")
                row = (_table("session_activities").select("concept_id,expected_response_payload")
                       .eq("id", activity_id).limit(1).execute().data or [])[0]
                seen_concepts.add(row["concept_id"])
                if activity_type == "mcq":
                    correct = row["expected_response_payload"]["correct_option"]
                    response = {"selected_option": (correct + 1) % 4}
                elif activity_type in {"cloze", "dictation"}:
                    response = {"text": "deliberately incorrect smoke response"}
                else:
                    raise RuntimeError("Video practice selected an unsupported activity")
                refresh_token()
                attempt_id = None
                for submission in range(3):
                    attempted_response = api.post(
                        f"{API_PREFIX}/learner/me/session-activities/{activity_id}/attempts",
                        headers=headers, json={"submission_id": str(uuid4()), "raw_response": response},
                    )
                    if attempted_response.status_code == 200:
                        attempt_id = _require(attempted_response)["attempt"]["attempt_id"]
                        break
                    if attempted_response.status_code not in {500, 503}:
                        _require(attempted_response)
                    existing = (_table("attempts").select("id").eq("user_id", user_id)
                                .eq("activity_id", activity_id).limit(1).execute().data or [])
                    if existing:
                        attempt_id = existing[0]["id"]
                        report(phase="attempt_reconciled", position=position + 1)
                        break
                    report(phase="attempt_retry", position=position + 1, attempt=submission + 1)
                    time.sleep(3 * (submission + 1))
                if attempt_id is None:
                    raise RuntimeError("Attempt submission was unavailable after bounded reconciliation")
                refresh_token()
                assessment = _require(api.post(
                    f"{API_PREFIX}/learner/me/attempts/{attempt_id}/assess", headers=headers,
                ))
                if assessment["status"] != "assessed":
                    raise RuntimeError("First-learning attempt was not assessed")
                if position == 0:
                    assessment_rows = (_table("assessments").select("id")
                                       .eq("attempt_id", attempt_id).limit(2).execute().data or [])
                    if len(assessment_rows) != 1:
                        raise RuntimeError("Assessment did not persist exactly one authoritative row")
                    assessment_id = assessment_rows[0]["id"]
                    applications_before = (_table("assessment_applications").select("id,status")
                                           .eq("assessment_id", assessment_id)
                                           .eq("user_id", user_id).execute().data or [])
                    if len(applications_before) != 1:
                        raise RuntimeError("Assessment application was not applied exactly once")
                    state_row = (_table("review_states").select("*")
                                 .eq("user_id", user_id).eq("concept_id", row["concept_id"])
                                 .limit(1).execute().data or [])[0]
                    first_events = (_table("review_events").select("id,assessment_id")
                                    .eq("review_state_id", state_row["id"]).execute().data or [])
                    mastery_before = (_table("concept_mastery").select("*")
                                      .eq("user_id", user_id).eq("concept_id", row["concept_id"])
                                      .execute().data or [])
                    skills_before = (_table("learner_skill_states").select("*")
                                     .eq("user_id", user_id).execute().data or [])
                    refresh_token()
                    _require(api.post(
                        f"{API_PREFIX}/learner/me/attempts/{attempt_id}/assess", headers=headers,
                    ))
                    after_state = (_table("review_states").select("*")
                                   .eq("id", state_row["id"]).limit(1).execute().data or [])[0]
                    after_events = (_table("review_events").select("id,assessment_id")
                                    .eq("review_state_id", state_row["id"]).execute().data or [])
                    after_applications = (_table("assessment_applications").select("id,status")
                                          .eq("assessment_id", assessment_id)
                                          .eq("user_id", user_id).execute().data or [])
                    mastery_after = (_table("concept_mastery").select("*")
                                     .eq("user_id", user_id).eq("concept_id", row["concept_id"])
                                     .execute().data or [])
                    skills_after = (_table("learner_skill_states").select("*")
                                    .eq("user_id", user_id).execute().data or [])
                    if (after_state != state_row or after_events != first_events
                            or len(after_events) > 1 or after_applications != applications_before
                            or mastery_after != mastery_before or skills_after != skills_before):
                        raise RuntimeError("Assessment replay duplicated an application, learning update, or FSRS transition")
                    report(phase="first_review", state_version=after_state["version"],
                           event_count=len(after_events), application_count=len(after_applications),
                           mastery_idempotent=True, skills_idempotent=True, retry_idempotent=True)
                report(phase="assessed", position=position + 1, activity_type=activity_type,
                       outcome=assessment["outcome"])

            refresh_token()
            finished = _require(api.get(
                f"{API_PREFIX}/learner/me/video-learning-sessions/{session_id}/next", headers=headers,
            ))
            if finished["status"] != "completed" or finished["completed_count"] != finished["activity_count"]:
                raise RuntimeError("Server did not complete the learning session")
            session_rows = (_table("learning_sessions").select("status")
                            .eq("id", session_id).eq("user_id", user_id).limit(1).execute().data or [])
            if len(session_rows) != 1 or session_rows[0]["status"] != "completed":
                raise RuntimeError("Database does not contain completed authoritative session state")
            if seen_activity_types != {"cloze", "dictation"}:
                raise RuntimeError("The uncapped deterministic Product V1 policy did not execute CLOZE and DICTATION")
            mastery = (_table("concept_mastery").select("concept_id").eq("user_id", user_id)
                       .in_("concept_id", list(seen_concepts)).execute().data or [])
            skills = (_table("learner_skill_states").select("skill").eq("user_id", user_id)
                      .execute().data or [])
            states = (_table("review_states").select("id,due_at").eq("user_id", user_id)
                      .execute().data or [])
            if not mastery or not skills or not states:
                raise RuntimeError("Assessed activity did not feed mastery, skill, and ReviewState")
            report(phase="complete", activity_count=finished["activity_count"],
                   activity_types=sorted(seen_activity_types), session_status=session_rows[0]["status"],
                   mastery_count=len(mastery), skill_count=len(skills), review_state_count=len(states))

            deadline = time.monotonic() + 180
            queue_visible = False
            while time.monotonic() < deadline:
                queue_response = api.get(
                    f"{API_PREFIX}/learner/me/review-queue?max_items=50&target_language_code=en",
                    headers=headers,
                )
                if queue_response.status_code in {500, 503}:
                    report(phase="queue_retry", status=queue_response.status_code)
                    time.sleep(5)
                    continue
                queue = _require(queue_response)
                queue_visible = any(item["concept_id"] in seen_concepts for item in queue["preview"])
                if queue_visible:
                    break
                time.sleep(5)
            if not queue_visible:
                raise RuntimeError("First-learning ReviewState did not reach the review queue")
            report(phase="passed", queue_visible=True, distinct_concepts=len(seen_concepts))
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
        completed = False
        for cleanup_attempt in range(4):
            completed = cleanup(state)
            if completed:
                break
            time.sleep(3 * (cleanup_attempt + 1))
        report(phase="cleanup", completed=completed)
        if not completed:
            raise RuntimeError("Disposable learner cleanup failed")


if __name__ == "__main__":
    raise SystemExit(main())

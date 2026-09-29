"""WEB-7R backend-independence probe.

Uses ONLY existing authenticated learner APIs (no React, no seeding of
learner authority) to:
  1. onboard a disposable learner (en/vi),
  2. import the shared prepared video and start a practice session,
  3. submit + assess attempts until server-reported completion,
  4. start a review session and capture the exact materialization failure
     evidence: HTTP status, learner-safe response messages, and status.

Credentials come from the guarded e2e_learner.py state file. Read-only with
respect to backend code; writes only through real learner APIs.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time

from uuid import uuid4

import httpx

text = io.open("backend/.env", encoding="utf-8", errors="replace").read()


def grab(name: str) -> str:
    m = re.search(rf"^{name}=(.*)$", text, re.M)
    return m.group(1).strip().strip('"') if m else ""


state_path = sys.argv[1]
state = json.loads(io.open(state_path, encoding="utf-8").read())
API = "http://localhost:8000/api/v1/v3"
IMPORT_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"

with httpx.Client(timeout=120) as c:
    r = c.post(
        f"{grab('SUPABASE_URL').rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": grab("SUPABASE_KEY")},
        json={"email": state["email"], "password": state["password"]},
    )
    token = r.json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    # 1. onboard
    assert c.post(f"{API}/learner/me/initialize", json={"language_codes": ["en"], "create_profile": True}, headers=h).status_code == 200
    prof = c.put(f"{API}/learner/me/language-profile", json={"learning_language": "en", "support_language": "vi"}, headers=h).json()
    print(json.dumps({"onboarded": prof.get("is_complete")}))

    # 2. import shared prepared video
    imported = c.post(f"{API}/learner/me/library/videos", json={"url": IMPORT_URL}, headers=h)
    item = imported.json()["item"]
    lib_id = item["library_item_id"]
    for _ in range(30):
        detail = c.get(f"{API}/learner/me/library/videos/{lib_id}", headers=h).json()
        if detail["processing_status"] == "ready" and detail["learning_status"] == "ready":
            break
        time.sleep(4)
    print(json.dumps({"library": detail["processing_status"], "learning": detail["learning_status"]}))

    # 3. practice to completion (server-selected CLOZE/DICTATION only)
    started = c.post(f"{API}/learner/me/library/videos/{lib_id}/learning-sessions", json={}, headers=h).json()
    sid = started["session_id"]
    print(json.dumps({"practice_session": sid, "activity_count": started["activity_count"]}))
    for _ in range(10):
        nxt = c.get(f"{API}/learner/me/video-learning-sessions/{sid}/next", headers=h).json()
        if nxt["status"] == "completed":
            print(json.dumps({"practice": "completed", "completed": nxt["completed_count"]}))
            break
        activity = (nxt.get("current_activity") or {}).get("activity") or {}
        a_type = activity.get("activity_type")
        sa_id = activity.get("session_activity_id")
        if not sa_id:
            print(json.dumps({"practice_next_status": nxt["status"], "messages": nxt.get("messages")}))
            break
        answer = {"submission_id": str(uuid4()), "raw_response": {"text": "me at the zoo"}}
        attempt = c.post(f"{API}/learner/me/session-activities/{sa_id}/attempts", json=answer, headers=h).json()
        attempt_id = attempt["attempt"]["attempt_id"]
        feedback = c.post(f"{API}/learner/me/attempts/{attempt_id}/assess", json={}, headers=h)
        print(json.dumps({"activity": a_type, "attempt": attempt_id[:8], "assess_status": feedback.status_code,
                          "feedback": feedback.json().get("outcome")}))
    # review states created by practice
    queue = c.get(f"{API}/learner/me/review-queue?max_items=1", headers=h).json()
    print(json.dumps({"review_queue": queue}))

    # 4. review start-or-resume + exact materialization failure capture
    t0 = time.time()
    rs = c.post(f"{API}/learner/me/review-sessions", json={"max_items": 10}, headers=h)
    elapsed = round(time.time() - t0, 1)
    body = rs.json()
    print(json.dumps({"review_start_http": rs.status_code, "elapsed_s": elapsed,
                      "status": body.get("status"), "messages": body.get("messages"),
                      "progress": body.get("progress")}))
    session = body.get("session") or {}
    rsid = session.get("id")
    if body.get("status") in ("active", "materialization_failed") and rsid:
        t0 = time.time()
        nxt = c.get(f"{API}/learner/me/review-sessions/{rsid}/next", headers=h)
        elapsed = round(time.time() - t0, 1)
        nb = nxt.json()
        current = (nb.get("current_activity") or {}).get("activity") or {}
        print(json.dumps({"review_next_http": nxt.status_code, "elapsed_s": elapsed,
                          "status": nb.get("status"), "messages": nb.get("messages"),
                          "activity_type": current.get("activity_type"),
                          "completed": nb.get("completed_count"), "total": nb.get("activity_count")}))

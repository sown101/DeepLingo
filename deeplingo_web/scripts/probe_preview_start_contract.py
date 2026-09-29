"""WEB-8D — instrumented preview→start contract probe (API level).

For a fresh disposable learner with freshly created ReviewStates:
  1. poll GET /learner/me/review-queue?max_items=1 every 3 s for ~150 s,
     printing UTC timestamp + available/due/overdue counts;
  2. the moment available_count > 0, IMMEDIATELY POST /review-sessions
     (max_items=10) and print HTTP status + learner-safe body;
  3. then GET /review-sessions/{id}/next to show what the server delivered.

This isolates the preview→start contract from the Web UI entirely.
KEEP_LEARNER semantics: state file kept for DB inspection.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
from datetime import datetime, timezone

from uuid import uuid4

import httpx

text = io.open("backend/.env", encoding="utf-8", errors="replace").read()


def grab(name: str) -> str:
    m = re.search(rf"^{name}=(.*)$", text, re.M)
    return m.group(1).strip().strip('"') if m else ""


state = json.loads(io.open(sys.argv[1], encoding="utf-8").read())
API = "http://localhost:8000/api/v1/v3"
IMPORT_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3]


with httpx.Client(timeout=120) as c:
    r = c.post(
        f"{grab('SUPABASE_URL').rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": grab("SUPABASE_KEY")},
        json={"email": state["email"], "password": state["password"]},
    )
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # onboard + import + practice (creates the ReviewStates)
    assert c.post(f"{API}/learner/me/initialize", json={"language_codes": ["en"], "create_profile": True}, headers=h).status_code == 200
    c.put(f"{API}/learner/me/language-profile", json={"learning_language": "en", "support_language": "vi"}, headers=h)
    lib_id = c.post(f"{API}/learner/me/library/videos", json={"url": IMPORT_URL}, headers=h).json()["item"]["library_item_id"]
    for _ in range(40):
        d = c.get(f"{API}/learner/me/library/videos/{lib_id}", headers=h).json()
        if d["processing_status"] == "ready" and d["learning_status"] == "ready":
            break
        time.sleep(4)
    started = c.post(f"{API}/learner/me/library/videos/{lib_id}/learning-sessions", json={}, headers=h).json()
    psid = started["session_id"]
    print(f"[{utc()}] practice session {psid} activities={started['activity_count']}")
    for _ in range(15):
        nxt = c.get(f"{API}/learner/me/video-learning-sessions/{psid}/next", headers=h).json()
        if nxt["status"] == "completed":
            print(f"[{utc()}] practice completed ({nxt['completed_count']}/{nxt['activity_count']})")
            break
        activity = (nxt.get("current_activity") or {}).get("activity") or {}
        sa_id = activity.get("session_activity_id")
        if not sa_id:
            print(f"[{utc()}] unexpected practice next status: {nxt['status']}")
            break
        attempt = c.post(f"{API}/learner/me/session-activities/{sa_id}/attempts",
                         json={"submission_id": str(uuid4()), "raw_response": {"text": "elephants"}}, headers=h).json()
        fb = c.post(f"{API}/learner/me/attempts/{attempt['attempt']['attempt_id']}/assess", json={}, headers=h).json()
        print(f"[{utc()}] practiced {activity.get('activity_type')} -> {fb.get('outcome')}")

    # 1. poll preview until available, printing every response
    first_available = None
    poll_start = time.time()
    while time.time() - poll_start < 150:
        q = c.get(f"{API}/learner/me/review-queue?max_items=1", headers=h).json()
        print(f"[{utc()}] preview available={q['available_count']} due={q['due_count']} overdue={q['overdue_count']} new={q['new_count']}")
        if q["available_count"] > 0:
            first_available = q
            break
        time.sleep(3)

    if first_available is None:
        print(f"[{utc()}] preview never became available within 150s")
        sys.exit(0)

    # 2. immediate start — capture status + body
    t0 = time.time()
    start_resp = c.post(f"{API}/learner/me/review-sessions", json={"max_items": 10}, headers=h)
    body = start_resp.json()
    print(f"[{utc()}] START POST /learner/me/review-sessions -> HTTP {start_resp.status_code} in {time.time()-t0:.1f}s")
    print(json.dumps({"status": body.get("status"), "messages": body.get("messages"),
                      "session": (body.get("session") or {}).get("id"),
                      "progress": body.get("progress")}, default=str))

    # 3. what the server delivers next
    sid = (body.get("session") or {}).get("id")
    if body.get("status") == "active" and sid:
        nxt = c.get(f"{API}/learner/me/review-sessions/{sid}/next", headers=h).json()
        activity = (nxt.get("current_activity") or {}).get("activity") or {}
        print(f"[{utc()}] next status={nxt.get('status')} activity={activity.get('activity_type')} messages={nxt.get('messages')}")

"""WEB-7R prep — onboard + import + practice for a disposable learner.

Stops BEFORE the review leg so the due review items are left for the real
React UI runtime proof. Uses only real learner APIs; no authority seeding.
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


state = json.loads(io.open(sys.argv[1], encoding="utf-8").read())
API = "http://localhost:8000/api/v1/v3"
IMPORT_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"

with httpx.Client(timeout=120) as c:
    r = c.post(
        f"{grab('SUPABASE_URL').rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": grab("SUPABASE_KEY")},
        json={"email": state["email"], "password": state["password"]},
    )
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    assert c.post(f"{API}/learner/me/initialize", json={"language_codes": ["en"], "create_profile": True}, headers=h).status_code == 200
    prof = c.put(f"{API}/learner/me/language-profile", json={"learning_language": "en", "support_language": "vi"}, headers=h).json()
    print(json.dumps({"onboarded": prof.get("is_complete")}))

    imported = c.post(f"{API}/learner/me/library/videos", json={"url": IMPORT_URL}, headers=h)
    lib_id = imported.json()["item"]["library_item_id"]
    for _ in range(30):
        detail = c.get(f"{API}/learner/me/library/videos/{lib_id}", headers=h).json()
        if detail["processing_status"] == "ready" and detail["learning_status"] == "ready":
            break
        time.sleep(4)
    print(json.dumps({"library": detail["processing_status"], "learning": detail["learning_status"]}))

    started = c.post(f"{API}/learner/me/library/videos/{lib_id}/learning-sessions", json={}, headers=h).json()
    sid = started["session_id"]
    print(json.dumps({"practice_session": sid, "activity_count": started["activity_count"]}))
    for _ in range(10):
        nxt = c.get(f"{API}/learner/me/video-learning-sessions/{sid}/next", headers=h).json()
        if nxt["status"] == "completed":
            print(json.dumps({"practice": "completed", "completed": nxt["completed_count"]}))
            break
        activity = (nxt.get("current_activity") or {}).get("activity") or {}
        sa_id = activity.get("session_activity_id")
        if not sa_id:
            raise SystemExit(f"unexpected next status {nxt['status']}")
        attempt = c.post(f"{API}/learner/me/session-activities/{sa_id}/attempts",
                         json={"submission_id": str(uuid4()), "raw_response": {"text": "elephants"}}, headers=h).json()
        attempt_id = attempt["attempt"]["attempt_id"]
        fb = c.post(f"{API}/learner/me/attempts/{attempt_id}/assess", json={}, headers=h).json()
        print(json.dumps({"activity": activity.get("activity_type"), "outcome": fb.get("outcome")}))

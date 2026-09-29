"""WEB-7R review leg reproduction — captures exact materialization failure."""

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

with httpx.Client(timeout=120) as c:
    r = c.post(
        f"{grab('SUPABASE_URL').rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": grab("SUPABASE_KEY")},
        json={"email": state["email"], "password": state["password"]},
    )
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    queue = c.get(f"{API}/learner/me/review-queue?max_items=1", headers=h).json()
    print(json.dumps({"review_queue": {k: queue[k] for k in ("available_count", "due_count", "overdue_count", "new_count")}}))

    t0 = time.time()
    rs = c.post(f"{API}/learner/me/review-sessions", json={"max_items": 10}, headers=h)
    body = rs.json()
    print(json.dumps({"review_start_http": rs.status_code, "elapsed_s": round(time.time() - t0, 1),
                      "status": body.get("status"), "messages": body.get("messages"),
                      "progress": body.get("progress")}))
    rsid = (body.get("session") or {}).get("id")
    if not rsid:
        raise SystemExit(0)

    # /next — materializes lazily
    for round_no in range(1, 6):
        t0 = time.time()
        nxt = c.get(f"{API}/learner/me/review-sessions/{rsid}/next", headers=h)
        nb = nxt.json()
        current = (nb.get("current_activity") or {}).get("activity") or {}
        print(json.dumps({"next_round": round_no, "http": nxt.status_code,
                          "elapsed_s": round(time.time() - t0, 1), "status": nb.get("status"),
                          "messages": nb.get("messages"), "activity_type": current.get("activity_type"),
                          "execution": current.get("execution"),
                          "completed": nb.get("completed_count"), "total": nb.get("activity_count")}))
        if nb.get("status") == "materialization_failed":
            sys.exit(0)
        if nb.get("status") == "completed":
            sys.exit(0)
        sa_id = current.get("session_activity_id")
        a_type = current.get("activity_type")
        if not sa_id:
            sys.exit(0)
        answer = {"submission_id": str(uuid4()), "raw_response": {"selected_option": 0} if a_type == "mcq" else {"text": "me at the zoo"}}
        attempt = c.post(f"{API}/learner/me/session-activities/{sa_id}/attempts", json=answer, headers=h).json()
        attempt_id = attempt["attempt"]["attempt_id"]
        fb = c.post(f"{API}/learner/me/attempts/{attempt_id}/assess", json={}, headers=h)
        print(json.dumps({"submitted": a_type, "attempt": attempt_id[:8], "assess_http": fb.status_code,
                          "feedback": fb.json()}))

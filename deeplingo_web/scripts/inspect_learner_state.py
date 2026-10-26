"""Guarded service-role READ-ONLY inspection of a disposable learner's rows.

Never mutates learner authority; used to verify persisted session, attempt,
assessment, and review-update authority after the runtime proof.
"""

from __future__ import annotations

import io
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for candidate in (ROOT, BACKEND):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.platform.config import settings  # noqa: E402
from app.platform.supabase import supabase_service  # noqa: E402


def guard() -> None:
    if settings.ENVIRONMENT != "development":
        raise RuntimeError("requires development")
    if os.getenv("ALLOW_TEST_SEEDING", "").strip().casefold() != "true":
        raise RuntimeError("Set ALLOW_TEST_SEEDING=true")
    ref = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    expected = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "").strip()
    if not expected or not secrets.compare_digest(ref, expected):
        raise RuntimeError("project ref mismatch")


guard()
user_id = sys.argv[1]


def t(name):
    return supabase_service.schema("v3").table(name)


def rows(name, col="user_id"):
    return t(name).select("*").eq(col, user_id).execute().data or []


sessions = rows("learning_sessions")
session_ids = [r["id"] for r in sessions]
activities = []
for sid in session_ids:
    for r in t("session_activities").select("*").eq("session_id", sid).execute().data or []:
        activities.append(r)
activity_ids = [a["id"] for a in activities] or ["00000000-0000-0000-0000-000000000000"]
attempts = (
    t("attempts").select("*").in_("activity_id", activity_ids).execute().data or []
)
attempt_ids = [a["id"] for a in attempts] or ["00000000-0000-0000-0000-000000000000"]
assessments = (
    t("assessments").select("*").in_("attempt_id", attempt_ids).execute().data or []
)

report = {
    "review_sessions": [
        {k: r.get(k) for k in ("id", "type", "status", "language_code", "created_at")}
        for r in sessions
    ],
    "session_activities": [
        {k: r.get(k) for k in ("id", "session_id", "activity_type", "status", "review_origin", "review_mode", "position")}
        for r in activities
    ],
    "attempts": [
        {k: r.get(k) for k in ("id", "activity_id", "attempt_number", "status", "submitted_at")}
        for r in attempts
    ],
    "assessments": [
        {k: r.get(k) for k in ("id", "attempt_id", "assessor_type", "overall_score", "assessed_at")}
        for r in assessments
    ],
    "review_states": [
        {k: r.get(k) for k in ("id", "concept_id", "review_mode", "fsrs_state", "due_at", "version")}
        for r in rows("review_states")
    ],
    "review_materializations": [
        {k: r.get(k) for k in ("id", "review_mode", "activity_type", "status", "failure_reason", "learning_session_id")}
        for r in rows("review_materializations")
    ],
    "assessment_applications": [
        {k: r.get(k) for k in ("id", "assessment_id", "applied_at")}
        for r in rows("assessment_applications")
    ],
    "review_events": ([
        {k: r.get(k) for k in ("id", "review_mode", "rating", "reviewed_at")}
        for r in t("review_events").select("*").in_("review_state_id", [s["id"] for s in rows("review_states")] or ["00000000-0000-0000-0000-000000000000"]).execute().data or []
    ]),
    "concept_mastery": [
        {k: r.get(k) for k in ("concept_id", "state", "sample_count")}
        for r in rows("concept_mastery")
    ],
}
print(json.dumps(report, indent=1, default=str))

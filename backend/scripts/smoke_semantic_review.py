"""Destructive development-only smoke for the DB-backed semantic review loop.

Run from the backend repository root with both guards set::

    ALLOW_TEST_SEEDING=true
    SMOKE_EXPECTED_SUPABASE_PROJECT_REF=<development-project-ref>

The script never prints credentials, JWTs, email addresses, or persistent IDs.
Fixtures are labeled ``DEV_SMOKE`` and removed in a ``finally`` block.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.api.routers.v3_mastery import (  # noqa: E402
    get_mastery_evidence_service,
)
from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from app.domain.services.occurrence_spans import resolve_occurrence_span  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai.providers import OpenAICompatibleLLMProvider  # noqa: E402


API_PREFIX = f"{settings.API_V1_STR}/v3"
FORBIDDEN_EXECUTION_KEYS = {
    "semantic_target",
    "contextual_meaning",
    "reference_translation",
    "expected_response_payload",
    "review_state_id",
    "source_review_state_version",
    "fsrs",
    "llm",
    "rubric",
    "confidence",
    "provider_diagnostics",
}


@dataclass(frozen=True)
class FixtureSpec:
    label: str
    canonical_text: str
    target_text: str
    source_text: str
    contextual_meaning: str
    reference_translation: str
    sense_key: str
    concept_type: str = "phrasal_verb"
    normalized_text: str | None = None


@dataclass
class Fixture:
    spec: FixtureSpec
    concept_id: UUID
    video_id: UUID
    transcript_id: UUID
    segment_id: UUID
    learning_object_id: UUID
    review_state_id: UUID


def _guard() -> str:
    environment = (settings.ENVIRONMENT or "").strip().casefold()
    if environment == "production":
        raise RuntimeError("Refusing semantic smoke in production")
    if environment not in {"development", "dev", "local", "staging"}:
        raise RuntimeError("Semantic smoke requires an explicit non-production environment")
    if os.getenv("ALLOW_TEST_SEEDING", "").strip().casefold() != "true":
        raise RuntimeError("Set ALLOW_TEST_SEEDING=true to authorize development fixtures")
    hostname = urlparse(settings.SUPABASE_URL).hostname or ""
    project_ref = hostname.split(".")[0]
    expected_ref = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "").strip()
    if not expected_ref or not secrets.compare_digest(project_ref, expected_ref):
        raise RuntimeError("Configured Supabase project does not match the explicit smoke target")
    if supabase_service is None:
        raise RuntimeError("Supabase service client is not configured")
    if not settings.SUPABASE_KEY or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Supabase client and service-role credentials are required")
    if not settings.AI_API_KEY and not settings.GEMINI_API_KEY:
        raise RuntimeError("Real semantic provider credentials are required")
    return project_ref


def _headers(key: str, token: str | None = None, *, profile: str | None = None) -> dict[str, str]:
    headers = {"apikey": key, "Authorization": f"Bearer {token or key}"}
    if profile:
        headers["Accept-Profile"] = profile
        headers["Content-Profile"] = profile
    return headers


def _require_response(response, expected: int = 200) -> dict[str, Any]:
    if response.status_code != expected:
        detail = response.text[:500]
        raise RuntimeError(f"API request failed ({response.status_code}): {detail}")
    if not response.content:
        return {}
    return response.json()


def _table(name: str):
    return supabase_service.schema("v3").table(name)


def _rows(query) -> list[dict[str, Any]]:
    return query.execute().data or []


def _one(query) -> dict[str, Any] | None:
    rows = _rows(query.limit(1))
    return rows[0] if rows else None


def _create_auth_user(client: httpx.Client, suffix: str) -> tuple[UUID, str, str]:
    email = f"deeplingo.semantic.smoke.{suffix}@example.invalid"
    password = secrets.token_urlsafe(30)
    response = client.post(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users",
        headers=_headers(settings.SUPABASE_SERVICE_ROLE_KEY),
        json={
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"display_name": f"DEV_SMOKE_{suffix}"},
        },
    )
    if response.status_code not in {200, 201}:
        raise RuntimeError(f"Development auth-user creation failed ({response.status_code})")
    user_id = UUID(response.json()["id"])
    return user_id, email, password


def _sign_in(client: httpx.Client, email: str, password: str) -> str:
    response = client.post(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
        headers={"apikey": settings.SUPABASE_KEY},
        json={"email": email, "password": password},
    )
    if response.status_code != 200:
        raise RuntimeError(f"Development smoke sign-in failed ({response.status_code})")
    return response.json()["access_token"]


def _delete_auth_user(client: httpx.Client, user_id: UUID) -> None:
    response = client.delete(
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user_id}",
        headers=_headers(settings.SUPABASE_SERVICE_ROLE_KEY),
    )
    if response.status_code not in {200, 204, 404}:
        raise RuntimeError(f"Development auth-user cleanup failed ({response.status_code})")


def _insert_fixture(user_id: UUID, suffix: str, spec: FixtureSpec) -> Fixture:
    concept_id = uuid4()
    video_id = uuid4()
    transcript_id = uuid4()
    segment_id = uuid4()
    learning_object_id = uuid4()
    review_state_id = uuid4()
    now = datetime.now(UTC)
    _table("videos").insert(
        {
            "id": str(video_id),
            "source": "manual",
            "external_video_id": f"DEV_SMOKE_{suffix}_{spec.label}",
            "original_language_code": "en",
            "title": f"DEV_SMOKE semantic {spec.label}",
            "duration_ms": 60000,
            "processing_status": "learning_objects_ready",
            "metadata": {"fixture": "DEV_SMOKE", "case": spec.label},
        }
    ).execute()
    _table("video_transcripts").insert(
        {
            "id": str(transcript_id),
            "video_id": str(video_id),
            "language_code": "en",
            "source": "manual",
            "is_original": True,
            "provider_metadata": {"fixture": "DEV_SMOKE"},
        }
    ).execute()
    _table("transcript_segments").insert(
        {
            "id": str(segment_id),
            "transcript_id": str(transcript_id),
            "sequence_number": 1,
            "start_ms": 1000,
            "end_ms": 4000,
            "text": spec.source_text,
        }
    ).execute()
    _table("segment_translations").insert(
        {
            "transcript_segment_id": str(segment_id),
            "language_code": "vi",
            "text": spec.reference_translation,
            "source": "manual",
            "confidence": 1,
            "provider_metadata": {"fixture": "DEV_SMOKE"},
        }
    ).execute()
    _table("concepts").insert(
        {
            "id": str(concept_id),
            "language_code": "en",
            "type": spec.concept_type,
            "canonical_text": spec.canonical_text,
            "normalized_text": spec.normalized_text or f"dev smoke {suffix} {spec.label}",
            "sense_key": spec.sense_key,
            "difficulty_level": "A2",
            "difficulty_score": 0.2,
            "metadata": {"fixture": "DEV_SMOKE", "case": spec.label},
        }
    ).execute()
    start_codepoint, end_codepoint = resolve_occurrence_span(spec.source_text, spec.target_text)
    _table("learning_objects").insert(
        {
            "id": str(learning_object_id),
            "concept_id": str(concept_id),
            "video_id": str(video_id),
            "transcript_segment_id": str(segment_id),
            "occurrence_index": 1,
            "evidence_text": spec.target_text,
            "start_codepoint": start_codepoint,
            "end_codepoint": end_codepoint,
            "previous_context": "DEV_SMOKE previous context.",
            "next_context": "DEV_SMOKE next context.",
            "start_ms": 1000,
            "end_ms": 4000,
            "difficulty_score": 0.2,
            "learning_value_score": 1,
            "ai_confidence": 1,
            "extraction_status": "verified",
            "source": "manual",
            "supported_activity_types": ["translation"],
            "raw_ai_diagnostics": {
                "fixture": "DEV_SMOKE",
                "enrichment": {
                    "source_language_code": "en",
                    "target_language_code": "vi",
                    "contextual_meaning": spec.contextual_meaning,
                    "explanation": "Unambiguous development semantic fixture.",
                },
            },
        }
    ).execute()
    _table("concept_mastery").insert(
        {
            "user_id": str(user_id),
            "concept_id": str(concept_id),
            "recognition": 0,
            "comprehension": 0,
            "listening": 0,
            "recall": 0,
            "production": 0,
            "speaking": 0,
            "overall": 0,
            "confidence": 0,
            "state": "unknown",
            "sample_count": 0,
            "version": 0,
        }
    ).execute()
    _table("review_states").insert(
        {
            "id": str(review_state_id),
            "user_id": str(user_id),
            "concept_id": str(concept_id),
            "review_mode": "text_to_meaning",
            "stability": 0,
            "difficulty": 0,
            "elapsed_days": 0,
            "scheduled_days": 0,
            "reps": 0,
            "lapses": 0,
            "fsrs_state": "new",
            "due_at": (now - timedelta(minutes=5)).isoformat(),
            "version": 0,
        }
    ).execute()
    return Fixture(
        spec=spec,
        concept_id=concept_id,
        video_id=video_id,
        transcript_id=transcript_id,
        segment_id=segment_id,
        learning_object_id=learning_object_id,
        review_state_id=review_state_id,
    )


def _state_snapshot(user_id: UUID, fixture: Fixture) -> dict[str, Any]:
    mastery = _one(
        _table("concept_mastery")
        .select("comprehension,overall,confidence,sample_count,version")
        .eq("user_id", str(user_id))
        .eq("concept_id", str(fixture.concept_id))
    )
    reading = _one(
        _table("learner_skill_states")
        .select("score,confidence,sample_count,version")
        .eq("user_id", str(user_id))
        .eq("language_code", "en")
        .eq("skill", "reading")
    )
    review = _one(
        _table("review_states")
        .select("fsrs_state,stability,difficulty,elapsed_days,scheduled_days,reps,lapses,last_reviewed_at,due_at,version")
        .eq("id", str(fixture.review_state_id))
        .eq("user_id", str(user_id))
        .eq("concept_id", str(fixture.concept_id))
        .eq("review_mode", "text_to_meaning")
    )
    events = _rows(
        _table("review_events")
        .select("rating,review_mode,provenance,assessment_id")
        .eq("review_state_id", str(fixture.review_state_id))
    )
    return {
        "mastery": mastery,
        "reading": reading,
        "review_state": review,
        "review_event_count": len(events),
        "review_event_ratings": [row["rating"] for row in events],
        "review_event_modes": [row["review_mode"] for row in events],
        "review_event_assessment_linked": all(bool(row.get("assessment_id")) for row in events),
        "review_event_provenance": [row["provenance"] for row in events],
    }


def _skill_snapshot(user_id: UUID) -> dict[str, dict[str, Any]]:
    rows = _rows(
        _table("learner_skill_states")
        .select("skill,score,confidence,sample_count,version")
        .eq("user_id", str(user_id))
        .eq("language_code", "en")
    )
    return {row.pop("skill"): row for row in rows}


def _application_count(user_id: UUID) -> int:
    return len(_rows(_table("assessment_applications").select("id").eq("user_id", str(user_id))))


def _assessment_for_attempt(attempt_id: UUID) -> list[dict[str, Any]]:
    return _rows(
        _table("assessments")
        .select("id,attempt_id,assessor_type,meaning_score,overall_score,feedback")
        .eq("attempt_id", str(attempt_id))
    )


def _application_for_assessment(assessment_id: str, user_id: UUID) -> list[dict[str, Any]]:
    return _rows(
        _table("assessment_applications")
        .select("status,metadata,assessment_id,attempt_id")
        .eq("assessment_id", assessment_id)
        .eq("user_id", str(user_id))
    )


def _flatten_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, nested in value.items():
            keys.add(str(key).casefold())
            keys.update(_flatten_keys(nested))
    elif isinstance(value, list):
        for item in value:
            keys.update(_flatten_keys(item))
    return keys


def _start_review(api: TestClient, headers: dict[str, str]) -> tuple[dict[str, Any], UUID, UUID]:
    body = _require_response(
        api.post(
            f"{API_PREFIX}/learner/me/review-sessions",
            headers=headers,
            json={"max_items": 1, "target_language_code": "en"},
        )
    )
    if body.get("status") != "active" or not body.get("session") or not body.get("current_activity"):
        raise RuntimeError(f"Review session did not materialize an active opportunity: {body.get('status')}")
    session_id = UUID(body["session"]["id"])
    activity_id = UUID(body["current_activity"]["activity"]["session_activity_id"])
    return body, session_id, activity_id


def _submit_attempt(
    api: TestClient,
    headers: dict[str, str],
    activity_id: UUID,
    text: str,
) -> UUID:
    body = _require_response(
        api.post(
            f"{API_PREFIX}/learner/me/session-activities/{activity_id}/attempts",
            headers=headers,
            json={"submission_id": str(uuid4()), "raw_response": {"text": text}, "client_metadata": {"fixture": "DEV_SMOKE"}},
        )
    )
    return UUID(body["attempt"]["attempt_id"])


def _assess(api: TestClient, headers: dict[str, str], attempt_id: UUID) -> tuple[dict[str, Any], float]:
    started = time.perf_counter()
    response = api.post(f"{API_PREFIX}/learner/me/attempts/{attempt_id}/assess", headers=headers)
    elapsed = time.perf_counter() - started
    return _require_response(response), elapsed


def _assert_activity_provenance(user_id: UUID, fixture: Fixture, activity_id: UUID) -> dict[str, Any]:
    row = _one(
        _table("session_activities")
        .select("activity_type,review_origin,review_mode,review_state_id,source_review_state_version,review_provenance_version,status")
        .eq("id", str(activity_id))
    )
    materialization = _one(
        _table("review_materializations")
        .select("status,user_id,concept_id,review_mode,review_state_id,source_review_state_version,session_activity_id")
        .eq("session_activity_id", str(activity_id))
    )
    if row is None or materialization is None:
        raise RuntimeError("Persisted review provenance is missing")
    expected = (
        row["activity_type"] == "translation"
        and row["review_origin"] is True
        and row["review_mode"] == "text_to_meaning"
        and row["review_state_id"] == str(fixture.review_state_id)
        and row["source_review_state_version"] == 0
        and materialization["user_id"] == str(user_id)
        and materialization["concept_id"] == str(fixture.concept_id)
        and materialization["review_state_id"] == str(fixture.review_state_id)
        and materialization["source_review_state_version"] == 0
    )
    if not expected:
        raise RuntimeError("Persisted review provenance does not match the seeded ReviewState")
    return {
        "activity_type": row["activity_type"],
        "review_origin": row["review_origin"],
        "review_mode": row["review_mode"],
        "source_review_state_version": row["source_review_state_version"],
        "review_provenance_version": row["review_provenance_version"],
        "activity_status": row["status"],
        "materialization_status": materialization["status"],
        "identity_matches": True,
    }


def _run_assessed_case(
    api: TestClient,
    headers: dict[str, str],
    user_id: UUID,
    fixture: Fixture,
    learner_response: str,
    expected_score: int,
    expected_rating: int,
) -> dict[str, Any]:
    before = _state_snapshot(user_id, fixture)
    skills_before = _skill_snapshot(user_id)
    applications_before = _application_count(user_id)
    session_body, session_id, activity_id = _start_review(api, headers)
    execution = session_body["current_activity"]
    leaked = sorted(_flatten_keys(execution) & FORBIDDEN_EXECUTION_KEYS)
    if leaked:
        raise RuntimeError(f"Learner execution payload leaked hidden keys: {leaked}")
    provenance = _assert_activity_provenance(user_id, fixture, activity_id)
    attempt_id = _submit_attempt(api, headers, activity_id, learner_response)
    feedback, latency_seconds = _assess(api, headers, attempt_id)
    if feedback.get("status") != "assessed" or feedback.get("score") != expected_score:
        raise RuntimeError(f"Unexpected semantic feedback: {feedback}")
    feedback_leaks = sorted(_flatten_keys(feedback) & FORBIDDEN_EXECUTION_KEYS)
    if feedback_leaks:
        raise RuntimeError(f"Learner feedback leaked hidden keys: {feedback_leaks}")
    assessment_rows = _assessment_for_attempt(attempt_id)
    if len(assessment_rows) != 1:
        raise RuntimeError("Expected exactly one authoritative Assessment")
    assessment = assessment_rows[0]
    evidence = assessment.get("feedback", {}).get("evidence", [])
    if len(evidence) != 1 or evidence[0].get("dimension") != "comprehension":
        raise RuntimeError("Persisted Assessment does not contain one comprehension Evidence record")
    if evidence[0].get("score") != expected_score:
        raise RuntimeError("Persisted semantic Evidence score is incorrect")
    application_rows = _application_for_assessment(assessment["id"], user_id)
    if len(application_rows) != 1 or application_rows[0].get("status") != "applied":
        raise RuntimeError("AssessmentApplication was not committed")
    after = _state_snapshot(user_id, fixture)
    skills_after = _skill_snapshot(user_id)
    if after["review_event_count"] != 1 or after["review_event_ratings"] != [expected_rating]:
        raise RuntimeError("Expected exactly one ReviewEvent with the policy rating")
    changed_skills = sorted(skill for skill in skills_after if skills_after[skill] != skills_before.get(skill))
    if changed_skills != ["reading"]:
        raise RuntimeError(f"Unexpected skill mutations: {changed_skills}")
    retry_feedback, retry_latency_seconds = _assess(api, headers, attempt_id)
    after_retry = _state_snapshot(user_id, fixture)
    skills_after_retry = _skill_snapshot(user_id)
    if after_retry != after or skills_after_retry != skills_after:
        raise RuntimeError("Same-attempt retry mutated learner state")
    if len(_assessment_for_attempt(attempt_id)) != 1:
        raise RuntimeError("Same-attempt retry created a duplicate Assessment")
    if len(_application_for_assessment(assessment["id"], user_id)) != 1:
        raise RuntimeError("Same-attempt retry created a duplicate AssessmentApplication")
    next_body = _require_response(
        api.get(f"{API_PREFIX}/learner/me/review-sessions/{session_id}/next", headers=headers)
    )
    if next_body.get("status") != "completed":
        raise RuntimeError("Server did not report review-session completion")
    return {
        "before": before,
        "after": after,
        "after_retry": after_retry,
        "assessment": {
            "count": len(assessment_rows),
            "assessor_type": assessment["assessor_type"],
            "meaning_score": assessment["meaning_score"],
            "overall_score": assessment["overall_score"],
        },
        "evidence": {
            "count": len(evidence),
            "dimension": evidence[0]["dimension"],
            "score": evidence[0]["score"],
            "accepted": assessment.get("feedback", {}).get("policy", {}).get("semantic_evidence_status") == "accepted",
        },
        "assessment_application": {
            "count_delta": _application_count(user_id) - applications_before,
            "status": application_rows[0]["status"],
            "application_version": application_rows[0].get("metadata", {}).get("application_version"),
            "fsrs": application_rows[0].get("metadata", {}).get("fsrs"),
        },
        "materialization": provenance,
        "learner_payload": {
            "execution_keys": sorted(execution["activity"]["execution"]),
            "forbidden_keys": leaked,
            "feedback_keys": sorted(feedback),
            "feedback_forbidden_keys": feedback_leaks,
        },
        "feedback": feedback,
        "retry_feedback": retry_feedback,
        "changed_skills": changed_skills,
        "session_continuation": next_body.get("status"),
        "latency_seconds": round(latency_seconds, 3),
        "retry_latency_seconds": round(retry_latency_seconds, 3),
    }


def _run_failure_case(
    api: TestClient,
    headers: dict[str, str],
    user_id: UUID,
    fixture: Fixture,
) -> dict[str, Any]:
    before = _state_snapshot(user_id, fixture)
    skills_before = _skill_snapshot(user_id)
    applications_before = _application_count(user_id)
    _, _, activity_id = _start_review(api, headers)
    attempt_id = _submit_attempt(api, headers, activity_id, "từ chối lời đề nghị")

    def failing_service():
        service = get_mastery_evidence_service()
        service.semantic_provider = OpenAICompatibleLLMProvider(
            api_key="DEV_SMOKE_INVALID_PROVIDER_KEY",
            base_url="http://127.0.0.1:1/v1",
            model_name=settings.AI_SEMANTIC_ASSESSMENT_MODEL or settings.AI_MODEL_NAME,
            timeout_seconds=1,
        )
        return service

    app.dependency_overrides[get_mastery_evidence_service] = failing_service
    try:
        response = api.post(f"{API_PREFIX}/learner/me/attempts/{attempt_id}/assess", headers=headers)
    finally:
        app.dependency_overrides.pop(get_mastery_evidence_service, None)
    if response.status_code != 422 or "transport_failure" not in response.text:
        raise RuntimeError(f"Controlled provider failure was not surfaced safely ({response.status_code})")
    after = _state_snapshot(user_id, fixture)
    skills_after = _skill_snapshot(user_id)
    if after != before or skills_after != skills_before:
        raise RuntimeError("Controlled provider failure mutated learner state")
    if _assessment_for_attempt(attempt_id):
        raise RuntimeError("Controlled provider failure committed an Assessment")
    if _application_count(user_id) != applications_before:
        raise RuntimeError("Controlled provider failure committed an AssessmentApplication")
    attempt_rows = _rows(
        _table("attempts")
        .select("status")
        .eq("id", str(attempt_id))
        .eq("user_id", str(user_id))
    )
    if len(attempt_rows) != 1:
        raise RuntimeError("Controlled provider failure did not preserve the Attempt")
    return {
        "http_status": response.status_code,
        "failure_category": "transport_failure",
        "attempt_persisted": True,
        "assessment_count": 0,
        "assessment_application_delta": 0,
        "state_unchanged": True,
        "before": before,
        "after": after,
    }


def _cleanup(
    client: httpx.Client,
    user_id: UUID | None,
    fixtures: list[Fixture],
    dictionary_entry_id: UUID | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    if user_id is not None:
        try:
            _table("assessment_applications").delete().eq("user_id", str(user_id)).execute()
        except Exception as exc:  # cleanup must continue
            errors.append(type(exc).__name__)
        for fixture in fixtures:
            try:
                _table("review_events").delete().eq("review_state_id", str(fixture.review_state_id)).execute()
            except Exception as exc:
                errors.append(type(exc).__name__)
        try:
            attempts = _rows(_table("attempts").select("id").eq("user_id", str(user_id)))
            for attempt in attempts:
                _table("assessments").delete().eq("attempt_id", attempt["id"]).execute()
            _table("attempts").delete().eq("user_id", str(user_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
        try:
            _table("review_materializations").delete().eq("user_id", str(user_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
        try:
            sessions = _rows(_table("learning_sessions").select("id").eq("user_id", str(user_id)))
            for session in sessions:
                _table("session_activities").delete().eq("session_id", session["id"]).execute()
            _table("learning_sessions").delete().eq("user_id", str(user_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
        for table_name in (
            "review_states",
            "concept_mastery",
            "learner_skill_states",
            "user_language_preferences",
        ):
            try:
                _table(table_name).delete().eq("user_id", str(user_id)).execute()
            except Exception as exc:
                errors.append(type(exc).__name__)
        try:
            _table("profiles").delete().eq("id", str(user_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
        try:
            _delete_auth_user(client, user_id)
        except Exception as exc:
            errors.append(type(exc).__name__)
    for fixture in fixtures:
        try:
            _table("concepts").delete().eq("id", str(fixture.concept_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
        try:
            _table("videos").delete().eq("id", str(fixture.video_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
    if dictionary_entry_id is not None:
        try:
            _table("dictionary_entries").delete().eq("id", str(dictionary_entry_id)).execute()
        except Exception as exc:
            errors.append(type(exc).__name__)
    return {"completed": not errors, "error_types": errors, "fixtures_removed": len(fixtures)}


def main() -> int:
    project_ref = _guard()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    suffix = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)
    user_id: UUID | None = None
    dictionary_entry_id: UUID | None = None
    fixtures: list[Fixture] = []
    result: dict[str, Any] = {
        "status": "failed",
        "environment": settings.ENVIRONMENT,
        "project_match": bool(project_ref),
        "provider": {
            "name": settings.AI_PROVIDER,
            "mode": settings.AI_PROVIDER_MODE,
            "model": settings.AI_SEMANTIC_ASSESSMENT_MODEL or settings.AI_MODEL_NAME,
            "structured_output": settings.AI_STRUCTURED_OUTPUT_MODE,
            "timeout_seconds": settings.AI_PROVIDER_TIMEOUT_SECONDS,
            "prompt_version": "semantic-assessment-v3",
        },
    }
    with httpx.Client(timeout=30) as auth_client:
        try:
            user_id, email, password = _create_auth_user(auth_client, suffix)
            token = _sign_in(auth_client, email, password)
            auth_headers = {"Authorization": f"Bearer {token}"}
            with TestClient(app) as api:
                initialize = _require_response(
                    api.post(
                        f"{API_PREFIX}/learner/me/initialize",
                        headers=auth_headers,
                        json={"language_codes": ["en"], "create_profile": True},
                    )
                )
                language_profile = _require_response(
                    api.put(
                        f"{API_PREFIX}/learner/me/language-profile",
                        headers=auth_headers,
                        json={"learning_language": "en", "support_language": "vi"},
                    )
                )
                profile = _require_response(api.get(f"{API_PREFIX}/learner/me/profile", headers=auth_headers))
                if profile.get("id") != str(user_id):
                    raise RuntimeError("FastAPI CurrentUser does not match the authenticated Supabase user")
                rest_headers = _headers(settings.SUPABASE_KEY, token, profile="v3")
                rest_base = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/user_language_preferences"
                own_read = auth_client.get(
                    rest_base,
                    headers=rest_headers,
                    params={"select": "language_code,support_language_code", "user_id": f"eq.{user_id}"},
                )
                direct_write = auth_client.patch(
                    rest_base,
                    headers={**rest_headers, "Prefer": "return=representation"},
                    params={"user_id": f"eq.{user_id}"},
                    json={"support_language_code": "en"},
                )
                if own_read.status_code != 200 or own_read.json() != [
                    {"language_code": "en", "support_language_code": "vi"}
                ]:
                    raise RuntimeError("Authenticated own-row language-profile read failed")
                if direct_write.status_code < 400:
                    raise RuntimeError("Authenticated learner unexpectedly mutated language-profile authority directly")

                positive = _insert_fixture(
                    user_id,
                    suffix,
                    FixtureSpec(
                        label="positive",
                        canonical_text="bank",
                        target_text="bank",
                        source_text="I deposited money at the bank.",
                        contextual_meaning="tổ chức tài chính nhận tiền gửi",
                        reference_translation="Tôi gửi tiền tại ngân hàng.",
                        sense_key="financial institution",
                        concept_type="vocabulary",
                        normalized_text="bank",
                    ),
                )
                fixtures.append(positive)
                same_sense_rows = _rows(
                    _table("concepts").upsert(
                        {
                            "language_code": "en",
                            "type": "vocabulary",
                            "canonical_text": "bank",
                            "normalized_text": "bank",
                            "sense_key": "financial institution",
                            "metadata": {"fixture": "DEV_SMOKE", "case": "same_sense_retry"},
                        },
                        on_conflict="language_code,type,normalized_text,sense_key",
                    )
                )
                if len(same_sense_rows) != 1 or same_sense_rows[0]["id"] != str(positive.concept_id):
                    raise RuntimeError("Same-sense database upsert did not preserve Concept identity")
                positive_result = _run_assessed_case(
                    api, auth_headers, user_id, positive, "ngân hàng nhận tiền gửi", 1, 3
                )

                negative = _insert_fixture(
                    user_id,
                    suffix,
                    FixtureSpec(
                        label="negative",
                        canonical_text="bank",
                        target_text="bank",
                        source_text="We sat on the river bank.",
                        contextual_meaning="phần đất ở rìa sông",
                        reference_translation="Chúng tôi ngồi trên bờ sông.",
                        sense_key="river edge",
                        concept_type="vocabulary",
                        normalized_text="bank",
                    ),
                )
                fixtures.append(negative)
                bank_rows = _rows(
                    _table("concepts")
                    .select("id,sense_key")
                    .eq("language_code", "en")
                    .eq("type", "vocabulary")
                    .eq("normalized_text", "bank")
                    .in_("id", [str(positive.concept_id), str(negative.concept_id)])
                )
                if len(bank_rows) != 2 or len({row["id"] for row in bank_rows}) != 2:
                    raise RuntimeError("Polysemous bank senses did not persist as distinct Concepts")
                dictionary_entry_id = uuid4()
                _table("dictionary_entries").insert(
                    {
                        "id": str(dictionary_entry_id),
                        "language_code": "en",
                        "headword": "bank",
                        "normalized_headword": f"dev smoke bank {suffix}",
                        "part_of_speech": "noun",
                        "definitions": [],
                        "examples": [],
                        "provider": "DEV_SMOKE",
                        "provider_metadata": {"fixture": "DEV_SMOKE"},
                    }
                ).execute()
                _table("concept_dictionary_links").insert(
                    [
                        {
                            "concept_id": str(positive.concept_id),
                            "dictionary_entry_id": str(dictionary_entry_id),
                            "relation_type": "supports",
                        },
                        {
                            "concept_id": str(negative.concept_id),
                            "dictionary_entry_id": str(dictionary_entry_id),
                            "relation_type": "supports",
                        },
                    ]
                ).execute()
                negative_result = _run_assessed_case(
                    api, auth_headers, user_id, negative, "tổ chức tài chính nhận tiền gửi", 0, 1
                )

                failure = _insert_fixture(
                    user_id,
                    suffix,
                    FixtureSpec(
                        label="provider_failure",
                        canonical_text="turn something down",
                        target_text="turned the offer down",
                        source_text="She turned the offer down.",
                        contextual_meaning="từ chối lời đề nghị",
                        reference_translation="Cô ấy đã từ chối lời đề nghị.",
                        sense_key="to reject an offer",
                    ),
                )
                fixtures.append(failure)
                failure_result = _run_failure_case(api, auth_headers, user_id, failure)

                result.update(
                    {
                        "status": "passed",
                        "auth": {
                            "real_jwt": True,
                            "current_user_matches": True,
                            "profile_status": initialize["profile_status"],
                            "initialized_skill_count": len(initialize["initialized_skill_states"]),
                        },
                        "language_profile": language_profile,
                        "language_profile_security": {
                            "own_row_read_status": own_read.status_code,
                            "direct_write_status": direct_write.status_code,
                            "direct_write_blocked": True,
                            "service_api_write_succeeded": True,
                        },
                        "positive": positive_result,
                        "negative": negative_result,
                        "concept_sense_identity": {
                            "same_form_distinct_senses": True,
                            "same_sense_upsert_idempotent": True,
                            "shared_dictionary_entry": True,
                            "separate_review_states": True,
                            "both_senses_materialized_and_assessed": True,
                        },
                        "provider_failure": failure_result,
                    }
                )
        except Exception as exc:
            result["error_type"] = type(exc).__name__
            result["error"] = str(exc)[:800]
        finally:
            result["cleanup"] = _cleanup(auth_client, user_id, fixtures, dictionary_entry_id)
    print("SMOKE_RESULT=" + json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "passed" and result["cleanup"]["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

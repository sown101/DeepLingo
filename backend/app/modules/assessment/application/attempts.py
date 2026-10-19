from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.modules.assessment.domain.attempt_submission import (
    AttemptRecord,
    AttemptSubmission,
    AttemptSubmissionResult,
    AttemptSubmissionStatus,
)
from app.modules.learning.contracts import (
    ActivityClosedError,
    MCQExecution,
    SentenceBuildExecution,
    TranslationExecution,
    ActivityExecutionError,
)
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.assessment.application.ports import (
    AttemptActivityClosed,
    AttemptOwnershipError,
    AttemptReconciliationConflict,
    ActivityExecutionPort,
    AttemptStore,
)


ACTIVITY_ATTEMPT_VERSION = "6b1c-immutable-submission"
MAX_TRANSLATION_RESPONSE_LENGTH = 1000
MAX_SENTENCE_BUILD_RESPONSE_LENGTH = 1000


class ActivityAttemptError(ValueError):
    pass


class ActivityAttemptService:
    def __init__(
        self,
        *,
        execution_service: ActivityExecutionPort,
        attempts: AttemptStore,
    ):
        self.execution_service = execution_service
        self.attempts = attempts

    def submit_attempt(
        self,
        current_user: CurrentUser,
        session_activity_id: UUID,
        submission: AttemptSubmission,
    ) -> AttemptSubmissionResult:
        try:
            execution_result = self.execution_service.get_execution(current_user, session_activity_id)
        except ActivityClosedError as exc:
            return self._reconcile_on_closed_activity(current_user, session_activity_id, submission, exc)
        except ActivityExecutionError as exc:
            raise ActivityAttemptError(str(exc)) from exc
        if execution_result.activity is None:
            raise ActivityAttemptError("activity_not_executable")

        activity = execution_result.activity
        _reject_authority_fields(submission.client_metadata)
        _validate_raw_response(activity.activity_type, activity.execution, submission.raw_response)
        submitted_at = submission.submitted_at or datetime.now(UTC)
        try:
            attempt, created = self.attempts.create_or_reconcile_attempt(
                {
                    "submission_id": str(submission.submission_id),
                    "activity_id": str(session_activity_id),
                    "user_id": str(current_user.id),
                    "status": AttemptSubmissionStatus.SUBMITTED.value,
                    "response_payload": submission.raw_response,
                    "started_at": submission.started_at.isoformat() if submission.started_at else None,
                    "submitted_at": submitted_at.isoformat(),
                    "duration_ms": submission.duration_ms,
                    "client_metadata": submission.client_metadata,
                }
            )
        except (AttemptOwnershipError, AttemptReconciliationConflict, AttemptActivityClosed) as exc:
            raise ActivityAttemptError(str(exc)) from exc
        except Exception as exc:
            raise ActivityAttemptError("attempt_persistence_unavailable") from exc
        return _receipt(current_user, session_activity_id, submission, attempt,
                        activity_type=activity.activity_type, created=created, submitted_at=submitted_at)

    def _reconcile_on_closed_activity(
        self,
        current_user: CurrentUser,
        session_activity_id: UUID,
        submission: AttemptSubmission,
        closed: ActivityClosedError,
    ) -> AttemptSubmissionResult:
        """A25: a closed question takes no new Attempt, but an Attempt stored earlier under the same key
        (receipt lost, question closed since) is still its receipt. Read-only: nothing is written here,
        so no unvalidated answer can be stored. Ownership was checked by the execution service first."""
        try:
            attempt = self.attempts.get_by_submission_for_user(
                user_id=current_user.id, submission_id=submission.submission_id)
        except Exception as exc:
            raise ActivityAttemptError("attempt_persistence_unavailable") from exc
        if attempt is None:
            raise ActivityAttemptError("activity_closed")
        if (attempt.activity_id != session_activity_id
                or _canonical(attempt.response_payload) != _canonical(submission.raw_response)):
            raise ActivityAttemptError("submission_conflict")
        return _receipt(current_user, session_activity_id, submission, attempt,
                        activity_type=closed.activity_type, created=False,
                        submitted_at=attempt.submitted_at or datetime.now(UTC))


def _canonical(payload: Any) -> str:
    """Same answer = same JSON value; key order is irrelevant, as in the RPC's JSONB comparison."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _receipt(
    current_user: CurrentUser,
    session_activity_id: UUID,
    submission: AttemptSubmission,
    attempt: Any,
    *,
    activity_type: ActivityType,
    created: bool,
    submitted_at: datetime,
) -> AttemptSubmissionResult:
    if (attempt.id is None or attempt.user_id != current_user.id
            or attempt.activity_id != session_activity_id
            or attempt.submission_id != submission.submission_id):
        raise ActivityAttemptError("attempt_persistence_unavailable")
    return AttemptSubmissionResult(
        status=AttemptSubmissionStatus.SUBMITTED,
        attempt=AttemptRecord(
            attempt_id=attempt.id,
            submission_id=submission.submission_id,
            session_activity_id=attempt.activity_id,
            attempt_number=attempt.attempt_number,
            activity_type=activity_type,
            status=AttemptSubmissionStatus.SUBMITTED,
            submitted_at=attempt.submitted_at or submitted_at,
        ),
        metadata={
            "round": "6B-1C",
            "attempt_version": ACTIVITY_ATTEMPT_VERSION,
            "append_only": True,
            "idempotency": "durable_submission_id",
            "created": created,
        },
    )

def _validate_raw_response(activity_type: ActivityType, execution: Any, raw_response: dict[str, Any]) -> None:
    if activity_type == ActivityType.MCQ:
        _validate_mcq_response(execution, raw_response)
        return
    if activity_type in {ActivityType.CLOZE, ActivityType.DICTATION}:
        _validate_text_response(raw_response)
        return
    if activity_type == ActivityType.TRANSLATION:
        if not isinstance(execution, TranslationExecution):
            raise ActivityAttemptError("invalid_activity_execution")
        _validate_translation_response(raw_response)
        return
    if activity_type == ActivityType.SENTENCE_BUILD:
        if not isinstance(execution, SentenceBuildExecution):
            raise ActivityAttemptError("invalid_activity_execution")
        _validate_sentence_build_response(raw_response)
        return
    if activity_type == ActivityType.WATCH:
        _validate_watch_response(raw_response)
        return
    if activity_type == ActivityType.NOTICE:
        _validate_notice_response(raw_response)
        return
    raise ActivityAttemptError("unsupported_activity_type")


def _validate_mcq_response(execution: Any, raw_response: dict[str, Any]) -> None:
    if not isinstance(execution, MCQExecution):
        raise ActivityAttemptError("invalid_activity_execution")
    selected_option = raw_response.get("selected_option")
    if not isinstance(selected_option, int) or isinstance(selected_option, bool):
        raise ActivityAttemptError("malformed_raw_response")
    if selected_option < 0 or selected_option >= len(execution.options):
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _validate_text_response(raw_response: dict[str, Any]) -> None:
    text = raw_response.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _validate_translation_response(raw_response: dict[str, Any]) -> None:
    if set(raw_response) != {"text"}:
        raise ActivityAttemptError("malformed_raw_response")
    text = raw_response.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TRANSLATION_RESPONSE_LENGTH:
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _validate_sentence_build_response(raw_response: dict[str, Any]) -> None:
    if set(raw_response) != {"text"}:
        raise ActivityAttemptError("malformed_raw_response")
    text = raw_response.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_SENTENCE_BUILD_RESPONSE_LENGTH:
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _validate_watch_response(raw_response: dict[str, Any]) -> None:
    exposure = raw_response.get("exposure")
    if exposure is not None and not isinstance(exposure, dict):
        raise ActivityAttemptError("malformed_raw_response")
    playback_events = raw_response.get("playback_events")
    if playback_events is not None and not isinstance(playback_events, list):
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _validate_notice_response(raw_response: dict[str, Any]) -> None:
    note = raw_response.get("note")
    if note is not None and not isinstance(note, str):
        raise ActivityAttemptError("malformed_raw_response")
    noticed = raw_response.get("noticed")
    if noticed is not None and not isinstance(noticed, bool):
        raise ActivityAttemptError("malformed_raw_response")
    _reject_authority_fields(raw_response)


def _reject_authority_fields(raw_response: dict[str, Any]) -> None:
    forbidden = {
        "user_id",
        "session_id",
        "session_activity_id",
        "activity_id",
        "concept_id",
        "learning_object_id",
        "transcript_segment_id",
        "language",
        "language_code",
        "response_language",
        "activity_type",
        "relevance",
        "priority_score",
        "difficulty",
        "score",
        "correct",
        "correctness",
        "assessment",
        "evidence",
        "mastery",
        "skill",
        "skill_state",
        "review_state",
        "review_state_id",
        "review_mode",
        "review_rating",
        "rating",
        "is_correct",
        "fsrs",
        "expected_answer",
        "expected_response",
        "correct_option",
        "semantic_target",
        "expected_meaning",
        "confidence",
        "concept",
    }
    if forbidden.intersection(raw_response):
        raise ActivityAttemptError("malformed_raw_response")

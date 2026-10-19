from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.bootstrap.wiring.assessment import (
    get_activity_attempt_service,
    get_activity_calendar_service,
    get_mastery_evidence_service,
)
from app.modules.assessment.api.feedback import LearnerAssessmentFeedback, learner_assessment_feedback
from app.modules.assessment.application.activity_calendar import (
    MAX_CALENDAR_DAYS,
    MAX_UTC_OFFSET_MINUTES,
    ActivityCalendarError,
    ActivityCalendarService,
    ActivityCalendarView,
)
from app.modules.assessment.application.attempts import ActivityAttemptError, ActivityAttemptService
from app.modules.assessment.application.evidence_application import MasteryEvidenceService, MasteryUpdateError
from app.modules.assessment.domain.attempt_submission import AttemptSubmission, AttemptSubmissionResult
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser

router = APIRouter()


@router.post(
    "/learner/me/session-activities/{session_activity_id}/attempts",
    response_model=AttemptSubmissionResult,
)
def submit_activity_attempt(
    session_activity_id: UUID,
    request: AttemptSubmission,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityAttemptService = Depends(get_activity_attempt_service),
) -> AttemptSubmissionResult:
    try:
        return service.submit_attempt(current_user, session_activity_id, request)
    except ActivityAttemptError as exc:
        raise HTTPException(status_code=_activity_attempt_status_code(str(exc)), detail=str(exc)) from exc


@router.get("/learner/me/activity-calendar", response_model=ActivityCalendarView)
def get_learner_activity_calendar(
    days: int = Query(default=84, ge=1, le=MAX_CALENDAR_DAYS),
    utc_offset_minutes: int = Query(default=0, ge=-MAX_UTC_OFFSET_MINUTES, le=MAX_UTC_OFFSET_MINUTES),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityCalendarService = Depends(get_activity_calendar_service),
) -> ActivityCalendarView:
    """Practice days for the signed-in learner. The offset only buckets days for display."""
    try:
        return service.calendar(current_user, days=days, utc_offset_minutes=utc_offset_minutes)
    except ActivityCalendarError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def _activity_attempt_status_code(detail: str) -> int:
    if detail == "attempt_persistence_unavailable":
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if detail in {"submission_conflict", "activity_closed"}:
        return status.HTTP_409_CONFLICT
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized or detail == "activity_not_found":
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY


@router.post(
    "/learner/me/attempts/{attempt_id}/assess",
    response_model=LearnerAssessmentFeedback,
    response_model_exclude_none=True,
)
def assess_attempt(
    attempt_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MasteryEvidenceService = Depends(get_mastery_evidence_service),
) -> LearnerAssessmentFeedback:
    try:
        result = service.assess_attempt(current_user, attempt_id)
        return learner_assessment_feedback(result)
    except MasteryUpdateError as exc:
        raise HTTPException(status_code=_assess_attempt_status_code(str(exc)), detail=str(exc)) from exc


def _assess_attempt_status_code(detail: str) -> int:
    if detail == "activity_closed":
        return status.HTTP_409_CONFLICT
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized:
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.bootstrap.wiring.assessment import get_activity_answer_service, get_activity_calendar_service
from app.modules.assessment.api.feedback import LearnerAssessmentFeedback, learner_assessment_feedback
from app.modules.assessment.application.activity_calendar import (
    MAX_CALENDAR_DAYS,
    MAX_UTC_OFFSET_MINUTES,
    ActivityCalendarError,
    ActivityCalendarService,
    ActivityCalendarView,
)
from app.modules.assessment.application.answers import ActivityAnswerService, AnswerError
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser

router = APIRouter()


@router.post(
    "/learner/me/session-activities/{session_activity_id}/answer",
    response_model=LearnerAssessmentFeedback,
)
def answer_activity(
    session_activity_id: UUID,
    request: AttemptSubmission,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityAnswerService = Depends(get_activity_answer_service),
) -> LearnerAssessmentFeedback:
    """Grades one answer from the stored answer key and stores it. The same submission_id returns the stored
    result; a second answer to an answered activity is a 409."""
    try:
        return learner_assessment_feedback(service.answer(current_user, session_activity_id, request))
    except AnswerError as exc:
        raise HTTPException(status_code=_answer_status_code(str(exc)), detail=str(exc)) from exc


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


def _answer_status_code(detail: str) -> int:
    if detail == "attempt_persistence_unavailable":
        return status.HTTP_503_SERVICE_UNAVAILABLE
    if detail in {"submission_conflict", "activity_closed", "activity_answered"}:
        return status.HTTP_409_CONFLICT
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized or detail in {"activity_not_found"}:
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY

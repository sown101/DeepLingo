"""The learner's own learning log and study requests: reads bounded by language, and dismissing a request.

The client sends filters and selectors only; nothing here writes a log row or decides a result.
"""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from app.bootstrap.wiring.activity import get_activity_service
from app.modules.activity.application.service import MAX_READ_ROWS, ActivityService
from app.modules.activity.domain.models import ACTIVITY_KINDS, ActivityError
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser

router = APIRouter()
LANGUAGE = r"^[a-z]{2,3}(-[A-Za-z0-9]{1,8})?$"


class ActivityItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    language_code: str
    kind: str
    item_type: str | None
    item_id: str | None
    source_type: str | None
    source_id: str | None
    outcome: str
    score: float | None
    detail: dict[str, Any]
    occurred_at: datetime


class ActivityPageView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ActivityItemView]


class StudyRequestView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    language_code: str
    kind: str
    item_type: str
    item_id: str
    reason: str | None
    status: str
    created_by: str
    created_at: datetime
    closed_at: datetime | None


class StudyRequestsView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requests: list[StudyRequestView]


def _request_view(request) -> StudyRequestView:
    return StudyRequestView(**request.model_dump(exclude={"user_id"}))


@router.get("/learner/me/activity", response_model=ActivityPageView)
def list_my_activity(
    language: str = Query(min_length=2, max_length=16, pattern=LANGUAGE),
    since: datetime | None = None,
    kinds: str | None = Query(default=None, max_length=400),
    limit: int = Query(default=50, ge=1, le=MAX_READ_ROWS),
    user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityService = Depends(get_activity_service),
) -> ActivityPageView:
    """The signed-in learner's log in one language, newest first. `kinds` is a comma-separated list."""
    wanted = [kind.strip() for kind in kinds.split(",") if kind.strip()] if kinds else None
    if wanted and not set(wanted) <= ACTIVITY_KINDS:
        raise HTTPException(422, {"code": "activity_kind_invalid", "message": "Unknown activity kind."})
    rows = service.recent(user.id, language_code=language, since=since, kinds=wanted, limit=limit)
    return ActivityPageView(items=[ActivityItemView(**row.model_dump()) for row in rows])


@router.get("/learner/me/study-requests", response_model=StudyRequestsView)
def list_my_study_requests(
    language: str = Query(min_length=2, max_length=16, pattern=LANGUAGE),
    status: Literal["open", "done", "dismissed"] | None = None,
    user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityService = Depends(get_activity_service),
) -> StudyRequestsView:
    """What the agent asked the learner to study in one language, newest first."""
    return StudyRequestsView(requests=[_request_view(row) for row in
                                       service.study_requests(user.id, language_code=language, status=status)])


@router.post("/learner/me/study-requests/{request_id}/dismiss", response_model=StudyRequestView)
def dismiss_my_study_request(
    request_id: UUID,
    user: CurrentUser = Depends(require_authenticated_user),
    service: ActivityService = Depends(get_activity_service),
) -> StudyRequestView:
    """The learner sets aside one of their own open requests; a closed one is returned unchanged."""
    try:
        return _request_view(service.dismiss(user.id, request_id))
    except ActivityError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc)}) from exc

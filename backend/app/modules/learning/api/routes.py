from uuid import UUID
from typing import Literal

import httpx
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from app.modules.learning.application.speaking_activity import pronunciation_progress

from app.bootstrap.wiring.learning import (
    get_activity_execution_service,
    get_pronunciation_scores,
    get_example_practice_service,
    get_quick_review_service,
    get_video_learning_service,
)
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.example_practice import ExamplePracticeError, ExamplePracticeService
from app.modules.learning.application.execution import ActivityExecutionError, ExecutionDeliveryService
from app.modules.learning.application.quick_review import (
    QuickReviewError,
    QuickReviewPreview,
    QuickReviewService,
    QuickReviewSkipView,
    QuickReviewSkipsView,
)
from app.modules.learning.application.video_learning import (
    VideoLearningSessionError,
    VideoLearningSessionService,
)
from app.modules.learning.application.video_learning_views import (
    KnownCheckStartRequest,
    VideoLearningSessionNext,
    VideoLearningSessionStart,
)
from app.modules.learning.application.views import ActivityExecutionResult
from app.modules.learning.api.grammar_review import router as grammar_review_router

router = APIRouter()


@router.get("/learner/me/session-activities/{session_activity_id}/execute", response_model=ActivityExecutionResult)
def get_activity_execution(
    session_activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityExecutionResult:
    try:
        return service.get_execution(current_user, session_activity_id)
    except ActivityExecutionError as exc:
        code = status.HTTP_409_CONFLICT if str(exc) == "activity_closed" else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.get(
    "/learner/me/video-learning-sessions/{session_id}/next",
    response_model=VideoLearningSessionNext,
    response_model_exclude_none=True,
)
def next_video_learning_activity(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: VideoLearningSessionService = Depends(get_video_learning_service),
) -> VideoLearningSessionNext:
    try:
        return service.next_activity(current_user, session_id)
    except VideoLearningSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.post(
    "/learner/me/library/videos/{library_item_id}/known-checks",
    response_model=VideoLearningSessionStart,
)
def start_known_check(
    library_item_id: UUID,
    request: KnownCheckStartRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: VideoLearningSessionService = Depends(get_video_learning_service),
) -> VideoLearningSessionStart:
    """"I know this": a short check on one owned occurrence, run through
    /video-learning-sessions/{id}/next. Only the server marks the word known."""
    try:
        return service.start_known_check(current_user, library_item_id, request.learning_object_id)
    except VideoLearningSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.post(
    "/learner/me/words/{concept_id}/practice",
    response_model=VideoLearningSessionStart,
)
def start_example_practice(
    concept_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: ExamplePracticeService = Depends(get_example_practice_service),
) -> VideoLearningSessionStart:
    """One "choose the meaning" question on a saved word's example sentence,
    run through /video-learning-sessions/{id}/next. The learner sends no content."""
    try:
        return service.start(current_user, concept_id)
    except ExamplePracticeError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.get("/learner/me/quick-review", response_model=QuickReviewPreview)
def preview_quick_review(
    group_id: UUID | None = None,
    question_type: Literal["mcq", "cloze"] = "mcq",
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> QuickReviewPreview:
    """M1 S5: how many due and new words Quick review can offer now (counts only)."""
    try:
        options = {"group_id": group_id} if group_id is not None else {}
        if question_type != "mcq":
            options["question_type"] = question_type
        return service.preview(current_user, **options)
    except QuickReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.post("/learner/me/quick-review/sessions", response_model=VideoLearningSessionStart)
def start_quick_review(
    group_id: UUID | None = None,
    question_type: Literal["mcq", "cloze"] = "mcq",
    concept_ids: list[UUID] | None = Query(default=None, max_length=50),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> VideoLearningSessionStart:
    """M1 S5: resume the open Quick review batch or build a new one, then run it through
    /quick-review/sessions/{id}/next. The learner sends no content."""
    try:
        options = {"group_id": group_id} if group_id is not None else {}
        if question_type != "mcq":
            options["question_type"] = question_type
        if concept_ids:
            options["concept_ids"] = set(concept_ids)
        return service.start(current_user, **options)
    except QuickReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.get(
    "/learner/me/quick-review/sessions/{session_id}/next",
    response_model=VideoLearningSessionNext,
    response_model_exclude_none=True,
)
def next_quick_review_question(
    session_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> VideoLearningSessionNext:
    """The next stored question of the learner's own batch; nothing is generated and no model is called."""
    try:
        return service.next(current_user, session_id)
    except QuickReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=503, detail={
            "code": "practice_temporarily_unavailable",
            "message": "Practice is temporarily unavailable. Please retry.",
        }) from exc


@router.post("/learner/me/quick-review/sessions/{session_id}/activities/{activity_id}/skip",
             response_model=QuickReviewSkipView)
def skip_quick_review_item(
    session_id: UUID,
    activity_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> QuickReviewSkipView:
    """M1 S7d: "Bỏ mục này": the word leaves Quick review; not an answer, no FSRS change, not known."""
    try:
        return service.skip(current_user, session_id, activity_id)
    except QuickReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.get("/learner/me/quick-review/skips", response_model=QuickReviewSkipsView)
def list_quick_review_skips(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> QuickReviewSkipsView:
    """M1 S7d: the learner's words that are out of Quick review (shown in My Words)."""
    return service.skipped(current_user)


@router.delete("/learner/me/quick-review/skips/{concept_id}", status_code=status.HTTP_204_NO_CONTENT)
def restore_quick_review_word(
    concept_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: QuickReviewService = Depends(get_quick_review_service),
) -> None:
    """M1 S7d: bring a word back into Quick review (removes only this learner's own row)."""
    service.restore(current_user, concept_id)


router.include_router(grammar_review_router)


@router.get("/learner/me/progress/pronunciation")
def read_pronunciation_progress(
    language: str = Query(min_length=2, max_length=16),
    current_user: CurrentUser = Depends(require_authenticated_user),
    scores=Depends(get_pronunciation_scores),
) -> dict:
    """Daily average Azure scores and the most often weak words of the signed-in learner (90 days)."""
    since = datetime.now(UTC) - timedelta(days=90)
    return pronunciation_progress(scores.rows_since(current_user.id, language_code=language, since=since))

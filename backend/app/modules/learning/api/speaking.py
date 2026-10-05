"""Learner speaking practice (ADR-014): shadowing and JAM.

Learners submit only selectors and raw audio. The backend chooses references,
calls speech providers and returns non-evidential practice feedback.
"""
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.modules.identity.api.dependencies import require_authenticated_user
from app.bootstrap.wiring.speaking import (
    get_jam_practice_service,
    get_shadowing_practice_service,
    get_speaking_rate_limiter,
)
from app.platform.rate_limit import SlidingWindowLimiter
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.jam import JamPracticeService
from app.modules.learning.application.shadowing import ShadowingPracticeService
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.speaking_views import (
    JamLiveView,
    JamReportView,
    JamSessionView,
    JamTopicListView,
    ShadowingAssessmentView,
)
from app.modules.learning.domain.speech_audio import SpeechAudio, SpeechAudioError, parse_wav

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 2_600_000
SHADOWING_MAX_MS = 60_000
JAM_CHUNK_MAX_MS = 12_000
JAM_REPORT_MAX_MS = 75_000
_STATUS = {"not_found": 404, "conflict": 409, "unsupported": 422, "invalid_input": 422, "unavailable": 503}


class JamStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic_id: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")


def _read_audio(upload: UploadFile, *, max_duration_ms: int, min_duration_ms: int = 300) -> SpeechAudio:
    data = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, {"code": "audio_too_large", "message": "The recording is too large."})
    try:
        return parse_wav(data, max_duration_ms=max_duration_ms, min_duration_ms=min_duration_ms)
    except SpeechAudioError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc


def _limit(limiter: SlidingWindowLimiter, user: CurrentUser, action: str) -> None:
    if not limiter.allow(str(user.id), action):
        raise HTTPException(429, {"code": "speaking_rate_limited",
                                  "message": "Too many speaking requests. Please wait a moment."})


def _call(operation):
    try:
        return operation()
    except SpeakingPracticeError as exc:
        raise HTTPException(_STATUS.get(exc.kind, 503), {"code": exc.code, "message": str(exc)}) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Speaking practice failed")
        raise HTTPException(503, {"code": "speech_service_unavailable",
                                  "message": "Speech practice is temporarily unavailable."}) from exc


@router.post(
    "/learner/me/library/videos/{library_item_id}/shadowing/assessments",
    response_model=ShadowingAssessmentView,
)
def assess_shadowing_attempt(
    library_item_id: UUID,
    segment_id: UUID = Form(...),
    audio: UploadFile = File(...),
    user: CurrentUser = Depends(require_authenticated_user),
    service: ShadowingPracticeService = Depends(get_shadowing_practice_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "shadowing")
    parsed = _read_audio(audio, max_duration_ms=SHADOWING_MAX_MS)
    return _call(lambda: service.assess(user, library_item_id, segment_id, parsed))


@router.get("/learner/me/speaking/jam/topics", response_model=JamTopicListView)
def list_jam_topics(
    user: CurrentUser = Depends(require_authenticated_user),
    service: JamPracticeService = Depends(get_jam_practice_service),
):
    return _call(lambda: service.topics(user))


@router.post("/learner/me/speaking/jam/sessions", response_model=JamSessionView)
def start_jam_session(
    request: JamStartRequest,
    user: CurrentUser = Depends(require_authenticated_user),
    service: JamPracticeService = Depends(get_jam_practice_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "jam_start")
    return _call(lambda: service.start(user, request.topic_id))


@router.post("/learner/me/speaking/jam/live", response_model=JamLiveView)
def transcribe_jam_chunk(
    ticket: str = Form(..., min_length=1, max_length=8192),
    sequence: int = Form(..., ge=0, le=30),
    audio: UploadFile = File(...),
    user: CurrentUser = Depends(require_authenticated_user),
    service: JamPracticeService = Depends(get_jam_practice_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "jam_live")
    parsed = _read_audio(audio, max_duration_ms=JAM_CHUNK_MAX_MS, min_duration_ms=200)
    return _call(lambda: service.live(user, ticket, sequence, parsed))


@router.post("/learner/me/speaking/jam/report", response_model=JamReportView)
def report_jam_session(
    ticket: str = Form(..., min_length=1, max_length=8192),
    audio: UploadFile = File(...),
    user: CurrentUser = Depends(require_authenticated_user),
    service: JamPracticeService = Depends(get_jam_practice_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "jam_report")
    parsed = _read_audio(audio, max_duration_ms=JAM_REPORT_MAX_MS, min_duration_ms=1000)
    return _call(lambda: service.report(user, ticket, parsed))

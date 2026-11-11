"""Learner speaking practice: shadowing and JAM; voice companion.

Learners submit only selectors and raw audio. The backend chooses references,
calls speech providers and returns non-evidential practice feedback.
"""
import logging
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.modules.identity.api.dependencies import require_authenticated_user
from app.bootstrap.wiring.speaking import (
    get_companion_service,
    get_jam_practice_service,
    get_shadowing_practice_service,
    get_word_speech_service,
    get_speaking_rate_limiter,
)
from app.platform.rate_limit import SlidingWindowLimiter
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.companion import CompanionService
from app.modules.learning.application.companion_views import CompanionFinishView, CompanionTurnView, CompanionScenarioView
from app.modules.learning.application.jam import JamPracticeService
from app.modules.learning.application.shadowing import ShadowingPracticeService
from app.modules.learning.application.word_speech import WordPronunciationView, WordSpeechService
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.speaking_views import (
    JamLiveView,
    JamReportView,
    JamSessionView,
    JamTopicListView,
    ShadowingAssessmentView,
)
from app.modules.learning.domain.companion import MAX_COMPANION_TICKET_CHARS, CompanionEntry
from app.modules.learning.domain.speech_audio import SpeechAudio, SpeechAudioError, parse_wav

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 2_600_000
SHADOWING_MAX_MS = 60_000
WORD_MAX_MS = 8_000
JAM_CHUNK_MAX_MS = 12_000
JAM_REPORT_MAX_MS = 75_000
COMPANION_TURN_MAX_MS = 15_000
_STATUS = {"not_found": 404, "conflict": 409, "unsupported": 422, "invalid_input": 422, "unavailable": 503}


class JamStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic_id: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")


class CompanionStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry: CompanionEntry
    library_item_id: UUID | None = None
    segment_id: UUID | None = None
    topic_id: UUID | None = None
    scenario_id: str | None = Field(default=None, min_length=1, max_length=40)
    swap_roles: bool = False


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


@router.get("/learner/me/dictionary/audio")
def read_word_audio(
    language_code: str = Query(min_length=2, max_length=16),
    text: str = Query(min_length=1, max_length=60),
    user: CurrentUser = Depends(require_authenticated_user),
    service: WordSpeechService = Depends(get_word_speech_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "word_audio")
    data = _call(lambda: service.audio(language_code.strip().casefold(), text))
    return Response(content=data, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=2592000"})


@router.post("/learner/me/dictionary/pronunciation", response_model=WordPronunciationView)
def assess_word_pronunciation(
    language_code: str = Form(min_length=2, max_length=16),
    text: str = Form(min_length=1, max_length=60),
    audio: UploadFile = File(...),
    user: CurrentUser = Depends(require_authenticated_user),
    service: WordSpeechService = Depends(get_word_speech_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "shadowing")
    parsed = _read_audio(audio, max_duration_ms=WORD_MAX_MS)
    return _call(lambda: service.assess(user, language_code.strip().casefold(), text, parsed))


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


@router.post("/learner/me/companion/sessions", response_model=CompanionTurnView)
def start_companion_session(
    request: CompanionStartRequest,
    user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionService = Depends(get_companion_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "companion_start")
    return _call(lambda: service.start(user, request.entry, request.library_item_id,
        request.segment_id, request.topic_id,
        **({"scenario_id": request.scenario_id, "swap_roles": request.swap_roles} if request.scenario_id else {})))


@router.get("/learner/me/companion/scenarios", response_model=list[CompanionScenarioView])
def list_companion_scenarios(
    user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionService = Depends(get_companion_service),
):
    return _call(lambda: service.scenarios(user))


@router.post("/learner/me/companion/turns", response_model=CompanionTurnView)
def take_companion_turn(
    session_ticket: str = Form(..., min_length=1, max_length=MAX_COMPANION_TICKET_CHARS),
    audio: UploadFile = File(...),
    day: date | None = Form(None, description="The learner's local date; names the plan for follow-ups"),
    user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionService = Depends(get_companion_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "companion_turn")
    parsed = _read_audio(audio, max_duration_ms=COMPANION_TURN_MAX_MS, min_duration_ms=300)
    return _call(lambda: service.turn(user, session_ticket, parsed, day=day))


@router.post("/learner/me/companion/finish", response_model=CompanionFinishView)
def finish_companion_session(
    session_ticket: str = Form(..., min_length=1, max_length=MAX_COMPANION_TICKET_CHARS),
    day: date | None = Form(None, description="The learner's local date; names the plan for follow-ups"),
    user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionService = Depends(get_companion_service),
    limiter: SlidingWindowLimiter = Depends(get_speaking_rate_limiter),
):
    _limit(limiter, user, "companion_start")
    return _call(lambda: service.finish(user, session_ticket, day=day))

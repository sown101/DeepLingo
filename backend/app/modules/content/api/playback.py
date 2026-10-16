import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.content.application.concept_interaction_views import ConceptInteractionView
from app.modules.content.application.playback_views import PlayableVideo, VideoTranscriptView
from app.modules.content.application.concept_interaction import (
    ConceptInteractionError,
    ConceptInteractionService,
)
from app.modules.content.application.library import LearnerLibraryError
from app.modules.content.application.playback import VideoPlaybackService
from app.modules.content.application.word_concepts import DictionarySearchEntryView, WordConceptService
from app.modules.content.application.word_lookup import WordLookupRequest, WordLookupService, WordLookupView
from app.platform.rate_limit import SlidingWindowLimiter
from app.bootstrap.wiring.content import (
    get_concept_interaction_service,
    get_video_playback_service,
    get_word_concept_service,
    get_word_lookup_limiter,
    get_word_lookup_service,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _safe_call(operation, user, item_id):
    try:
        return operation(user, item_id)
    except LearnerLibraryError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc)}) from exc
    except Exception as exc:
        logger.exception("Video read failed")
        raise HTTPException(503, {"code": "video_service_unavailable", "message": "Video service is temporarily unavailable."}) from exc


@router.get("/learner/me/library/videos/{library_item_id}/playback", response_model=PlayableVideo)
def get_playable_video(library_item_id: UUID, user: CurrentUser = Depends(require_authenticated_user),
                       service: VideoPlaybackService = Depends(get_video_playback_service)):
    return _safe_call(service.playable, user, library_item_id)


@router.get("/learner/me/library/videos/{library_item_id}/transcript", response_model=VideoTranscriptView)
def get_video_transcript(library_item_id: UUID, user: CurrentUser = Depends(require_authenticated_user),
                         service: VideoPlaybackService = Depends(get_video_playback_service)):
    return _safe_call(service.transcript, user, library_item_id)


@router.get(
    "/learner/me/library/videos/{library_item_id}/learning-objects/{learning_object_id}/concept",
    response_model=ConceptInteractionView,
)
def get_concept_for_occurrence(
    library_item_id: UUID,
    learning_object_id: UUID,
    user: CurrentUser = Depends(require_authenticated_user),
    service: ConceptInteractionService = Depends(get_concept_interaction_service),
):
    try:
        return service.get(user, library_item_id, learning_object_id)
    except ConceptInteractionError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc)}) from exc
    except Exception as exc:
        logger.exception("Concept interaction read failed")
        raise HTTPException(503, {"code": "concept_service_unavailable",
                                  "message": "Concept is temporarily unavailable."}) from exc


@router.post("/learner/me/library/videos/{library_item_id}/lookup", response_model=WordLookupView)
def lookup_word(
    library_item_id: UUID,
    request: WordLookupRequest,
    user: CurrentUser = Depends(require_authenticated_user),
    service: WordLookupService = Depends(get_word_lookup_service),
    limiter: SlidingWindowLimiter = Depends(get_word_lookup_limiter),
):
    """Meaning of any word or phrase the learner selects in the transcript (read-only)."""
    if not limiter.allow(str(user.id), "lookup"):
        raise HTTPException(429, {"code": "lookup_rate_limited",
                                  "message": "Too many lookups. Please wait a moment."})
    try:
        return service.lookup(user, library_item_id, request)
    except LearnerLibraryError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc)}) from exc
    except Exception as exc:
        logger.exception("Word lookup failed")
        raise HTTPException(503, {"code": "lookup_unavailable",
                                  "message": "Lookup is temporarily unavailable."}) from exc


@router.get("/learner/me/dictionary/search", response_model=list[DictionarySearchEntryView])
def search_dictionary(
    language_code: str = Query(min_length=2, max_length=16),
    q: str = Query(min_length=1, max_length=80),
    user: CurrentUser = Depends(require_authenticated_user),
    service: WordConceptService = Depends(get_word_concept_service),
    limiter: SlidingWindowLimiter = Depends(get_word_lookup_limiter),
):
    """Dictionary senses for adding a word by hand (ADR-020). Read-only reference data."""
    if not limiter.allow(str(user.id), "lookup"):
        raise HTTPException(429, {"code": "lookup_rate_limited",
                                  "message": "Too many lookups. Please wait a moment."})
    return service.search(language_code=language_code.strip().casefold(), query=q)

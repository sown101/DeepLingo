import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.modules.identity.api.dependencies import require_authenticated_user
from app.platform.supabase import supabase_service
from app.modules.identity.contracts import CurrentUser
from app.domain.models.concept_interaction import ConceptInteractionView
from app.domain.models.video_playback import PlayableVideo, VideoTranscriptView
from app.domain.services.concept_interaction import ConceptInteractionError, ConceptInteractionService
from app.domain.services.learner_library import LearnerLibraryError
from app.domain.services.video_playback import VideoPlaybackService
from app.repositories.v3.learner_videos import LearnerVideoRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.playback_transcripts import PlaybackTranscriptRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.repositories.v3.videos import VideoRepository

router = APIRouter()
logger = logging.getLogger(__name__)


def get_video_playback_service():
    if supabase_service is None:
        raise HTTPException(503, "Video service is temporarily unavailable.")
    return VideoPlaybackService(
        library=LearnerVideoRepository(supabase_service), videos=VideoRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service), aggregate=PlaybackTranscriptRepository(supabase_service),
        preferences=UserLanguagePreferenceRepository(supabase_service),
    )


def get_concept_interaction_service():
    if supabase_service is None:
        raise HTTPException(503, "Concept service is temporarily unavailable.")
    return ConceptInteractionService(
        library=LearnerVideoRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        preferences=UserLanguagePreferenceRepository(supabase_service),
    )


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

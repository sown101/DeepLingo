"""Owner-scoped video practice using the existing planner and activity pipeline."""

import logging
from uuid import UUID

from app.modules.learning.domain.persistence import PersistActivityRequest
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.planner import (
    PlannerConstraints,
    PlannerRequest,
    PlannerSessionType,
    PlanningGoal,
)
from app.modules.learning.application.video_learning_views import (
    VideoLearningSessionNext,
    VideoLearningSessionStart,
)
from app.modules.learning.domain.audio_context import resolve_source_audio_context
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.application.generation import ActivityGenerationService
from app.modules.learning.application.persistence import ActivityPersistenceService
from app.modules.learning.application.validation import ActivityValidationService
from app.modules.learning.application.planner import PlannerError, PlannerService
from app.modules.content.contracts import prepared_context
from app.modules.learning.domain.video_cloze import video_cloze_span


VIDEO_LEARNING_POLICY_VERSION = "v6a7-video-learning-v1"
VIDEO_PRACTICE_MAX_ACTIVITIES = 3
VIDEO_PRACTICE_ACTIVITY_TYPES = {ActivityType.CLOZE, ActivityType.DICTATION}
logger = logging.getLogger(__name__)


class VideoLearningSessionError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str):
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class VideoLearningSessionService:
    def __init__(
        self, *, library, videos, transcripts, segments, learning_objects, concepts,
        preferences, planner: PlannerService, sessions, activities,
        generation: ActivityGenerationService, validation: ActivityValidationService,
        persistence: ActivityPersistenceService, execution: ExecutionDeliveryService,
        attempts, assessments, assessment_applications,
    ):
        self.library = library
        self.videos = videos
        self.transcripts = transcripts
        self.segments = segments
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.preferences = preferences
        self.planner = planner
        self.sessions = sessions
        self.activities = activities
        self.generation = generation
        self.validation = validation
        self.persistence = persistence
        self.execution = execution
        self.attempts = attempts
        self.assessments = assessments
        self.assessment_applications = assessment_applications

    def start_or_resume(self, user: CurrentUser, library_item_id: UUID) -> VideoLearningSessionStart:
        association = self._owned_item(user, library_item_id)
        video = self.videos.get_by_id(association.video_id)
        if video is None:
            raise self._not_found()
        if video.learning_status != "ready" or video.learning_object_count < 1:
            raise VideoLearningSessionError(
                "Practice material is not ready for this video.", status_code=409, code="learning_not_ready",
            )
        preference = self.preferences.get_by_language_for_user(
            user_id=user.id, language_code=video.original_language_code,
        )
        support_language = (preference.support_language_code or "").strip().casefold() if preference else ""
        if not support_language or support_language != video.learning_prepared_language_code:
            raise VideoLearningSessionError(
                "Practice material is not ready for this language profile.",
                status_code=409, code="learning_language_not_ready",
            )
        pool, concepts_by_id, executable_by_object = self._usable_objects(video, support_language)
        if not pool:
            raise VideoLearningSessionError(
                "No practice items are available for this video.", status_code=409, code="practice_unavailable",
            )
        request = PlannerRequest(
            goal=PlanningGoal.VOCABULARY,
            constraints=PlannerConstraints(
                target_language_code=video.original_language_code,
                max_activities=VIDEO_PRACTICE_MAX_ACTIVITIES,
                session_type=PlannerSessionType.PRACTICE,
            ),
        )
        try:
            ordering = self.planner.order_candidates_for_learning_objects(
                user, request, pool,
                allowed_activity_types=VIDEO_PRACTICE_ACTIVITY_TYPES,
                max_per_concept=1,
                trusted_concepts=concepts_by_id,
                executable_activity_types_by_object=executable_by_object,
            )
        except PlannerError as exc:
            raise VideoLearningSessionError(
                "No practice items are available for this video.", status_code=409, code="practice_unavailable",
            ) from exc
        if not ordering.ordered_candidates:
            raise VideoLearningSessionError(
                "No practice items are available for this video.", status_code=409, code="practice_unavailable",
            )
        selected = [
            {
                "position": item.sequence_position,
                "learning_object_id": str(item.selected_candidate.scored_candidate.candidate.learning_object_id),
                "concept_id": str(item.selected_candidate.scored_candidate.candidate.concept_id),
                "activity_type": item.selected_candidate.scored_candidate.candidate.activity_type.value,
            }
            for item in ordering.ordered_candidates
        ]
        try:
            session, created = self.sessions.start_or_resume_video_learning_session(
                user_id=user.id, library_item_id=library_item_id, video_id=video.id,
                language_code=video.original_language_code, support_language_code=support_language,
                policy_version=VIDEO_LEARNING_POLICY_VERSION, selected=selected,
            )
        except Exception as exc:
            raise VideoLearningSessionError(
                "Practice is temporarily unavailable.", status_code=503, code="practice_start_unavailable",
            ) from exc
        activities = self.activities.list_for_session(session.id)
        if not activities:
            raise VideoLearningSessionError(
                "Practice is temporarily unavailable.", status_code=503, code="practice_start_unavailable",
            )
        next_id = next((item.id for item in activities if not self._completed(user, item.id)), None)
        status = session.status
        if next_id is None:
            self.sessions.update_status_for_user(session_id=session.id, user_id=user.id, status="completed")
            status = "completed"
        return VideoLearningSessionStart(
            session_id=session.id, status=status, created=created,
            activity_count=len(activities), next_session_activity_id=next_id,
        )

    def next_activity(self, user: CurrentUser, session_id: UUID) -> VideoLearningSessionNext:
        session = self._owned_session(user, session_id)
        activities = self.activities.list_for_session(session.id)
        if not activities:
            raise VideoLearningSessionError(
                "Practice is temporarily unavailable.", status_code=503, code="practice_unavailable",
            )
        completed = {item.id for item in activities if self._completed(user, item.id)}
        if len(completed) == len(activities):
            if session.status != "completed":
                self.sessions.update_status_for_user(session_id=session.id, user_id=user.id, status="completed")
            return VideoLearningSessionNext(
                session_id=session.id, status="completed", activity_count=len(activities),
                completed_count=len(completed),
            )
        activity = next(item for item in activities if item.id not in completed)
        phase = "generation"
        try:
            if activity.status != "active" or not activity.prompt_payload:
                generated = self.generation.generate(user, activity.id)
                if generated.generated_activity is None:
                    raise ValueError("generation_deferred")
                phase = "validation"
                validated = self.validation.validate(user, activity.id, generated.generated_activity)
                if validated.validated_activity is None:
                    raise ValueError("generation_rejected")
                phase = "persistence"
                persisted = self.persistence.persist(
                    user, activity.id,
                    PersistActivityRequest(validated_activity=validated.validated_activity),
                )
                if persisted.persisted_activity is None:
                    raise ValueError("materialization_conflict")
            phase = "execution"
            execution = self.execution.get_execution(user, activity.id)
        except Exception as exc:
            # Reconcile only a durable, owner-checked winner, never the failed
            # request's generated candidate. A missing/malformed row still fails.
            try:
                fresh = self.activities.get_by_id(activity.id)
                if fresh is not None and fresh.status == "active" and fresh.prompt_payload:
                    execution = self.execution.get_execution(user, activity.id)
                    return VideoLearningSessionNext(
                        session_id=session.id, status="active", activity_count=len(activities),
                        completed_count=len(completed), current_activity=execution,
                    )
            except Exception:
                pass
            logger.warning(
                "video_learning_materialization_failed session_id=%s activity_id=%s phase=%s error_type=%s",
                session.id, activity.id, phase, type(exc).__name__,
            )
            return VideoLearningSessionNext(
                session_id=session.id, status="materialization_failed", activity_count=len(activities),
                completed_count=len(completed),
            )
        return VideoLearningSessionNext(
            session_id=session.id, status="active", activity_count=len(activities),
            completed_count=len(completed), current_activity=execution,
        )

    def _usable_objects(self, video, support_language: str):
        tracks = sorted(
            (item for item in self.transcripts.list_for_video(video.id)
             if item.is_original and item.language_code == video.original_language_code),
            key=lambda item: (item.source != "caption_track", str(item.id)),
        )
        if not tracks:
            return [], {}, {}
        segments = {item.id: item for item in self.segments.list_for_transcript(tracks[0].id)}
        objects = self.learning_objects.list_for_video(video.id)
        concepts_by_id = {
            item.id: item for item in self.concepts.list_by_ids(
                list({row.concept_id for row in objects}),
            )
        }
        usable = []
        executable_by_object = {}
        for item in objects:
            segment = segments.get(item.transcript_segment_id)
            concept = concepts_by_id.get(item.concept_id)
            start, end = item.start_codepoint, item.end_codepoint
            if (item.id is None or segment is None or concept is None
                    or concept.language_code != video.original_language_code
                    or start is None or end is None
                    or not 0 <= start < end <= len(segment.text)
                    or segment.text[start:end] != item.evidence_text):
                continue
            prepared = prepared_context(
                item.raw_ai_diagnostics, concept_id=str(concept.id), sense_key=concept.sense_key,
                source_language_code=video.original_language_code,
                support_language_code=support_language,
            )
            if prepared is None or not isinstance(prepared.get("explanation"), str) or not prepared["explanation"].strip():
                continue
            executable = set()
            if video_cloze_span(item, segment) is not None:
                executable.add(ActivityType.CLOZE)
            audio_context = resolve_source_audio_context(
                learning_object=item, segment=segment, transcript=tracks[0], video=video,
            )
            if audio_context is not None and audio_context.is_available:
                executable.add(ActivityType.DICTATION)
            if executable:
                usable.append(item)
                executable_by_object[item.id] = executable
        return sorted(usable, key=lambda item: str(item.id)), concepts_by_id, executable_by_object

    def _completed(self, user: CurrentUser, activity_id: UUID) -> bool:
        for attempt in self.attempts.list_for_activity_user(activity_id=activity_id, user_id=user.id):
            assessment = self.assessments.get_first_for_attempt(attempt.id) if attempt.id else None
            if assessment is not None and assessment.id is not None and self.assessment_applications.get_for_assessment(
                assessment_id=assessment.id, user_id=user.id,
            ) is not None:
                return True
        return False

    def _owned_item(self, user: CurrentUser, library_item_id: UUID):
        item = self.library.get_for_user(library_item_id=library_item_id, user_id=user.id)
        if item is None:
            raise self._not_found()
        return item

    def _owned_session(self, user: CurrentUser, session_id: UUID):
        session = self.sessions.get_for_user(session_id=session_id, user_id=user.id)
        goal = session.goal if session is not None and isinstance(session.goal, dict) else {}
        if (session is None or session.type != "practice" or goal.get("origin") != "video_learning"
                or goal.get("session_policy_version") != VIDEO_LEARNING_POLICY_VERSION):
            raise self._not_found()
        try:
            library_item_id = UUID(str(goal["library_item_id"]))
            video_id = UUID(str(goal["video_id"]))
        except (KeyError, ValueError, TypeError):
            raise self._not_found() from None
        if self._owned_item(user, library_item_id).video_id != video_id:
            raise self._not_found()
        return session

    @staticmethod
    def _not_found():
        return VideoLearningSessionError("Library item not found.", status_code=404, code="library_item_not_found")

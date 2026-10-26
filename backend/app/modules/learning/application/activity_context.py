"""Trusted, owner-checked context of one SessionActivity: its session, occurrence, Concept, transcript
and video. Reads only; generating an activity (generation.py) and delivering a stored one (execution.py)
both start here, so a path that only delivers stored activities never builds a model provider.
"""
from dataclasses import dataclass
from uuid import UUID

from app.kernel.activity_types import ActivityType
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.ports import (
    ConceptReader,
    LanguagePreferenceReader,
    LearningObjectReader,
    LearningSessionReader,
    SegmentRomanizationReader,
    SegmentTranslationReader,
    SessionActivityReader,
    TranscriptSegmentReader,
    VideoReader,
    VideoTranscriptReader,
)
from app.modules.learning.domain.activity import ActivityGenerationRequest, GenerationContext
from app.modules.learning.domain.activity_builders import (
    VIDEO_PRACTICE_ORIGINS,
    ActivityCapabilityRegistry,
    ActivityGenerationError,
    normalize_language,
)
from app.modules.learning.domain.audio_context import resolve_source_audio_context
from app.modules.learning.domain.session import LearningSession, SessionActivity


@dataclass(frozen=True)
class GroundingChain:
    """A stored question and its trusted source rows, read in one consistent snapshot (Quick review's
    next): the same checks run on them as on rows read one by one, without reading them again."""

    activity: SessionActivity
    learning_object: object | None
    concept: object | None
    transcript_segment: object | None
    transcript: object | None


class ActivityContextService:
    def __init__(
        self,
        *,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader,
        transcript_segments: TranscriptSegmentReader,
        transcripts: VideoTranscriptReader,
        videos: VideoReader | None = None,
        translations: SegmentTranslationReader | None = None,
        romanizations: SegmentRomanizationReader | None = None,
        language_preferences: LanguagePreferenceReader | None = None,
        registry: ActivityCapabilityRegistry | None = None,
    ):
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.transcript_segments = transcript_segments
        self.transcripts = transcripts
        self.videos = videos
        self.translations = translations
        self.romanizations = romanizations
        self.language_preferences = language_preferences
        self.registry = registry or ActivityCapabilityRegistry()

    def build_request(self, current_user: CurrentUser, session_activity_id: UUID, *,
                      session: LearningSession | None = None, for_delivery: bool = False,
                      chain: GroundingChain | None = None) -> ActivityGenerationRequest:
        """`session`: the activity's session, already read for this user; the activity itself is still read
        again unless `chain` holds it with its source rows from the same snapshot. `for_delivery`: only
        what checking a stored activity needs (execution.py): no segment translation or romanization,
        and the video only for dictation audio."""
        if chain is not None:
            activity = chain.activity
            if (session is None or activity.id != session_activity_id or activity.session_id != session.id
                    or session.user_id != current_user.id):
                raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        elif session is None:
            activity, session = self._authorized(current_user, session_activity_id)
        else:
            activity = self.activities.get_by_id(session_activity_id)
            if activity is None:
                raise ActivityGenerationError("SessionActivity not found")
            if activity.session_id != session.id or session.user_id != current_user.id:
                raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        if activity.learning_object_id is None:
            raise ActivityGenerationError("SessionActivity is not grounded to a LearningObject")
        learning_object = (chain.learning_object if chain is not None
                           else self.learning_objects.get_by_id(activity.learning_object_id))
        if learning_object is not None and learning_object.id != activity.learning_object_id:
            raise ActivityGenerationError("LearningObject does not match SessionActivity")
        if learning_object is None:
            raise ActivityGenerationError("LearningObject not found for SessionActivity")
        concept_id = activity.concept_id or learning_object.concept_id
        if activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise ActivityGenerationError("SessionActivity concept does not match LearningObject concept")
        concept = chain.concept if chain is not None else self.concepts.get_by_id(concept_id)
        if concept is not None and concept.id != concept_id:
            raise ActivityGenerationError("Concept does not match SessionActivity")
        if concept is None:
            raise ActivityGenerationError("Concept not found for SessionActivity")
        if normalize_language(concept.language_code) != normalize_language(session.language_code):
            raise ActivityGenerationError("Session language does not match Concept language")
        if chain is not None:
            transcript_segment, transcript = chain.transcript_segment, chain.transcript
            if transcript_segment is not None and transcript_segment.id != learning_object.transcript_segment_id:
                raise ActivityGenerationError("TranscriptSegment does not match LearningObject")
            if transcript is not None and transcript_segment is not None and transcript.id != transcript_segment.transcript_id:
                raise ActivityGenerationError("VideoTranscript does not match TranscriptSegment")
        else:
            transcript_segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
            transcript = self.transcripts.get_by_id(transcript_segment.transcript_id) if transcript_segment else None
        if transcript_segment is None:
            raise ActivityGenerationError("TranscriptSegment not found for SessionActivity")
        if transcript is None:
            raise ActivityGenerationError("VideoTranscript not found for SessionActivity")
        if normalize_language(transcript.language_code) != normalize_language(session.language_code):
            raise ActivityGenerationError("Session language does not match VideoTranscript language")
        needs_video = not for_delivery or activity.activity_type == ActivityType.DICTATION
        video = self.videos.get_by_id(learning_object.video_id) if self.videos is not None and needs_video else None
        audio_context = resolve_source_audio_context(
            learning_object=learning_object,
            segment=transcript_segment,
            transcript=transcript,
            video=video,
        )
        capability = self.registry.resolve(
            activity.activity_type,
            video_learning=(
                session.type == "practice" and isinstance(session.goal, dict)
                and session.goal.get("origin") in VIDEO_PRACTICE_ORIGINS
            ),
        )
        support_language_code = None
        translation_language_code = session.language_code
        if activity.activity_type in {ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD}:
            if self.language_preferences is None:
                raise ActivityGenerationError("Trusted learner language profile is required for semantic text generation")
            preference = self.language_preferences.get_by_language_for_user(
                user_id=current_user.id,
                language_code=session.language_code,
            )
            if preference is None or not normalize_language(preference.support_language_code or ""):
                raise ActivityGenerationError("Trusted support language is required for semantic text generation")
            if normalize_language(preference.language_code) != normalize_language(session.language_code):
                raise ActivityGenerationError("Learner language profile does not match Session language")
            support_language_code = normalize_language(preference.support_language_code or "")
            translation_language_code = support_language_code
        translation = (
            self.translations.get_by_segment_language(
                learning_object.transcript_segment_id,
                translation_language_code,
            )
            if self.translations is not None and not for_delivery
            else None
        )
        romanizations = (
            self.romanizations.list_for_segment(learning_object.transcript_segment_id)
            if self.romanizations is not None and not for_delivery
            else []
        )
        context = GenerationContext(
            user_id=current_user.id,
            session=session,
            session_activity=activity,
            learning_object=learning_object,
            concept=concept,
            video=video,
            transcript_segment=transcript_segment,
            transcript=transcript,
            translation=translation,
            support_language_code=support_language_code,
            romanizations=romanizations,
            evidence_policy=capability.evidence_policy,
            audio_context=audio_context,
        )
        return ActivityGenerationRequest(
            user_id=current_user.id,
            session_activity_id=activity.id,
            activity_type=activity.activity_type,
            language_code=session.language_code,
            learning_object_id=learning_object.id,
            concept_id=concept.id,
            context=context,
            capability=capability,
        )

    def authorized_activity(self, current_user: CurrentUser,
                            session_activity_id: UUID) -> tuple[SessionActivity, LearningSession]:
        """The activity and its session when the session belongs to the authenticated user."""
        return self._authorized(current_user, session_activity_id)

    def _authorized(self, current_user: CurrentUser,
                    session_activity_id: UUID) -> tuple[SessionActivity, LearningSession]:
        activity = self.activities.get_by_id(session_activity_id)
        if activity is None:
            raise ActivityGenerationError("SessionActivity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        return activity, session

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learning import get_video_learning_service
from app.modules.learning.application.views import (
    ActivityExecution,
    ActivityExecutionResult,
    ClozeExecution,
)
from app.modules.learning.domain.activity import ActivityGenerationStrategy, GeneratedActivity
from app.modules.learning.domain.validation import ValidatedActivity
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.content.domain.catalog import Language, TranscriptSegment, Video, VideoTranscript
from app.modules.learner.domain.models import UserLanguagePreference
from app.modules.learning.application.video_learning import (
    VIDEO_LEARNING_POLICY_VERSION,
    VideoLearningSessionError,
    VideoLearningSessionService,
)
from app.main import app


USER = UUID("11111111-1111-1111-1111-111111111111")
OTHER = UUID("22222222-2222-2222-2222-222222222222")
VIDEO = UUID("33333333-3333-3333-3333-333333333333")
LIBRARY_ITEM = UUID("44444444-4444-4444-4444-444444444444")
TRANSCRIPT = UUID("55555555-5555-5555-5555-555555555555")
SEGMENT = UUID("66666666-6666-6666-6666-666666666666")
SESSION = UUID("77777777-7777-7777-7777-777777777777")


def user(user_id=USER):
    return CurrentUser(id=user_id, role="authenticated", claims={})


def concept(concept_id, sense):
    return Concept(id=concept_id, language_code="en", type=ConceptType.VOCABULARY,
                   canonical_text="bank", normalized_text="bank", sense_key=sense)


def learning_object(concept_id, *, diagnostics=True):
    sense = "river" if concept_id.int % 2 else "finance"
    enrichment = {
        "concept_id": str(concept_id), "concept_sense_key": sense,
        "source_language_code": "en", "target_language_code": "vi",
        "contextual_meaning": "nghĩa", "explanation": "giải thích",
    }
    return LearningObject(
        id=uuid4(), concept_id=concept_id, video_id=VIDEO,
        transcript_segment_id=SEGMENT, evidence_text="bank",
        start_codepoint=0, end_codepoint=4, start_ms=0, end_ms=3000,
        supported_activity_types=["watch", "notice", "mcq", "cloze", "dictation"],
        raw_ai_diagnostics={"enrichments": {"vi": enrichment}} if diagnostics else {},
    )


def make_video_service(*, ready=True):
    one_id = UUID("00000000-0000-0000-0000-000000000001")
    two_id = UUID("00000000-0000-0000-0000-000000000002")
    objects = [learning_object(one_id), learning_object(two_id), learning_object(one_id, diagnostics=False)]
    concepts = {one_id: concept(one_id, "river"), two_id: concept(two_id, "finance")}
    association = SimpleNamespace(id=LIBRARY_ITEM, user_id=USER, video_id=VIDEO)
    library = Mock()
    library.get_for_user.side_effect = lambda *, library_item_id, user_id: (
        association if library_item_id == LIBRARY_ITEM and user_id == USER else None
    )
    video = Video(
        id=VIDEO, external_video_id="natural", original_language_code="en", title="Natural",
        processing_status="transcript_ready", learning_status="ready" if ready else "processing",
        learning_object_count=2 if ready else 0, learning_prepared_language_code="vi",
    )
    videos = Mock()
    videos.get_by_id.return_value = video
    transcripts = Mock()
    transcripts.list_for_video.return_value = [VideoTranscript(
        id=TRANSCRIPT, video_id=VIDEO, language_code="en", is_original=True,
    )]
    segments = Mock()
    segments.list_for_transcript.return_value = [TranscriptSegment(
        id=SEGMENT, transcript_id=TRANSCRIPT, sequence_number=1,
        start_ms=0, end_ms=3000, text="bank near the river",
    )]
    learning_objects = Mock()
    learning_objects.list_for_video.return_value = objects
    concept_repo = Mock()
    concept_repo.get_by_id.side_effect = concepts.get
    concept_repo.list_by_ids.side_effect = lambda ids: [concepts[item] for item in ids if item in concepts]
    preferences = Mock()
    preferences.get_by_language_for_user.return_value = UserLanguagePreference(
        id=uuid4(), user_id=USER, language_code="en", support_language_code="vi",
    )
    session = LearningSession(
        id=SESSION, user_id=USER, language_code="en", type="practice", status="active",
        goal={"origin": "video_learning", "session_policy_version": VIDEO_LEARNING_POLICY_VERSION,
              "library_item_id": str(LIBRARY_ITEM), "video_id": str(VIDEO)},
    )
    sessions = Mock()
    sessions.get_for_user.return_value = session
    activities = Mock()
    activities.list_for_session.return_value = [
        SessionActivity(id=uuid4(), session_id=SESSION, concept_id=row.concept_id,
                        learning_object_id=row.id, activity_type=activity_type,
                        position=index + 1)
        for index, (row, activity_type) in enumerate(zip(objects[:2], [ActivityType.CLOZE, ActivityType.DICTATION]))
    ]
    answered = Mock()
    answered.applied_activity_ids.return_value = set()
    service = VideoLearningSessionService(
        library=library, videos=videos, transcripts=transcripts, segments=segments,
        learning_objects=learning_objects, concepts=concept_repo, preferences=preferences,
        sessions=sessions, activities=activities, generation=Mock(),
        validation=Mock(), persistence=Mock(), execution=Mock(), answered=answered,
    )
    return service, sessions


def test_next_completion_is_server_owned_and_library_scoped():
    service, sessions = make_video_service()
    service.answered.applied_activity_ids.side_effect = lambda *, user_id, activity_ids: set(activity_ids)
    result = service.next_activity(user(), SESSION)
    assert result.status == "completed"
    assert result.completed_count == result.activity_count == 2
    sessions.update_status_for_user.assert_called_once_with(
        session_id=SESSION, user_id=USER, status="completed",
    )
    with pytest.raises(VideoLearningSessionError) as denied:
        service.next_activity(user(OTHER), SESSION)
    assert denied.value.status_code == 404


def test_materialization_retry_keeps_same_session_activity_and_activity_type():
    service, _ = make_video_service()
    selected = service.activities.list_for_session.return_value[0]
    generated = GeneratedActivity(
        session_activity_id=selected.id,
        activity_type=selected.activity_type,
        prompt_payload={"activity_kind": "cloze", "cloze_text": "bank near the ______"},
        expected_response_payload={"answer": "bank"},
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version="test",
        status="generated",
    )
    service.generation.generate.side_effect = [
        RuntimeError("transient generation failure"),
        SimpleNamespace(generated_activity=generated),
    ]
    service.validation.validate.return_value = SimpleNamespace(
        validated_activity=ValidatedActivity(generated_activity=generated, validation_version="test"),
    )
    service.persistence.persist.return_value = SimpleNamespace(persisted_activity=object())
    service.execution.get_execution.return_value = ActivityExecutionResult(
        status="ready",
        activity=ActivityExecution(
            session_activity_id=selected.id,
            activity_type=selected.activity_type,
            language_code="en",
            execution=ClozeExecution(cloze_text="bank near the ______"),
        ),
    )

    failed = service.next_activity(user(), SESSION)
    retried = service.next_activity(user(), SESSION)

    assert failed.status == "materialization_failed"
    assert failed.completed_count == 0
    assert retried.status == "active"
    assert retried.current_activity.activity.session_activity_id == selected.id
    assert [call.args[1] for call in service.generation.generate.call_args_list] == [selected.id, selected.id]
    assert service.activities.list_for_session.return_value[0].activity_type == ActivityType.CLOZE
    service.persistence.persist.assert_called_once()


class FakeVerifier:
    def verify(self, _token):
        return user()



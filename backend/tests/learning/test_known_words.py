"""ADR-020: known words leave practice, saved words come first, and the known check."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from app.kernel.activity_types import ActivityType
from app.modules.learning.application.video_learning import (
    KNOWN_CHECK_POLICY_VERSION,
    VideoLearningSessionError,
)
from app.modules.learning.domain.session import LearningSession, SessionActivity
from tests.learning.test_video_learning_session import (
    LIBRARY_ITEM,
    OTHER,
    SESSION,
    USER,
    VIDEO,
    make_video_service,
    user,
)

ONE = UUID("00000000-0000-0000-0000-000000000001")
TWO = UUID("00000000-0000-0000-0000-000000000002")


def with_marks(service, *, saved=(), known=()):
    def reader(ids_set):
        store = Mock()
        store.concept_ids_for.side_effect = lambda user_id, ids: (
            {item for item in ids if item in ids_set} if user_id == USER else set())
        return store
    service.saved_concepts = reader(set(saved))
    service.known_concepts = reader(set(known))


def pools(planner):
    return [[row.concept_id for row in call.args[2]] for call in planner.order_candidates_for_learning_objects.call_args_list]


def test_known_words_are_left_out_of_new_practice():
    service, sessions, planner = make_video_service()
    with_marks(service, known=[ONE])

    service.start_or_resume(user(), LIBRARY_ITEM)

    assert pools(planner) == [[TWO]]


def test_every_word_known_is_a_clear_conflict_not_an_empty_session():
    service, sessions, planner = make_video_service()
    with_marks(service, known=[ONE, TWO])

    with pytest.raises(VideoLearningSessionError) as error:
        service.start_or_resume(user(), LIBRARY_ITEM)

    assert error.value.code == "practice_all_known"
    sessions.start_or_resume_video_learning_session.assert_not_called()


def test_saved_words_are_planned_first_and_the_rest_fill_unused_types():
    service, sessions, planner = make_video_service()
    with_marks(service, saved=[TWO])
    saved_only = SimpleNamespace(ordered_candidates=[SimpleNamespace(
        sequence_position=1, selected_candidate=SimpleNamespace(scored_candidate=SimpleNamespace(
            candidate=SimpleNamespace(learning_object_id=uuid4(), concept_id=TWO,
                                      activity_type=ActivityType.DICTATION))),
    )])
    rest = SimpleNamespace(ordered_candidates=[SimpleNamespace(
        sequence_position=1, selected_candidate=SimpleNamespace(scored_candidate=SimpleNamespace(
            candidate=SimpleNamespace(learning_object_id=uuid4(), concept_id=ONE,
                                      activity_type=ActivityType.CLOZE))),
    )])
    planner.order_candidates_for_learning_objects.side_effect = [saved_only, rest]

    service.start_or_resume(user(), LIBRARY_ITEM)

    assert pools(planner) == [[TWO], [ONE]]
    second = planner.order_candidates_for_learning_objects.call_args_list[1]
    assert second.kwargs["allowed_activity_types"] == {ActivityType.CLOZE}
    selected = sessions.start_or_resume_video_learning_session.call_args.kwargs["selected"]
    assert [(row["position"], row["concept_id"], row["activity_type"]) for row in selected] == [
        (1, str(TWO), "dictation"), (2, str(ONE), "cloze"),
    ]


def known_session():
    return LearningSession(
        id=SESSION, user_id=USER, language_code="en", type="practice", status="active",
        goal={"origin": "known_check", "session_policy_version": KNOWN_CHECK_POLICY_VERSION,
              "library_item_id": str(LIBRARY_ITEM), "video_id": str(VIDEO), "concept_id": str(TWO)},
    )


def test_known_check_starts_with_a_typed_cloze_on_the_owned_occurrence():
    service, sessions, planner = make_video_service()
    target = service.learning_objects.list_for_video.return_value[1]
    sessions.start_or_resume_known_check_session.return_value = (known_session(), True)

    started = service.start_known_check(user(), LIBRARY_ITEM, target.id)

    kwargs = sessions.start_or_resume_known_check_session.call_args.kwargs
    assert kwargs["user_id"] == USER and kwargs["learning_object_id"] == target.id
    assert kwargs["concept_id"] == TWO and kwargs["policy_version"] == KNOWN_CHECK_POLICY_VERSION
    assert kwargs["activity_types"][0] == "cloze"
    assert set(kwargs["activity_types"]) <= {"cloze", "dictation"}
    assert started.session_id == SESSION
    planner.order_candidates_for_learning_objects.assert_not_called()


def test_known_check_rejects_another_learners_video_and_unprepared_occurrences():
    service, sessions, _ = make_video_service()
    objects = service.learning_objects.list_for_video.return_value

    with pytest.raises(VideoLearningSessionError) as wrong_owner:
        service.start_known_check(user(OTHER), LIBRARY_ITEM, objects[1].id)
    assert wrong_owner.value.status_code == 404

    with pytest.raises(VideoLearningSessionError) as unprepared:
        service.start_known_check(user(), LIBRARY_ITEM, objects[2].id)
    assert unprepared.value.code == "known_check_unavailable"

    with pytest.raises(VideoLearningSessionError):
        service.start_known_check(user(), LIBRARY_ITEM, uuid4())
    sessions.start_or_resume_known_check_session.assert_not_called()


def finished(service, sessions, session):
    sessions.get_for_user.return_value = session
    service.activities.list_for_session.return_value = [SessionActivity(
        id=uuid4(), session_id=SESSION, concept_id=TWO, learning_object_id=uuid4(),
        activity_type=ActivityType.CLOZE, position=1,
    )]
    service.attempts.list_for_activity_user.return_value = [SimpleNamespace(id=uuid4())]
    service.assessments.get_first_for_attempt.return_value = SimpleNamespace(id=uuid4())
    service.assessment_applications.get_for_assessment.return_value = SimpleNamespace(id=uuid4())


def test_a_finished_known_check_asks_the_database_to_decide():
    service, sessions, _ = make_video_service()
    finished(service, sessions, known_session())
    sessions.mark_concept_known.return_value = True

    result = service.next_activity(user(), SESSION)

    assert result.status == "completed" and result.known is True
    sessions.mark_concept_known.assert_called_once_with(user_id=USER, session_id=SESSION)
    sessions.update_status_for_user.assert_not_called()


def test_finished_video_practice_never_marks_words_known():
    service, sessions, _ = make_video_service()
    finished(service, sessions, sessions.get_for_user.return_value)

    result = service.next_activity(user(), SESSION)

    assert result.status == "completed" and result.known is None
    sessions.mark_concept_known.assert_not_called()


def test_a_known_check_with_a_foreign_policy_version_is_not_found():
    service, sessions, _ = make_video_service()
    session = known_session()
    session.goal["session_policy_version"] = "made-up"
    sessions.get_for_user.return_value = session

    with pytest.raises(VideoLearningSessionError) as error:
        service.next_activity(user(), SESSION)
    assert error.value.status_code == 404

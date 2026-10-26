"""M1 S5 policy quick_review_v1: graded MCQ that changes only ReviewState, once per review opportunity."""
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.kernel.activity_types import ActivityType
from app.modules.assessment.application.evidence_application import MasteryPersistenceError
from app.modules.assessment.application.ports import AssessmentApplicationConflict
from app.modules.assessment.domain.application_commit import AssessmentApplicationCommit
from app.modules.assessment.domain.quick_review import (
    QUICK_REVIEW_POLICY_VERSION,
    is_quick_review,
    review_opportunity_open,
)
from app.modules.assessment.infrastructure.assessment_applications import AssessmentApplicationRepository
from app.modules.learning.domain.quick_review import QUICK_REVIEW_POLICY_VERSION as LEARNING_POLICY_VERSION
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.review.domain.models import ReviewGrade, ReviewMode
from tests.assessment.test_application_transaction import (
    REVIEW_STATE_ID,
    create_attempt,
    make_hardened_service,
)
from tests.assessment.test_evidence_application import ACTIVITY_ID, CONCEPT_ID, SESSION_A, USER_A, current_user

EXAMPLE_ID = UUID("abababab-abab-abab-abab-abababababab")
GOAL = {"origin": "quick_review", "session_policy_version": QUICK_REVIEW_POLICY_VERSION}


def quick_activity(*, due: bool, version: int = 0) -> SessionActivity:
    review = dict(review_origin=True, review_mode=ReviewMode.CONCEPT_TO_MEANING.value, review_state_id=REVIEW_STATE_ID,
                  source_review_state_version=version, review_provenance_version="quick-review-provenance-v1") if due \
        else dict(review_origin=False)
    return SessionActivity(
        id=ACTIVITY_ID, session_id=SESSION_A, concept_id=CONCEPT_ID, learning_object_id=None,
        example_sentence_id=EXAMPLE_ID, activity_type=ActivityType.MCQ, position=1,
        prompt_payload={"activity_kind": "mcq", "question": "In this sentence, what does “put off” mean?",
                        "options": ["delay", "cancel", "wear", "Không nhớ"]},
        expected_response_payload={"correct_option": 0}, status="active", **review,
    )


def quick_service(*, due: bool = True, version: int = 0):
    service, parts = make_hardened_service(activity=quick_activity(due=due, version=version))
    original = service.sessions.get_for_user

    def quick_session(*, session_id, user_id):
        session = original(session_id=session_id, user_id=user_id)
        return session.model_copy(update={"goal": dict(GOAL)}) if session else None

    service.sessions.get_for_user = quick_session
    return service, parts


def assess(service, *, answer=0, attempt_number=1):
    attempt = create_attempt(service, attempt_number=attempt_number, response={"selected_option": answer})
    return service.assess_attempt(current_user(USER_A), attempt.id)


def test_a_due_card_answered_at_its_version_moves_the_schedule_and_never_mastery():
    service, parts = quick_service()
    result = assess(service)
    assert result.status == "created" and parts["review_states"].state.version == 1
    assert len(parts["review_events"].events) == 1
    assert parts["mastery"].rows == {} and parts["skill_states"].upserts == 0
    assert result.mastery is None and result.skill_states == []


def test_a_resent_attempt_does_not_move_the_schedule_twice():
    service, parts = quick_service()
    attempt = create_attempt(service, response={"selected_option": 0})
    first = service.assess_attempt(current_user(USER_A), attempt.id)
    again = service.assess_attempt(current_user(USER_A), attempt.id)
    assert (first.status, again.status) == ("created", "reused")
    assert len(parts["review_events"].events) == 1 and parts["review_states"].state.version == 1


def test_a_second_answer_on_the_same_opportunity_is_only_practice():
    # Two tabs, or an old question reopened: the state already moved past the issued version.
    service, parts = quick_service()
    assess(service)
    second = assess(service, attempt_number=2)
    assert second.status == "created" and second.review_schedule is None
    assert parts["review_states"].state.version == 1 and len(parts["review_events"].events) == 1
    assert parts["mastery"].rows == {}


def test_an_old_question_after_the_card_changed_and_came_due_again_is_only_practice():
    service, parts = quick_service(version=5)
    parts["review_states"].state = parts["review_states"].state.model_copy(update={"version": 6})
    result = assess(service)
    assert result.review_schedule is None and parts["review_states"].state.version == 6
    assert parts["review_events"].events == []


def test_a_new_question_issued_at_the_relearning_version_applies():
    service, parts = quick_service()
    assess(service, answer=3)  # option 3 is "Không nhớ" (I don't remember): a wrong answer
    assert parts["review_events"].events[0].rating == ReviewGrade.AGAIN
    relearning_version = parts["review_states"].state.version
    retry_service, retry_parts = quick_service(version=relearning_version)
    retry_parts["review_states"].state = parts["review_states"].state
    assess(retry_service)
    assert retry_parts["review_states"].state.version == relearning_version + 1


def test_a_new_card_creates_its_first_state_once_and_otherwise_is_practice():
    service, parts = quick_service(due=False)
    parts["review_states"].state = None
    assess(service)
    state = parts["review_states"].state
    assert state.review_mode == ReviewMode.CONCEPT_TO_MEANING and state.version == 1
    second = assess(service, attempt_number=2)  # the card now exists: not a new-card opportunity
    assert second.review_schedule is None and parts["review_states"].state.version == 1
    assert parts["mastery"].rows == {}


def test_a_cas_conflict_reloads_and_closes_the_opportunity():
    service, parts = quick_service()
    applications, states = parts["applications"], parts["review_states"]
    original = applications.apply
    calls = []

    def concurrent_winner(commit):
        if not calls:
            calls.append(commit)
            states.state = states.state.model_copy(update={"version": states.state.version + 1})
            raise AssessmentApplicationConflict("assessment_application_conflict: review_state")
        calls.append(commit)
        return original(commit)

    applications.apply = concurrent_winner
    result = assess(service)
    assert len(calls) == 2 and calls[0].review_transition is not None and calls[1].review_transition is None
    assert result.review_schedule is None and states.state.version == 1 and parts["review_events"].events == []


def test_quick_review_never_takes_the_non_atomic_branch():
    service, _ = quick_service()
    service.assessment_applications = None
    with pytest.raises(MasteryPersistenceError):
        assess(service)


def test_other_practice_sessions_keep_their_policy():
    service, parts = make_hardened_service()
    create = create_attempt(service, response={"selected_option": "delay"})
    service.assess_attempt(current_user(USER_A), create.id)
    assert parts["mastery"].rows[(USER_A, CONCEPT_ID)].sample_count == 1


def test_policy_helpers():
    assert LEARNING_POLICY_VERSION == QUICK_REVIEW_POLICY_VERSION == "quick_review_v1"
    session = LearningSession(id=uuid4(), user_id=USER_A, language_code="en", type="practice", goal=dict(GOAL))
    assert is_quick_review(session)
    assert not is_quick_review(session.model_copy(update={"goal": {"origin": "quick_review"}}))
    assert not is_quick_review(session.model_copy(update={"type": "review"}))
    due = quick_activity(due=True, version=3)
    state = SimpleNamespace(id=REVIEW_STATE_ID, version=3)
    assert review_opportunity_open(due, state)
    assert not review_opportunity_open(due, SimpleNamespace(id=REVIEW_STATE_ID, version=4))
    assert not review_opportunity_open(due, SimpleNamespace(id=uuid4(), version=3))
    assert not review_opportunity_open(due, None)
    new = quick_activity(due=False)
    assert review_opportunity_open(new, None) and not review_opportunity_open(new, state)


def test_the_rpc_payload_leaves_out_effects_the_commit_does_not_carry():
    sent = {}

    class Client:
        def rpc(self, name, params):
            sent.update(name=name, payload=params["p_payload"])
            return SimpleNamespace(execute=lambda: SimpleNamespace(data={"status": "applied",
                                                                         "assessment_id": str(uuid4())}))

    AssessmentApplicationRepository(Client()).apply(AssessmentApplicationCommit(
        user_id=USER_A, assessment_id=uuid4(), attempt_id=uuid4(), metadata={"policy": "quick_review_v1"}))
    assert sent["name"] == "apply_assessment_application"
    assert "mastery" not in sent["payload"] and "review_transition" not in sent["payload"]
    assert sent["payload"]["skill_states"] == []


# --- L1a: a graded Quick review answer is one `recognition` event on the learner's target ------------

class RecordingRecognition:
    def __init__(self, *, fail=False):
        self.calls = []
        self.fail = fail

    def record_recognition(self, user_id, concept_id, *, correct, attempt_id):
        if self.fail:
            raise RuntimeError("target store unavailable")
        self.calls.append((user_id, concept_id, correct, attempt_id))


def test_a_graded_answer_records_one_recognition_event_and_dont_know_counts_as_incorrect():
    service, _ = quick_service()
    service.recognition = RecordingRecognition()
    right = assess(service)  # option 0 is the correct meaning
    assert service.recognition.calls == [(USER_A, CONCEPT_ID, True, right.attempt.id)]
    other, _ = quick_service()
    other.recognition = RecordingRecognition()
    wrong = assess(other, answer=3)  # "Không nhớ"
    assert other.recognition.calls == [(USER_A, CONCEPT_ID, False, wrong.attempt.id)]


def test_a_resent_attempt_records_the_event_only_once():
    service, _ = quick_service()
    service.recognition = RecordingRecognition()
    attempt = create_attempt(service, response={"selected_option": 0})
    service.assess_attempt(current_user(USER_A), attempt.id)
    service.assess_attempt(current_user(USER_A), attempt.id)  # reused
    assert len(service.recognition.calls) == 1


def test_a_failing_recorder_never_breaks_the_answer():
    service, parts = quick_service()
    service.recognition = RecordingRecognition(fail=True)
    result = assess(service)
    assert result.status == "created" and parts["review_states"].state.version == 1


def test_other_practice_sessions_record_no_recognition_event():
    service, _ = make_hardened_service()
    service.recognition = RecordingRecognition()
    attempt = create_attempt(service, response={"selected_option": "delay"})
    service.assess_attempt(current_user(USER_A), attempt.id)
    assert service.recognition.calls == []

"""The one-step graded answer: grading from the stored key, one atomic commit, replay and closure rules."""
from uuid import UUID, uuid4

import pytest

from app.kernel.activity_types import ActivityType
from app.modules.assessment.application.answers import AnswerError
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.assessment.domain.models import Attempt
from app.modules.assessment.domain.quick_review import QUICK_REVIEW_POLICY_VERSION
from app.modules.learning.domain.session import SessionActivity
from app.modules.review.domain.models import ReviewGrade, ReviewMode
from tests.assessment.answer_fakes import (
    ACTIVITY_ID,
    CONCEPT_ID,
    REVIEW_STATE_ID,
    SESSION_A,
    USER_A,
    USER_B,
    FakeActivities,
    current_user,
    make_answer_service,
    mcq_activity,
)

QUICK_GOAL = {"origin": "quick_review", "session_policy_version": QUICK_REVIEW_POLICY_VERSION}
EXAMPLE_ID = UUID("abababab-abab-abab-abab-abababababab")
SECOND_ACTIVITY_ID = UUID("56565656-5656-5656-5656-565656565656")


def submit(service, response=None, *, user=USER_A, submission_id=None, activity_id=ACTIVITY_ID, **extra):
    return service.answer(
        current_user(user), activity_id,
        AttemptSubmission(submission_id=submission_id or uuid4(),
                          raw_response={"selected_option": 0} if response is None else response, **extra))


def refused(service, response=None, **kwargs) -> str:
    with pytest.raises(AnswerError) as error:
        submit(service, response, **kwargs)
    return str(error.value)


def quick_activity(*, due: bool = True, version: int = 0, activity_id=ACTIVITY_ID) -> SessionActivity:
    review = (dict(review_origin=True, review_mode=ReviewMode.CONCEPT_TO_MEANING.value, review_state_id=REVIEW_STATE_ID,
                   source_review_state_version=version, review_provenance_version="quick-review-provenance-v1")
              if due else dict(review_origin=False))
    return mcq_activity(id=activity_id, learning_object_id=None, example_sentence_id=EXAMPLE_ID,
                        prompt_payload={"activity_kind": "mcq", "options": ["delay", "cancel", "wear", "Không nhớ"]},
                        **review)


# --- grading comes from the stored key ------------------------------------------------------------------------

def test_a_correct_mcq_answer_is_graded_and_moves_the_schedule_once():
    service, h = make_answer_service()

    answer = submit(service)

    assert (answer.status, answer.outcome, answer.score, answer.effects) == ("created", "correct", 1, "review_state")
    assert h.review_states.state.version == 1
    assert [event.rating for event in h.review_events.events] == [ReviewGrade.GOOD]
    stored = h.attempts.attempts[answer.attempt_id]
    assert stored.outcome == "correct" and stored.graded_at is not None and stored.grader == "deterministic_mcq"


def test_a_wrong_mcq_answer_scores_zero_and_rates_again():
    service, h = make_answer_service()

    answer = submit(service, {"selected_option": 2})

    assert (answer.outcome, answer.score) == ("incorrect", 0)
    assert [event.rating for event in h.review_events.events] == [ReviewGrade.AGAIN]


def test_cloze_matches_after_normalization_and_uses_its_review_mode():
    cloze = mcq_activity(activity_type=ActivityType.CLOZE, expected_response_payload={"answer": "Put it off"})
    service, h = make_answer_service(activity=cloze, review_mode=ReviewMode.MEANING_TO_CONCEPT)

    answer = submit(service, {"text": " put  IT off "})

    assert answer.outcome == "correct"
    assert h.review_events.events[0].review_mode == ReviewMode.MEANING_TO_CONCEPT


def test_dictation_is_graded_against_the_transcript_text():
    dictation = mcq_activity(activity_type=ActivityType.DICTATION, expected_response_payload={"text": "hello there"})
    service, h = make_answer_service(activity=dictation, review_mode=ReviewMode.AUDIO_TO_TEXT)

    assert submit(service, {"text": "goodbye"}).outcome == "incorrect"
    assert h.review_events.events[0].review_mode == ReviewMode.AUDIO_TO_TEXT


def test_an_activity_without_a_trusted_key_cannot_be_graded_and_stores_nothing():
    service, h = make_answer_service(activity=mcq_activity(expected_response_payload={}))

    assert refused(service) == "activity_not_gradable"
    assert h.attempts.payloads == []


@pytest.mark.parametrize("activity_type", [ActivityType.WATCH, ActivityType.NOTICE])
def test_watch_and_notice_take_no_graded_answer(activity_type):
    service, h = make_answer_service(activity=mcq_activity(activity_type=activity_type))

    assert refused(service, {}) == "unsupported_activity_type"
    assert h.attempts.payloads == []


def test_an_unmaterialized_activity_is_refused():
    service, h = make_answer_service(activity=mcq_activity(prompt_payload={}))

    assert "not materialized" in refused(service)
    assert h.attempts.payloads == []


# --- the request never carries authority ---------------------------------------------------------------------

@pytest.mark.parametrize("response", [
    {"selected_option": 99}, {"selected_option": True}, {"selected_option": -1}, {}, {"selected_option": 0, "score": 1},
    {"selected_option": 0, "correct_option": 0}, {"selected_option": 0, "expected_answer": "x"},
])
def test_malformed_or_authoritative_mcq_responses_are_refused_before_any_write(response):
    service, h = make_answer_service()

    assert refused(service, response) == "malformed_raw_response"
    assert h.attempts.payloads == []


def test_a_cloze_needs_text_and_client_metadata_cannot_carry_authority():
    cloze = mcq_activity(activity_type=ActivityType.CLOZE, expected_response_payload={"answer": "x"})
    service, h = make_answer_service(activity=cloze, review_mode=ReviewMode.MEANING_TO_CONCEPT)

    assert refused(service, {"text": "  "}) == "malformed_raw_response"
    assert refused(service, {"text": "x"}, client_metadata={"correct": True}) == "malformed_raw_response"
    assert h.attempts.payloads == []


def test_the_submission_model_rejects_identity_fields():
    with pytest.raises(ValueError):
        AttemptSubmission(submission_id=uuid4(), raw_response={}, user_id=str(USER_B))


def test_another_learner_cannot_answer_and_learns_nothing():
    service, h = make_answer_service()

    assert refused(service, user=USER_B) == "activity_not_found"
    assert h.attempts.payloads == []


# --- replay and closure ---------------------------------------------------------------------------------------

def test_the_same_submission_replays_the_stored_result_without_a_second_effect():
    service, h = make_answer_service()
    key = uuid4()

    first = submit(service, submission_id=key)
    second = submit(service, submission_id=key)

    assert (second.status, second.attempt_id, second.outcome) == ("reused", first.attempt_id, first.outcome)
    assert len(h.attempts.attempts) == 1 and len(h.review_events.events) == 1 and h.review_states.state.version == 1


def test_the_same_key_with_another_answer_is_a_conflict_and_never_overwrites():
    service, h = make_answer_service()
    key = uuid4()
    submit(service, submission_id=key)

    assert refused(service, {"selected_option": 1}, submission_id=key) == "submission_conflict"
    assert next(iter(h.attempts.attempts.values())).response_payload == {"selected_option": 0}


def test_the_first_graded_answer_closes_the_activity():
    service, h = make_answer_service()
    submit(service)

    assert refused(service, {"selected_option": 1}) == "activity_answered"
    assert len(h.attempts.attempts) == 1 and len(h.review_events.events) == 1


def test_a_closed_question_takes_no_new_answer_and_nothing_is_written():
    service, h = make_answer_service()
    h.activities.set_status(ACTIVITY_ID, "skipped")

    assert refused(service) == "activity_closed"
    assert h.attempts.payloads == []


def test_a_stored_answer_is_still_its_receipt_after_the_question_closed():
    service, h = make_answer_service()
    key = uuid4()
    first = submit(service, submission_id=key)
    h.activities.set_status(ACTIVITY_ID, "completed")

    again = submit(service, submission_id=key)

    assert (again.status, again.attempt_id, again.outcome) == ("reused", first.attempt_id, "correct")
    assert refused(service, {"selected_option": 1}, submission_id=key) == "submission_conflict"
    assert len(h.attempts.payloads) == 1


def test_an_ungraded_legacy_attempt_is_never_a_receipt():
    service, h = make_answer_service()
    key = uuid4()
    h.attempts.attempts[uuid4()] = Attempt(
        id=uuid4(), activity_id=ACTIVITY_ID, user_id=USER_A, submission_id=key, response_payload={"selected_option": 0})
    h.activities.set_status(ACTIVITY_ID, "skipped")

    assert refused(service, submission_id=key) == "activity_closed"


# --- one atomic commit, bounded retries -----------------------------------------------------------------------

def test_a_failure_before_the_commit_leaves_no_partial_state_and_is_retryable():
    service, h = make_answer_service(fail_before_commit=True)

    assert refused(service) == "attempt_persistence_unavailable"
    assert h.attempts.attempts == {} and h.review_events.events == [] and h.review_states.state.version == 0


def test_a_lost_review_race_recomputes_the_transition_and_retries():
    service, h = make_answer_service()
    h.attempts.conflicts_to_raise = 1

    answer = submit(service)

    assert answer.status == "created" and len(h.attempts.payloads) == 2
    assert len(h.review_events.events) == 1 and h.review_states.state.version == 1


def test_a_review_race_lost_every_time_is_reported_not_swallowed():
    service, h = make_answer_service()
    h.attempts.conflicts_to_raise = 99

    assert refused(service) == "attempt_persistence_unavailable"
    assert len(h.attempts.payloads) == 3 and h.attempts.attempts == {}


def test_without_review_scheduling_the_answer_is_still_graded_and_stored():
    service, h = make_answer_service(with_review=False)

    answer = submit(service)

    assert (answer.outcome, answer.effects) == ("correct", "none")
    assert "review_transition" not in h.attempts.payloads[0]


def test_the_first_review_state_is_created_only_by_the_practice_origins_that_may():
    service, h = make_answer_service(state="none", goal={"origin": "known_check"})
    assert submit(service).effects == "review_state" and h.review_states.state.version == 1
    assert "initial_review_state" in h.attempts.payloads[0]["review_transition"]

    service, h = make_answer_service(state="none", goal={})
    assert refused(service) == "attempt_persistence_unavailable"
    assert h.attempts.attempts == {}


# --- Quick review: one review opportunity, one ladder event --------------------------------------------------

def test_a_quick_review_answer_records_one_recognition_event_and_refreshes_the_rung():
    service, h = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL)

    answer = submit(service)

    event = h.attempts.payloads[0]["target_event"]
    assert event == {"concept_id": str(CONCEPT_ID), "kind": "recognition", "outcome": "correct",
                     "event_key": f"quick_review:{answer.attempt_id}"}
    assert h.attempts.target_events == [event] and h.rung.calls == [(USER_A, CONCEPT_ID)]


def test_dont_know_counts_as_an_incorrect_recognition_event():
    service, h = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL)

    assert submit(service, {"selected_option": 3}).outcome == "incorrect"
    assert h.attempts.target_events[0]["outcome"] == "incorrect"


def test_a_resent_quick_review_answer_adds_no_second_event_and_no_second_refresh():
    service, h = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL)
    key = uuid4()

    submit(service, submission_id=key)
    submit(service, submission_id=key)

    assert len(h.attempts.target_events) == 1 and len(h.rung.calls) == 1 and len(h.review_events.events) == 1


def test_other_practice_sessions_record_no_ladder_event():
    service, h = make_answer_service()

    submit(service)

    assert "target_event" not in h.attempts.payloads[0] and h.attempts.target_events == [] and h.rung.calls == []


def test_a_second_question_on_the_same_review_opportunity_is_only_practice():
    first, second = quick_activity(), quick_activity(activity_id=SECOND_ACTIVITY_ID)
    service, h = make_answer_service(activities=FakeActivities(first, second), goal=QUICK_GOAL)

    assert submit(service).effects == "review_state"
    other = submit(service, activity_id=SECOND_ACTIVITY_ID)

    assert other.effects == "practice_only" and len(h.review_events.events) == 1
    assert h.review_states.state.version == 1 and len(h.attempts.target_events) == 2


def test_a_new_card_creates_its_first_state_once_and_later_questions_are_practice():
    first = quick_activity(due=False)
    second = quick_activity(due=False, activity_id=SECOND_ACTIVITY_ID)
    service, h = make_answer_service(activities=FakeActivities(first, second), goal=QUICK_GOAL, state="none")

    assert submit(service).effects == "review_state"
    assert submit(service, activity_id=SECOND_ACTIVITY_ID).effects == "practice_only"
    assert len(h.review_events.events) == 1 and h.review_states.state.version == 1


def test_an_old_question_after_the_card_moved_on_is_only_practice():
    service, h = make_answer_service(activity=quick_activity(version=0), goal=QUICK_GOAL)
    h.review_states.state = h.review_states.state.model_copy(update={"version": 2})

    assert submit(service).effects == "practice_only"
    assert h.review_events.events == [] and h.review_states.state.version == 2


def test_quick_review_without_review_scheduling_is_refused():
    service, h = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL, with_review=False)

    assert refused(service) == "attempt_persistence_unavailable"
    assert h.attempts.attempts == {}

"""Cloze answers create recall evidence and one scheduling transition, including on replay."""
from uuid import uuid4

import pytest

from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.assessment.domain.quick_review import QUICK_REVIEW_POLICY_VERSION
from app.modules.review.domain.models import ReviewGrade, ReviewMode
from tests.assessment.answer_fakes import (
    ACTIVITY_ID, CONCEPT_ID, REVIEW_STATE_ID, USER_A, current_user, make_answer_service, mcq_activity,
)


@pytest.mark.parametrize("expected, typed, correct", [
    ("Put it off", "  put   IT off  ", True),
    ("put it off", "cancel", False),
    ("学习", " 学 习 ", True),
    ("学习", "xuéxí", False),
    ("学习", "xuexi", False),
])
@pytest.mark.parametrize("due", [True, False])
def test_cloze_records_recall_and_schedules_once(expected, typed, correct, due):
    review = (dict(review_origin=True, review_mode=ReviewMode.MEANING_TO_CONCEPT.value,
                   review_state_id=REVIEW_STATE_ID, source_review_state_version=0,
                   review_provenance_version="quick-review-provenance-v1") if due else {})
    activity = mcq_activity(
        activity_type=ActivityType.CLOZE, expected_response_payload={"answer": expected},
        **review,
    )
    service, h = make_answer_service(
        activity=activity, review_mode=ReviewMode.MEANING_TO_CONCEPT, state="existing" if due else "none",
        goal={"origin": "quick_review", "session_policy_version": QUICK_REVIEW_POLICY_VERSION},
    )
    submission = AttemptSubmission(submission_id=uuid4(), raw_response={"text": typed})

    answer = service.answer(current_user(), ACTIVITY_ID, submission)
    replay = service.answer(current_user(), ACTIVITY_ID, submission)

    outcome = "correct" if correct else "incorrect"
    assert (answer.outcome, answer.effects, replay.status) == (outcome, "review_state", "reused")
    assert h.attempts.target_events == [{
        "concept_id": str(CONCEPT_ID), "kind": "recall", "outcome": outcome,
        "event_key": f"quick_review:{answer.attempt_id}",
    }]
    assert h.review_states.state.version == 1
    assert ("initial_review_state" in h.attempts.payloads[0]["review_transition"]) is (not due)
    assert len(h.review_events.events) == 1
    assert h.review_events.events[0].review_mode == ReviewMode.MEANING_TO_CONCEPT
    assert h.review_events.events[0].rating == (ReviewGrade.GOOD if correct else ReviewGrade.AGAIN)
    assert h.rung.calls == [(USER_A, CONCEPT_ID)]

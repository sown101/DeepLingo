"""The web Quick review MCQ is graded from the stored key, with no AI dependency."""
from uuid import uuid4

import pytest

from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from tests.assessment.answer_fakes import ACTIVITY_ID, USER_A, current_user, make_answer_service
from tests.learning.test_quick_review_end_to_end import GOAL, build_batch, executor, stored


@pytest.mark.parametrize("source", ["video", "example", "meaning"])
def test_web_quick_review_mcq_is_graded_without_any_ai_dependency(source):
    item = build_batch(source)  # actual production deterministic question builder, fake stores
    activity = stored(item)
    service, parts = make_answer_service(activity=activity, goal=GOAL, execution=executor(activity))
    assert not [name for name in vars(service) if "provider" in name or "semantic" in name]
    submission = AttemptSubmission(
        submission_id=uuid4(), raw_response={"selected_option": item["expected_response_payload"]["correct_option"]})
    result = service.answer(current_user(USER_A), ACTIVITY_ID, submission)
    assert result.status == "created" and result.outcome == "correct"
    assert len(parts.review_events.events) == 1

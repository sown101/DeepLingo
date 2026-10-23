"""The web Quick review MCQ selects deterministic assessment even with an AI provider wired."""
from unittest.mock import Mock

import pytest

from tests.assessment.test_application_transaction import create_attempt, make_hardened_service
from tests.assessment.test_evidence_application import USER_A, current_user
from tests.learning.test_quick_review_end_to_end import GOAL, build_batch, stored
from app.modules.assessment.application.deterministic import DeterministicAssessmentService


@pytest.mark.parametrize("source", ["video", "example", "meaning"])
def test_web_quick_review_mcq_never_calls_the_configured_semantic_provider(source):
    item = build_batch(source)  # actual production deterministic question builder, fake stores
    service, parts = make_hardened_service(activity=stored(item))
    provider = Mock()
    provider.generate_structured.side_effect = AssertionError("Quick review MCQ must not call AI")
    service.semantic_provider = provider
    service.transcript_segments = Mock()  # all semantic-dispatch dependencies are present
    original = service.sessions.get_for_user
    service.sessions.get_for_user = lambda *, session_id, user_id: original(
        session_id=session_id, user_id=user_id).model_copy(update={"goal": dict(GOAL)})
    attempt = create_attempt(service, response={"selected_option": item["expected_response_payload"]["correct_option"]})
    assert isinstance(service._assessment_service_for_attempt(current_user(USER_A), attempt.id),
                      DeterministicAssessmentService)
    result = service.assess_attempt(current_user(USER_A), attempt.id)
    assert result.status == "created"
    provider.generate_structured.assert_not_called()
    assert len(parts["review_events"].events) == 1 and parts["mastery"].rows == {}

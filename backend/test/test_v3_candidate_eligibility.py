from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.learner import ActivityType
from app.domain.models.planner import (
    EligibilityReasonCode,
    PlannerCandidate,
    PlannerConstraints,
    PlannerRequest,
)
from app.domain.services.activity_evidence_policy import resolve_activity_policy
from app.domain.services.candidate_eligibility import EligibilityEvaluator
from app.main import app
from test_v3_candidate_generation import (
    LO_ID,
    USER_A,
    USER_B,
    FakeEndpointService as CandidateEndpointService,
    current_user,
    make_concept,
    make_learning_object,
    make_service,
)


def make_context_and_candidate(activity_type=ActivityType.MCQ, *, language_code="en", supported_activity_types=None):
    lo = make_learning_object(supported_activity_types=supported_activity_types or [activity_type.value])
    service, _ = make_service(learning_object=lo, concept=make_concept(language_code="en"))
    context = service.generate_candidates_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en", max_activities=1)),
        LO_ID,
    )
    candidate = next(item for item in context.candidates if item.activity_type == activity_type)
    return context, candidate.model_copy(update={"language_code": language_code})


def make_manual_candidate(*, activity_type=ActivityType.MCQ, language_code="en", learning_object=None):
    lo = learning_object or make_learning_object(supported_activity_types=[activity_type.value])
    return PlannerCandidate(
        candidate_id=f"{lo.id}:{activity_type.value}:default",
        learning_object_id=lo.id,
        concept_id=lo.concept_id,
        activity_type=activity_type,
        language_code=language_code,
        learning_object=lo,
        evidence_policies=[resolve_activity_policy(activity_type)],
        candidate_reason="manual test candidate",
    )


def test_valid_candidate_is_eligible():
    context, candidate = make_context_and_candidate()

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert result.eligible is True
    assert result.reasons == []


def test_wrong_language_is_rejected_without_rewriting_candidate():
    context, candidate = make_context_and_candidate(language_code="ja")

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert result.eligible is False
    assert result.candidate.language_code == "ja"
    assert result.reasons[0].code == EligibilityReasonCode.WRONG_LANGUAGE


def test_client_cannot_override_trusted_language_context():
    context, candidate = make_context_and_candidate(language_code="en")
    request = PlannerRequest(constraints=PlannerConstraints(target_language_code="ja"))

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=request)

    assert result.eligible is True
    assert result.candidate.language_code == "en"
    assert context.target_language_code == "en"


def test_invalid_provenance_collects_multiple_reasons():
    context, candidate = make_context_and_candidate()
    broken = candidate.model_copy(
        update={
            "learning_object_id": UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
            "concept_id": UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
            "learning_object": candidate.learning_object.model_copy(update={"evidence_text": ""}),
        }
    )

    result = EligibilityEvaluator().evaluate(candidate=broken, context=context, request=PlannerRequest())

    codes = {reason.code for reason in result.reasons}
    assert EligibilityReasonCode.INVALID_LEARNING_OBJECT in codes
    assert EligibilityReasonCode.MISSING_CONCEPT in codes


def test_missing_policy_rejects_candidate():
    context, candidate = make_context_and_candidate()

    result = EligibilityEvaluator().evaluate(
        candidate=candidate.model_copy(update={"evidence_policies": []}),
        context=context,
        request=PlannerRequest(),
    )

    assert result.eligible is False
    assert result.reasons[0].code == EligibilityReasonCode.MISSING_REQUIRED_CONTEXT


def test_unsupported_structural_activity_is_rejected():
    context, _ = make_context_and_candidate()
    candidate = make_manual_candidate(activity_type=ActivityType.SPEAKING)

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert result.eligible is False
    assert result.reasons[0].code == EligibilityReasonCode.UNSUPPORTED_ACTIVITY


def test_no_evidence_policy_does_not_make_watch_ineligible():
    context, candidate = make_context_and_candidate(ActivityType.WATCH, supported_activity_types=["watch"])

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert candidate.evidence_policies[0].produces_evidence is False
    assert result.eligible is True


def test_invalid_constraints_are_rejected_by_contract():
    with pytest.raises(ValidationError):
        PlannerConstraints(max_activities=0)
    with pytest.raises(ValidationError):
        PlannerConstraints(time_budget_seconds=0)


def test_max_activities_does_not_truncate_eligible_candidates():
    lo = make_learning_object(supported_activity_types=["watch", "notice", "mcq", "cloze", "dictation"])
    service, _ = make_service(learning_object=lo, concept=make_concept())
    context = service.generate_candidates_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en", max_activities=1)),
        LO_ID,
    )

    evaluation = EligibilityEvaluator().filter(candidates=context.candidates, context=context, request=PlannerRequest())

    assert len(evaluation.eligible_candidates) == 5
    assert evaluation.metadata["constraint_selection"] == "not_applied"


def test_mastery_skill_and_relevance_are_not_thresholded_or_mutated():
    context, candidate = make_context_and_candidate()
    context = context.model_copy(update={"learner_relevance": [], "concept_mastery": [], "learner_skill_states": []})

    result = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert result.eligible is True
    assert "relevance" not in " ".join(reason.message for reason in result.reasons).casefold()


def test_same_inputs_are_deterministic():
    context, candidate = make_context_and_candidate()

    first = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())
    second = EligibilityEvaluator().evaluate(candidate=candidate, context=context, request=PlannerRequest())

    assert first == second


def test_candidates_are_evaluated_independently():
    context, candidate = make_context_and_candidate(ActivityType.MCQ, supported_activity_types=["mcq"])
    bad = candidate.model_copy(update={"language_code": "ja", "candidate_id": f"{candidate.candidate_id}:bad"})

    evaluation = EligibilityEvaluator().filter(candidates=[candidate, bad], context=context, request=PlannerRequest())

    assert [item.candidate_id for item in evaluation.eligible_candidates] == [candidate.candidate_id]
    assert [item.candidate_id for item in evaluation.rejected_candidates] == [bad.candidate_id]


def test_planner_service_evaluates_eligibility_from_trusted_generation():
    service, _ = make_service()

    evaluation = service.evaluate_eligibility_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en")),
        LO_ID,
    )

    assert evaluation.user_id == USER_A
    assert evaluation.metadata["eligibility"] == "evaluated"
    assert len(evaluation.eligible_candidates) == 3


def test_no_legacy_public_schema_access_in_eligibility_source():
    from pathlib import Path

    source = Path("app/domain/services/candidate_eligibility.py").read_text()

    assert "public." not in source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()


def test_write_path_audit_for_eligibility_source():
    from pathlib import Path

    source = Path("app/domain/services/candidate_eligibility.py").read_text()

    assert ".upsert" not in source
    assert ".update(" not in source
    assert ".insert(" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointService(CandidateEndpointService):
    def evaluate_eligibility_for_learning_object(self, current_user_arg, request, learning_object_id):
        self.last_user = current_user_arg
        return self.service.evaluate_eligibility_for_learning_object(current_user_arg, request, learning_object_id)


def test_eligibility_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/planner/eligibility/{LO_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_eligibility_endpoint_uses_current_user_not_query_user_id():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/eligibility/{LO_ID}?user_id={USER_B}&relevance_score=0&priority=1&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["user_id"] == str(USER_A)
    assert body["metadata"]["scoring"] == "not_implemented"
    app.dependency_overrides.clear()


def test_eligibility_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/eligibility/{LO_ID}",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()

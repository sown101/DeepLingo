from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.auth import CurrentUser
from app.domain.models.learner import ActivityType
from app.domain.models.planner import (
    CandidateScore,
    CandidateScoringEvaluation,
    EligibilityEvaluation,
    PlannerConstraints,
    PlannerRequest,
    PlanningGoal,
)
from app.domain.services.candidate_eligibility import EligibilityEvaluator
from app.domain.services.candidate_scoring import CandidateScorer, CandidateScoringError, SCORING_VERSION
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
from test_v3_learner_relevance import make_mastery, make_skill, score_direct


def context_and_evaluation(*, goal=PlanningGoal.VOCABULARY, supported_activity_types=None, with_relevance=True):
    lo = make_learning_object(
        supported_activity_types=supported_activity_types or ["dictation", "mcq", "cloze"],
    ).model_copy(update={"learning_value_score": 0.8, "difficulty_score": 0.45})
    service, _ = make_service(learning_object=lo, concept=make_concept())
    request = PlannerRequest(goal=goal, constraints=PlannerConstraints(target_language_code="en", max_activities=1))
    context = service.generate_candidates_for_learning_object(current_user(USER_A), request, LO_ID)
    if with_relevance:
        relevance = score_direct(lo=lo, concept=make_concept(), mastery=make_mastery(), skill_states=[make_skill(score=0.35)])
        context = context.model_copy(
            update={
                "learner_relevance": [relevance],
                "concept_mastery": [make_mastery()],
                "learner_skill_states": [make_skill(score=0.35)],
                "candidates": [candidate.model_copy(update={"relevance": relevance}) for candidate in context.candidates],
            }
        )
    evaluation = EligibilityEvaluator().filter(candidates=context.candidates, context=context, request=request)
    return context, evaluation, request


def test_basic_scoring_is_bounded_and_versioned():
    context, evaluation, request = context_and_evaluation()

    scored = CandidateScorer().score(evaluation=evaluation, context=context, request=request)

    assert scored.scored_candidates
    assert scored.scored_candidates[0].score.scoring_version == SCORING_VERSION
    assert 0 <= scored.scored_candidates[0].score.total_score <= 1
    assert scored.metadata["ordering"] == "input_order_preserved"
    assert scored.metadata["selection"] == "not_applied"


def test_scoring_is_deterministic_for_same_inputs():
    context, evaluation, request = context_and_evaluation()

    first = CandidateScorer().score(evaluation=evaluation, context=context, request=request)
    second = CandidateScorer().score(evaluation=evaluation, context=context, request=request)

    assert first == second


def test_factor_breakdown_reproduces_total_score():
    context, evaluation, request = context_and_evaluation(goal=PlanningGoal.LISTENING)

    result = CandidateScorer().score(evaluation=evaluation, context=context, request=request)
    score = result.scored_candidates[0].score

    assert set(score.factors) == {"learner_relevance", "goal_activity_fit"}
    assert score.factors["learner_relevance"].source == "LearnerRelevanceResult.priority_score"
    assert score.total_score == round(sum(factor.weighted_score for factor in score.factors.values()), 3)


def test_relevance_is_consumed_without_double_counting_4d4_components():
    context, evaluation, request = context_and_evaluation()

    score = CandidateScorer().score(evaluation=evaluation, context=context, request=request).scored_candidates[0].score

    assert score.factors["learner_relevance"].overlaps_with_learner_relevance is True
    assert score.factors["learner_relevance"].value == context.learner_relevance[0].priority_score
    assert "mastery_gap" not in score.factors
    assert "skill_gap" not in score.factors
    assert "learning_value" not in score.factors
    assert "difficulty_fit" not in score.factors


def test_missing_relevance_is_unavailable_and_renormalizes_goal_factor():
    context, evaluation, request = context_and_evaluation(goal=PlanningGoal.LISTENING, with_relevance=False)

    score = CandidateScorer().score(evaluation=evaluation, context=context, request=request).scored_candidates[0].score

    assert score.factors["learner_relevance"].status == "unavailable"
    assert score.factors["learner_relevance"].value is None
    assert score.factors["goal_activity_fit"].effective_weight == 1
    assert score.total_score == score.factors["goal_activity_fit"].value


def test_unknown_mastery_is_not_treated_as_zero_by_5d():
    context, evaluation, request = context_and_evaluation()
    score = CandidateScorer().score(evaluation=evaluation, context=context, request=request).scored_candidates[0].score

    assert "mastery_gap" not in score.factors
    assert "LearnerRelevanceResult" in score.factors["learner_relevance"].source


def test_skill_state_is_not_copied_from_concept_mastery():
    context, evaluation, request = context_and_evaluation()
    score = CandidateScorer().score(evaluation=evaluation, context=context, request=request).scored_candidates[0].score

    assert "skill_gap" not in score.factors
    assert context.concept_mastery[0].overall != context.learner_skill_states[0].score


def test_learning_value_and_difficulty_remain_inside_4d4_relevance():
    context, evaluation, request = context_and_evaluation()
    relevance_factors = context.learner_relevance[0].factors

    score = CandidateScorer().score(evaluation=evaluation, context=context, request=request).scored_candidates[0].score

    assert "learning_value" in relevance_factors
    assert "difficulty_fit" in relevance_factors
    assert "learning_value" not in score.factors
    assert "difficulty_fit" not in score.factors


def test_goal_changes_score_only_for_explicit_policy():
    context, evaluation, _ = context_and_evaluation(supported_activity_types=["dictation"])
    listening = PlannerRequest(goal=PlanningGoal.LISTENING)
    vocabulary = PlannerRequest(goal=PlanningGoal.VOCABULARY)
    balanced = PlannerRequest(goal=PlanningGoal.BALANCED)

    listening_score = CandidateScorer().score(evaluation=evaluation, context=context, request=listening).scored_candidates[0].score
    vocabulary_score = CandidateScorer().score(evaluation=evaluation, context=context, request=vocabulary).scored_candidates[0].score
    balanced_score = CandidateScorer().score(evaluation=evaluation, context=context, request=balanced).scored_candidates[0].score

    assert listening_score.total_score != vocabulary_score.total_score
    assert balanced_score.factors["goal_activity_fit"].status == "unavailable"


def test_scoring_preserves_input_order_and_does_not_apply_top_n():
    context, evaluation, request = context_and_evaluation(supported_activity_types=["dictation", "mcq", "cloze"])
    scrambled = [evaluation.eligible_candidates[1], evaluation.eligible_candidates[0], evaluation.eligible_candidates[2]]
    evaluation = evaluation.model_copy(update={"eligible_candidates": scrambled})

    scored = CandidateScorer().score(evaluation=evaluation, context=context, request=request)

    assert [item.candidate.candidate_id for item in scored.scored_candidates] == [item.candidate_id for item in scrambled]
    assert len(scored.scored_candidates) == 3


def test_scoring_rejects_mismatched_trusted_context():
    context, evaluation, request = context_and_evaluation()
    bad = evaluation.model_copy(update={"user_id": UUID("99999999-9999-9999-9999-999999999999")})

    with pytest.raises(CandidateScoringError):
        CandidateScorer().score(evaluation=bad, context=context, request=request)


def test_score_model_rejects_out_of_bounds_total():
    with pytest.raises(ValidationError):
        CandidateScore(total_score=1.2, scoring_version=SCORING_VERSION)


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return CurrentUser(id=self.user_id, role="authenticated", claims={"app_metadata": {}})


class FakeEndpointService(CandidateEndpointService):
    def score_candidates_for_learning_object(self, current_user_arg, request, learning_object_id):
        self.last_user = current_user_arg
        return self.service.score_candidates_for_learning_object(current_user_arg, request, learning_object_id)


def test_scoring_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/planner/scoring/{LO_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_scoring_endpoint_uses_current_user_and_rejects_client_score_injection():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/scoring/{LO_ID}?user_id={USER_B}&score=1&factor=1&mastery=0&skill=1&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["user_id"] == str(USER_A)
    assert "ranking" not in body["metadata"]
    assert all("position" not in item for item in body["scored_candidates"])
    app.dependency_overrides.clear()


def test_scoring_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/scoring/{LO_ID}",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_planner_service_scores_from_trusted_generation_and_4d4_relevance():
    lo = make_learning_object(supported_activity_types=["mcq"]).model_copy(
        update={"learning_value_score": 0.8, "difficulty_score": 0.45}
    )

    class FakeMastery:
        def __init__(self):
            self.upserts = 0

        def get_for_user(self, *, user_id, concept_id):
            return make_mastery()

        def upsert_for_user(self, data):
            self.upserts += 1
            raise AssertionError("Candidate scoring must not mutate ConceptMastery")

    class FakeSkills:
        def __init__(self):
            self.upserts = 0

        def list_for_user(self, user_id, language_code=None):
            return [make_skill()]

        def upsert_state(self, data):
            self.upserts += 1
            raise AssertionError("Candidate scoring must not mutate LearnerSkillState")

    service, parts = make_service(learning_object=lo, concept=make_concept())
    mastery = FakeMastery()
    service.concept_mastery = mastery
    service.learner_skill_states = FakeSkills()

    result = service.score_candidates_for_learning_object(current_user(USER_A), PlannerRequest(), LO_ID)

    assert result.user_id == USER_A
    assert result.scored_candidates[0].candidate.relevance is not None
    assert result.scored_candidates[0].score.factors["learner_relevance"].status == "available"
    assert mastery.upserts == 0
    assert parts["learning_objects"].upserts == 0


def test_no_legacy_public_schema_access_in_candidate_scoring_source():
    source = Path("app/domain/services/candidate_scoring.py").read_text()
    planner_source = Path("app/domain/services/planner.py").read_text()

    assert "public." not in source
    assert "public." not in planner_source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()


def test_write_path_audit_for_candidate_scoring_source():
    source = Path("app/domain/services/candidate_scoring.py").read_text()

    assert ".upsert" not in source
    assert ".insert(" not in source
    assert ".delete(" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source
    assert "LearningSession" not in source
    assert "SessionActivity" not in source

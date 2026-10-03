from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.auth import CurrentUser
from app.domain.models.learner import ActivityType
from app.domain.models.planner import (
    CandidateScore,
    CandidateScoringEvaluation,
    CandidateSequencingEvaluation,
    PlannerCandidate,
    PlannerConstraints,
    PlannerRequest,
    ScoredCandidate,
)
from app.domain.services.activity_evidence_policy import resolve_activity_policy
from app.domain.services.candidate_selection import DiversitySelector, Sequencer
from app.main import app
from test_v3_candidate_generation import (
    CONCEPT_ID,
    LO_ID,
    USER_A,
    USER_B,
    FakeEndpointService as CandidateEndpointService,
    current_user,
    make_concept,
    make_learning_object,
    make_service,
)
from test_v3_learner_relevance import make_mastery, make_skill


CONCEPT_2_ID = UUID("55555555-5555-5555-5555-555555555555")


def scored_candidate(activity_type, score, *, concept_id=CONCEPT_ID, candidate_suffix=None):
    lo = make_learning_object(supported_activity_types=[activity_type.value], concept_id=concept_id)
    candidate = PlannerCandidate(
        candidate_id=f"{LO_ID}:{activity_type.value}:{candidate_suffix or concept_id}",
        learning_object_id=lo.id,
        concept_id=concept_id,
        activity_type=activity_type,
        language_code="en",
        learning_object=lo,
        evidence_policies=[resolve_activity_policy(activity_type)],
        candidate_reason="test candidate",
    )
    return ScoredCandidate(
        candidate=candidate,
        score=CandidateScore(total_score=score, scoring_version="v1"),
    )


def scoring(items):
    return CandidateScoringEvaluation(
        user_id=USER_A,
        target_language_code="en",
        scored_candidates=items,
        metadata={"round": "5D", "scoring": "evaluated"},
    )


def test_diversity_selector_respects_activity_type_limit():
    high_duplicate = scored_candidate(ActivityType.MCQ, 0.99, candidate_suffix="high")
    low_duplicate = scored_candidate(ActivityType.MCQ, 0.98, candidate_suffix="low")
    dictation = scored_candidate(ActivityType.DICTATION, 0.70, candidate_suffix="dictation")

    result = DiversitySelector().select(
        scoring=scoring([high_duplicate, low_duplicate, dictation]),
        request=PlannerRequest(constraints=PlannerConstraints(max_activities=3)),
    )

    assert [item.scored_candidate.candidate.activity_type for item in result.selected_candidates] == [
        ActivityType.MCQ,
        ActivityType.DICTATION,
    ]
    assert [item.candidate.candidate_id for item in result.unselected_candidates] == [low_duplicate.candidate.candidate_id]


def test_budget_returns_fewer_candidates_without_fabrication():
    items = [scored_candidate(ActivityType.MCQ, 0.8)]

    result = DiversitySelector().select(
        scoring=scoring(items),
        request=PlannerRequest(constraints=PlannerConstraints(max_activities=5)),
    )

    assert len(result.selected_candidates) == 1
    assert result.metadata["budget"] == 5


def test_selection_is_deterministic():
    items = [
        scored_candidate(ActivityType.CLOZE, 0.74),
        scored_candidate(ActivityType.MCQ, 0.76),
        scored_candidate(ActivityType.DICTATION, 0.72),
    ]
    request = PlannerRequest(constraints=PlannerConstraints(max_activities=2))

    first = DiversitySelector().select(scoring=scoring(items), request=request)
    second = DiversitySelector().select(scoring=scoring(items), request=request)

    assert first == second


def test_selection_is_score_aware_but_diversity_constrained():
    items = [
        scored_candidate(ActivityType.MCQ, 0.96, concept_id=CONCEPT_ID, candidate_suffix="mcq"),
        scored_candidate(ActivityType.CLOZE, 0.94, concept_id=CONCEPT_ID, candidate_suffix="cloze"),
        scored_candidate(ActivityType.DICTATION, 0.92, concept_id=CONCEPT_2_ID, candidate_suffix="dictation"),
    ]

    result = DiversitySelector().select(
        scoring=scoring(items),
        request=PlannerRequest(constraints=PlannerConstraints(max_activities=2)),
    )

    assert [item.scored_candidate.candidate.activity_type for item in result.selected_candidates] == [
        ActivityType.MCQ,
        ActivityType.DICTATION,
    ]
    assert result.metadata["strategy"] == "deterministic_greedy_constrained_selection"


def test_sequencer_uses_activity_order_not_selection_order():
    selected = DiversitySelector().select(
        scoring=scoring(
            [
                scored_candidate(ActivityType.DICTATION, 0.99),
                scored_candidate(ActivityType.MCQ, 0.70),
                scored_candidate(ActivityType.WATCH, 0.60),
            ]
        ),
        request=PlannerRequest(constraints=PlannerConstraints(max_activities=3)),
    )

    result = Sequencer().sequence(selection=selected)

    assert [item.selected_candidate.scored_candidate.candidate.activity_type for item in result.ordered_candidates] == [
        ActivityType.WATCH,
        ActivityType.MCQ,
        ActivityType.DICTATION,
    ]
    assert [item.sequence_position for item in result.ordered_candidates] == [1, 2, 3]


def test_sequencer_preserves_membership():
    selected = DiversitySelector().select(
        scoring=scoring(
            [
                scored_candidate(ActivityType.CLOZE, 0.7),
                scored_candidate(ActivityType.NOTICE, 0.8),
                scored_candidate(ActivityType.MCQ, 0.9),
            ]
        ),
        request=PlannerRequest(constraints=PlannerConstraints(max_activities=3)),
    )

    result = Sequencer().sequence(selection=selected)

    selected_ids = {item.scored_candidate.candidate.candidate_id for item in selected.selected_candidates}
    ordered_ids = {item.selected_candidate.scored_candidate.candidate.candidate_id for item in result.ordered_candidates}
    assert ordered_ids == selected_ids
    assert result.metadata["membership"] == "preserved"


def test_planner_service_orders_without_writes_or_recalculating_scores():
    lo = make_learning_object(supported_activity_types=["dictation", "mcq", "cloze"]).model_copy(
        update={"learning_value_score": 0.8, "difficulty_score": 0.45}
    )

    class FakeMastery:
        def __init__(self):
            self.upserts = 0

        def get_for_user(self, *, user_id, concept_id):
            return make_mastery()

        def upsert_for_user(self, data):
            self.upserts += 1
            raise AssertionError("5E must not mutate ConceptMastery")

    class FakeSkills:
        def __init__(self):
            self.upserts = 0

        def list_for_user(self, user_id, language_code=None):
            return [make_skill(score=0.35)]

        def upsert_state(self, data):
            self.upserts += 1
            raise AssertionError("5E must not mutate LearnerSkillState")

    service, parts = make_service(learning_object=lo, concept=make_concept())
    mastery = FakeMastery()
    skills = FakeSkills()
    service.concept_mastery = mastery
    service.learner_skill_states = skills

    result = service.order_candidates_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en", max_activities=2)),
        LO_ID,
    )

    assert result.user_id == USER_A
    assert len(result.ordered_candidates) == 2
    assert result.metadata["session_persistence"] == "not_applied"
    assert mastery.upserts == 0
    assert skills.upserts == 0
    assert parts["learning_objects"].upserts == 0


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return CurrentUser(id=self.user_id, role="authenticated", claims={"app_metadata": {}})


class FakeEndpointService(CandidateEndpointService):
    def order_candidates_for_learning_object(self, current_user_arg, request, learning_object_id):
        self.last_user = current_user_arg
        return CandidateSequencingEvaluation(
            user_id=current_user_arg.id,
            target_language_code=request.constraints.target_language_code or "en",
            ordered_candidates=[],
            metadata={"round": "5E", "sequencing": "evaluated"},
        )


def test_ordering_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/planner/ordering/{LO_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_ordering_endpoint_uses_current_user_and_ignores_client_state_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/ordering/{LO_ID}?user_id={USER_B}&score=1&mastery=0&skill=1&relevance=1&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert response.json()["user_id"] == str(USER_A)
    app.dependency_overrides.clear()


def test_ordering_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/ordering/{LO_ID}",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_no_legacy_public_schema_or_ai_access_in_selection_source():
    source = Path("app/domain/services/candidate_selection.py").read_text()
    planner_source = Path("app/domain/services/planner.py").read_text()

    assert "public." not in source
    assert "public." not in planner_source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()
    assert "LLM" not in source


def test_write_path_audit_for_selection_source():
    source = Path("app/domain/services/candidate_selection.py").read_text()

    assert ".upsert" not in source
    assert ".insert(" not in source
    assert ".delete(" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source
    assert "LearningSession" not in source
    assert "SessionActivity" not in source

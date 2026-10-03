from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.auth import CurrentUser
from app.domain.models.learner import ActivityType, LearningSession, SessionActivity
from app.domain.models.planner import (
    CandidateSequencingEvaluation,
    OrderedCandidate,
    PlannerConstraints,
    PlannerRequest,
    SelectedCandidate,
    SessionAssemblyResult,
)
from app.domain.services.candidate_selection import DiversitySelector, Sequencer
from app.domain.services.session_assembly import SessionAssembler, SessionAssemblyError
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
from test_v3_candidate_selection import scored_candidate, scoring
from test_v3_learner_relevance import make_mastery, make_skill


SESSION_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")


class FakeSessions:
    def __init__(self, fail_delete=False):
        self.rows = {}
        self.deleted = []
        self.fail_delete = fail_delete

    def create_for_user(self, data):
        row = LearningSession(id=SESSION_ID, **data)
        self.rows[row.id] = row
        return row

    def delete_for_user(self, *, session_id, user_id):
        if self.fail_delete:
            raise RuntimeError("delete failed")
        self.deleted.append((session_id, user_id))
        self.rows.pop(session_id, None)


class FakeActivities:
    def __init__(self, fail=False):
        self.rows = []
        self.fail = fail

    def create_many(self, rows):
        if self.fail:
            raise RuntimeError("activity insert failed")
        self.rows = [SessionActivity(id=uuid4(), **row) for row in rows]
        return self.rows


def ordered_evaluation(*, activity_types=None, max_activities=None):
    activity_types = activity_types or [ActivityType.MCQ]
    scored = [scored_candidate(activity, 0.9 - (index * 0.05), candidate_suffix=activity.value) for index, activity in enumerate(activity_types)]
    request = PlannerRequest(constraints=PlannerConstraints(max_activities=max_activities))
    selected = DiversitySelector().select(scoring=scoring(scored), request=request)
    return Sequencer().sequence(selection=selected), request


def make_assembler(*, fail_activities=False, fail_delete=False):
    sessions = FakeSessions(fail_delete=fail_delete)
    activities = FakeActivities(fail=fail_activities)
    return SessionAssembler(sessions=sessions, activities=activities), sessions, activities


def test_one_candidate_creates_one_session_activity():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.MCQ])
    assembler, sessions, activities = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert result.session.user_id == USER_A
    assert len(result.activities) == 1
    assert result.activities[0].session_id == result.session.id
    assert activities.rows == result.activities
    assert sessions.rows[SESSION_ID] == result.session


def test_n_candidates_create_n_activities():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.WATCH, ActivityType.MCQ, ActivityType.DICTATION])
    assembler, _, _ = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert len(result.activities) == 3
    assert result.metadata["activity_count"] == 3


def test_exact_5e_order_and_positions_are_preserved():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.DICTATION, ActivityType.MCQ, ActivityType.WATCH])
    assembler, _, _ = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    expected = [
        item.selected_candidate.scored_candidate.candidate.activity_type
        for item in ordering.ordered_candidates
    ]
    assert [activity.activity_type for activity in result.activities] == expected
    assert [activity.position for activity in result.activities] == [1, 2, 3]


def test_learning_object_and_concept_references_are_preserved():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.CLOZE])
    assembler, _, _ = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    candidate = ordering.ordered_candidates[0].selected_candidate.scored_candidate.candidate
    assert result.activities[0].learning_object_id == candidate.learning_object_id
    assert result.activities[0].concept_id == candidate.concept_id


def test_session_preserves_planning_intent_without_full_context_or_scores():
    ordering, _ = ordered_evaluation(activity_types=[ActivityType.MCQ])
    request = PlannerRequest(
        constraints=PlannerConstraints(time_budget_seconds=600, max_activities=1),
    )
    assembler, _, _ = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert result.session.time_budget_seconds == 600
    assert result.session.goal["planning_goal"] == "balanced"
    assert result.session.goal["ordered_candidate_count"] == 1
    assert "PlannerContext" not in result.session.goal
    assert "score" not in result.session.goal
    assert "relevance" not in result.session.goal
    assert result.activities[0].prompt_payload == {}
    assert result.activities[0].expected_response_payload is None


def test_user_isolation_rejects_ordering_for_different_user():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.MCQ])
    ordering = ordering.model_copy(update={"user_id": USER_B})
    assembler, sessions, activities = make_assembler()

    with pytest.raises(SessionAssemblyError):
        assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert sessions.rows == {}
    assert activities.rows == []


def test_invalid_non_contiguous_positions_fail_before_persistence():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.MCQ])
    broken = ordering.model_copy(
        update={
            "ordered_candidates": [
                ordering.ordered_candidates[0].model_copy(update={"sequence_position": 2})
            ]
        }
    )
    assembler, sessions, activities = make_assembler()

    with pytest.raises(SessionAssemblyError):
        assembler.assemble(current_user=current_user(USER_A), request=request, ordering=broken)

    assert sessions.rows == {}
    assert activities.rows == []


def test_failure_during_activity_persistence_cleans_up_session_without_claiming_atomicity():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.MCQ])
    assembler, sessions, _ = make_assembler(fail_activities=True)

    with pytest.raises(SessionAssemblyError) as exc_info:
        assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert "not atomic" in str(exc_info.value)
    assert sessions.rows == {}
    assert sessions.deleted == [(SESSION_ID, USER_A)]


def test_idempotency_is_reported_as_schema_debt():
    ordering, request = ordered_evaluation(activity_types=[ActivityType.MCQ])
    assembler, _, _ = make_assembler()

    result = assembler.assemble(current_user=current_user(USER_A), request=request, ordering=ordering)

    assert result.metadata["idempotency"] == "not_supported_by_current_schema"
    assert result.metadata["transaction"] == "not_available_with_current_supabase_rest_repositories"


def test_planner_service_materializes_trusted_pipeline_without_learner_mutation():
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
            raise AssertionError("5F must not mutate ConceptMastery")

    class FakeSkills:
        def __init__(self):
            self.upserts = 0

        def list_for_user(self, user_id, language_code=None):
            return [make_skill(score=0.35)]

        def upsert_state(self, data):
            self.upserts += 1
            raise AssertionError("5F must not mutate LearnerSkillState")

    service, parts = make_service(learning_object=lo, concept=make_concept())
    sessions = FakeSessions()
    activities = FakeActivities()
    mastery = FakeMastery()
    skills = FakeSkills()
    service.sessions = sessions
    service.activities = activities
    service.concept_mastery = mastery
    service.learner_skill_states = skills

    result = service.assemble_session_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en", max_activities=2)),
        LO_ID,
    )

    assert result.session.user_id == USER_A
    assert len(result.activities) == 2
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
    def assemble_session_for_learning_object(self, current_user_arg, request, learning_object_id):
        self.last_user = current_user_arg
        session = LearningSession(
            id=SESSION_ID,
            user_id=current_user_arg.id,
            language_code=request.constraints.target_language_code or "en",
            type=request.constraints.session_type.value,
            goal={"planning_goal": request.goal.value},
        )
        return SessionAssemblyResult(
            user_id=current_user_arg.id,
            session=session,
            activities=[],
            metadata={"round": "5F", "assembly": "persisted"},
        )


def test_session_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.post(f"/api/v1/v3/learner/me/planner/sessions/{LO_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_session_endpoint_uses_current_user_and_ignores_client_candidate_state():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/planner/sessions/{LO_ID}?user_id={USER_B}&candidate_id=bad&concept_id={uuid4()}&score=1&relevance=1&mastery=0&skill=1&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert response.json()["user_id"] == str(USER_A)
    assert response.json()["session"]["user_id"] == str(USER_A)
    app.dependency_overrides.clear()


def test_session_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/planner/sessions/{LO_ID}",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_no_legacy_ai_assessment_or_review_access_in_session_assembly_source():
    source = Path("app/domain/services/session_assembly.py").read_text()

    assert "public." not in source
    assert "ReviewState" not in source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()
    assert "LLM" not in source
    assert "OpenAI" not in source
    assert "Attempt" not in source
    assert "Assessment" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source


def test_write_path_audit_for_session_assembly_is_limited_to_session_materialization():
    source = Path("app/domain/services/session_assembly.py").read_text()

    assert ".upsert" not in source
    assert "create_for_user" in source
    assert "create_many" in source
    assert "delete_for_user" in source
    assert "prompt_payload\": {}" in source
    assert "expected_response_payload\": None" in source

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.auth import CurrentUser
from app.domain.models.learner import LearnerSkillState, SkillType
from app.domain.models.planner import PlannerConstraints, PlannerRequest, PlannerSessionType, PlanningGoal
from app.domain.models.v3 import Language, UserLanguagePreference
from app.domain.services.planner import PlannerError, PlannerNotImplementedError, PlannerService
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {"ignored": True}})


class FakeLanguages:
    def __init__(self, active_codes=None):
        self.active_codes = set(active_codes or {"en", "ja"})

    def get_active(self, code):
        if code not in self.active_codes:
            return None
        return Language(code=code, name_en=code.upper(), name_native=code.upper(), script="Latn", is_active=True, display_order=1)


class FakePreferences:
    def __init__(self, rows=None):
        self.rows = rows if rows is not None else {
            (USER_A, "en"): UserLanguagePreference(id=uuid4(), user_id=USER_A, language_code="en", is_primary=True),
            (USER_A, "ja"): UserLanguagePreference(id=uuid4(), user_id=USER_A, language_code="ja", is_primary=False),
            (USER_B, "ja"): UserLanguagePreference(id=uuid4(), user_id=USER_B, language_code="ja", is_primary=True),
        }
        self.upserts = 0

    def list_for_user(self, user_id):
        return [row for (owner, _), row in self.rows.items() if owner == user_id]

    def get_by_language_for_user(self, *, user_id, language_code):
        return self.rows.get((user_id, language_code))

    def upsert_for_user(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Planner must not mutate language preferences")


class FakeSkills:
    def __init__(self):
        self.rows = {
            (USER_A, "en", "listening"): LearnerSkillState(
                user_id=USER_A,
                language_code="en",
                skill=SkillType.LISTENING,
                score=0.3,
                confidence=0.7,
                sample_count=2,
            ),
            (USER_B, "ja", "vocabulary"): LearnerSkillState(
                user_id=USER_B,
                language_code="ja",
                skill=SkillType.VOCABULARY,
                score=0.9,
                confidence=0.8,
                sample_count=4,
            ),
        }
        self.upserts = 0

    def list_for_user(self, user_id, language_code=None):
        return [
            row
            for (owner, lang, _), row in self.rows.items()
            if owner == user_id and (language_code is None or lang == language_code)
        ]

    def upsert_initial(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Planner must not initialize skill state")

    def upsert_state(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Planner must not mutate skill state")


def make_service(*, languages=None, preferences=None, skills=None):
    parts = {
        "languages": languages or FakeLanguages(),
        "language_preferences": preferences or FakePreferences(),
        "learner_skill_states": skills or FakeSkills(),
    }
    return PlannerService(**parts), parts


def test_planner_request_rejects_user_and_state_overrides():
    with pytest.raises(ValidationError):
        PlannerRequest.model_validate({"user_id": str(USER_B)})
    with pytest.raises(ValidationError):
        PlannerRequest.model_validate({"mastery": {"overall": 1}})
    with pytest.raises(ValidationError):
        PlannerRequest.model_validate({"constraints": {"target_language_code": "en", "relevance": 1}})


def test_planner_constraints_validate_contract_fields():
    constraints = PlannerConstraints(
        target_language_code=" EN ",
        time_budget_seconds=900,
        max_activities=8,
        session_type=PlannerSessionType.PRACTICE,
    )

    assert constraints.target_language_code == "en"
    with pytest.raises(ValidationError):
        PlannerConstraints(time_budget_seconds=0)
    with pytest.raises(ValidationError):
        PlannerConstraints(max_activities=51)
    with pytest.raises(ValidationError):
        PlannerConstraints(target_language_code=" ")


def test_context_uses_jwt_identity_and_primary_language_by_default():
    service, _ = make_service()

    context = service.build_context(current_user(USER_A), PlannerRequest())

    assert context.user_id == USER_A
    assert context.target_language_code == "en"
    assert context.language_preference.user_id == USER_A
    assert {state.user_id for state in context.learner_skill_states} == {USER_A}


def test_target_language_must_be_saved_preference_for_current_user():
    service, _ = make_service()

    context = service.build_context(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="ja")),
    )

    assert context.target_language_code == "ja"
    with pytest.raises(PlannerError):
        service.build_context(
            current_user(USER_A),
            PlannerRequest(constraints=PlannerConstraints(target_language_code="fr")),
        )


def test_inactive_language_fails_before_context_is_returned():
    service, _ = make_service(languages=FakeLanguages(active_codes={"en"}))

    with pytest.raises(PlannerError):
        service.build_context(
            current_user(USER_A),
            PlannerRequest(constraints=PlannerConstraints(target_language_code="ja")),
        )


def test_context_contains_policy_registry_without_generating_candidates():
    service, _ = make_service()

    context = service.build_context(current_user(USER_A), PlannerRequest())

    assert len(context.activity_evidence_policies) == 12
    assert context.candidates == []
    assert context.relevant_learning_objects == []
    assert context.learner_relevance == []
    assert context.concept_mastery == []
    assert context.metadata["candidate_generation"] == "available_for_single_learning_object"


def test_planning_behavior_fails_explicitly():
    service, _ = make_service()

    with pytest.raises(PlannerNotImplementedError) as exc_info:
        service.plan(current_user(USER_A), PlannerRequest(goal=PlanningGoal.BALANCED))

    assert "not implemented in Round 5B" in str(exc_info.value)


def test_planner_service_does_not_mutate_learner_state():
    service, parts = make_service()

    service.build_context(current_user(USER_A), PlannerRequest())

    assert parts["language_preferences"].upserts == 0
    assert parts["learner_skill_states"].upserts == 0


def test_no_legacy_public_schema_access_in_planner_source():
    from pathlib import Path

    source = Path("app/domain/services/planner.py").read_text()

    assert "public." not in source
    assert "review_states" not in source
    assert "fsrs" not in source.casefold()


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


class FakeEndpointService:
    def __init__(self):
        self.service, _ = make_service()
        self.last_user = None

    def build_context(self, current_user_arg, request):
        self.last_user = current_user_arg
        return self.service.build_context(current_user_arg, request)


def test_planner_context_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get("/api/v1/v3/learner/me/planner/context")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_planner_context_endpoint_uses_current_user_not_query_user_id():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/context?user_id={USER_B}&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert response.json()["user_id"] == str(USER_A)
    app.dependency_overrides.clear()


def test_planner_context_endpoint_validates_constraints():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: FakeEndpointService()
    client = TestClient(app)

    response = client.get(
        "/api/v1/v3/learner/me/planner/context?time_budget_seconds=0",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    app.dependency_overrides.clear()


def test_planner_context_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        "/api/v1/v3/learner/me/planner/context",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()

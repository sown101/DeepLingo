from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_planner_service
from app.core.security import AuthenticationError
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType, LearningObject
from app.domain.models.learner import ActivityType
from app.domain.models.planner import PlannerConstraints, PlannerRequest
from app.domain.models.v3 import Language, UserLanguagePreference
from app.domain.services.candidate_generation import CandidateGenerationError, CandidateGenerator
from app.domain.services.planner import PlannerError, PlannerService
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
LO_ID = UUID("33333333-3333-3333-3333-333333333333")
CONCEPT_ID = UUID("44444444-4444-4444-4444-444444444444")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def make_learning_object(*, supported_activity_types=None, evidence_text="I kept putting it off.", concept_id=CONCEPT_ID):
    activity_types = supported_activity_types if supported_activity_types is not None else ["mcq", "cloze", "dictation"]
    return LearningObject(
        id=LO_ID,
        concept_id=concept_id,
        video_id=uuid4(),
        transcript_segment_id=uuid4(),
        evidence_text=evidence_text,
        start_ms=1000,
        end_ms=3000,
        supported_activity_types=activity_types,
    )


def make_concept(*, language_code="en", concept_id=CONCEPT_ID):
    return Concept(
        id=concept_id,
        language_code=language_code,
        type=ConceptType.PHRASAL_VERB,
        canonical_text="put something off",
        normalized_text="put something off",
        sense_key="to delay doing something",
    )


class FakeLanguages:
    def get_active(self, code):
        if code not in {"en", "ja"}:
            return None
        return Language(code=code, name_en=code.upper(), name_native=code.upper(), script="Latn", is_active=True, display_order=1)


class FakePreferences:
    def __init__(self):
        self.rows = {
            (USER_A, "en"): UserLanguagePreference(id=uuid4(), user_id=USER_A, language_code="en", is_primary=True),
            (USER_B, "ja"): UserLanguagePreference(id=uuid4(), user_id=USER_B, language_code="ja", is_primary=True),
        }
        self.upserts = 0

    def list_for_user(self, user_id):
        return [row for (owner, _), row in self.rows.items() if owner == user_id]

    def get_by_language_for_user(self, *, user_id, language_code):
        return self.rows.get((user_id, language_code))

    def upsert_for_user(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Candidate generation must not mutate preferences")


class FakeSkills:
    def __init__(self):
        self.upserts = 0

    def list_for_user(self, user_id, language_code=None):
        return []

    def upsert_state(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Candidate generation must not mutate skill states")


class FakeLearningObjects:
    def __init__(self, row=None):
        self.row = row or make_learning_object()
        self.upserts = 0

    def get_by_id(self, learning_object_id):
        return self.row if self.row and learning_object_id == self.row.id else None

    def upsert_by_occurrence(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Candidate generation must not persist candidates")


class FakeConcepts:
    def __init__(self, row=None):
        self.row = row or make_concept()
        self.upserts = 0

    def get_by_id(self, concept_id):
        return self.row if self.row and concept_id == self.row.id else None

    def upsert_by_normalized(self, *args, **kwargs):
        self.upserts += 1
        raise AssertionError("Candidate generation must not mutate concepts")


def make_service(*, learning_object=None, concept=None):
    parts = {
        "languages": FakeLanguages(),
        "language_preferences": FakePreferences(),
        "learner_skill_states": FakeSkills(),
        "learning_objects": FakeLearningObjects(learning_object),
        "concepts": FakeConcepts(concept),
    }
    return PlannerService(**parts), parts


def test_one_learning_object_generates_deterministic_candidate_set():
    lo = make_learning_object(supported_activity_types=["mcq"])

    first = CandidateGenerator().generate(learning_object=lo, concept=make_concept(), target_language_code="en")
    second = CandidateGenerator().generate(learning_object=lo, concept=make_concept(), target_language_code="en")

    assert first == second
    assert [item.activity_type for item in first] == [ActivityType.MCQ]
    assert first[0].candidate_id == f"{LO_ID}:mcq:default"


def test_multiple_activity_candidates_preserve_provenance():
    candidates = CandidateGenerator().generate(
        learning_object=make_learning_object(supported_activity_types=["mcq", "cloze", "dictation"]),
        concept=make_concept(),
        target_language_code="en",
    )

    assert [item.activity_type for item in candidates] == [ActivityType.MCQ, ActivityType.CLOZE, ActivityType.DICTATION]
    assert {item.learning_object_id for item in candidates} == {LO_ID}
    assert {item.concept_id for item in candidates} == {CONCEPT_ID}
    assert all(item.generation_metadata["source"] == "learning_object" for item in candidates)


def test_same_learning_object_can_have_multiple_candidate_ids():
    candidates = CandidateGenerator().generate(
        learning_object=make_learning_object(supported_activity_types=["mcq", "cloze"]),
        concept=make_concept(),
        target_language_code="en",
    )

    assert len({item.learning_object_id for item in candidates}) == 1
    assert len({item.candidate_id for item in candidates}) == 2


def test_no_evidence_policy_does_not_automatically_block_generation():
    candidates = CandidateGenerator().generate(
        learning_object=make_learning_object(supported_activity_types=["watch", "notice"]),
        concept=make_concept(),
        target_language_code="en",
    )

    assert [item.activity_type for item in candidates] == [ActivityType.WATCH, ActivityType.NOTICE]
    assert all(item.evidence_policies[0].produces_evidence is False for item in candidates)


def test_deferred_activity_is_omitted_with_explicit_reason():
    candidates = CandidateGenerator().generate(
        learning_object=make_learning_object(supported_activity_types=["mcq", "speaking"]),
        concept=make_concept(),
        target_language_code="en",
    )

    assert [item.activity_type for item in candidates] == [ActivityType.MCQ]
    assert candidates[0].generation_metadata["omitted_activity_types"]["speaking"]


def test_empty_supported_types_uses_structural_defaults():
    candidates = CandidateGenerator().generate(
        learning_object=make_learning_object(supported_activity_types=[]),
        concept=make_concept(),
        target_language_code="en",
    )

    assert [item.activity_type for item in candidates] == [
        ActivityType.WATCH,
        ActivityType.NOTICE,
        ActivityType.MCQ,
        ActivityType.CLOZE,
        ActivityType.DICTATION,
    ]


def test_invalid_learning_object_fails_explicitly():
    with pytest.raises(CandidateGenerationError):
        CandidateGenerator().generate(
            learning_object=make_learning_object(evidence_text=""),
            concept=make_concept(),
            target_language_code="en",
        )
    with pytest.raises(CandidateGenerationError):
        CandidateGenerator().generate(
            learning_object=make_learning_object(supported_activity_types=["invented"]),
            concept=make_concept(),
            target_language_code="en",
        )


def test_language_and_concept_mismatch_fail_explicitly():
    with pytest.raises(CandidateGenerationError):
        CandidateGenerator().generate(
            learning_object=make_learning_object(),
            concept=make_concept(language_code="ja"),
            target_language_code="en",
        )
    with pytest.raises(CandidateGenerationError):
        CandidateGenerator().generate(
            learning_object=make_learning_object(concept_id=uuid4()),
            concept=make_concept(),
            target_language_code="en",
        )


def test_planner_service_generates_candidates_from_trusted_context():
    service, _ = make_service()

    context = service.generate_candidates_for_learning_object(
        current_user(USER_A),
        PlannerRequest(constraints=PlannerConstraints(target_language_code="en")),
        LO_ID,
    )

    assert context.user_id == USER_A
    assert context.target_language_code == "en"
    assert len(context.candidates) == 3
    assert context.learner_relevance == []
    assert context.metadata["candidate_count"] == 3


def test_planner_service_rejects_untrusted_language_context():
    service, _ = make_service(concept=make_concept(language_code="ja"))

    with pytest.raises(PlannerError):
        service.generate_candidates_for_learning_object(
            current_user(USER_A),
            PlannerRequest(constraints=PlannerConstraints(target_language_code="en")),
            LO_ID,
        )


def test_generator_does_not_mutate_repositories_or_calculate_relevance():
    service, parts = make_service()

    context = service.generate_candidates_for_learning_object(current_user(USER_A), PlannerRequest(), LO_ID)

    assert context.learner_relevance == []
    assert parts["language_preferences"].upserts == 0
    assert parts["learner_skill_states"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["concepts"].upserts == 0


def test_no_legacy_public_schema_access_in_candidate_generation_source():
    from pathlib import Path

    source = Path("app/domain/services/candidate_generation.py").read_text()
    planner_source = Path("app/domain/services/planner.py").read_text()

    assert "public." not in source
    assert "public." not in planner_source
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

    def generate_candidates_for_learning_object(self, current_user_arg, request, learning_object_id):
        self.last_user = current_user_arg
        return self.service.generate_candidates_for_learning_object(current_user_arg, request, learning_object_id)


def test_candidates_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/planner/candidates/{LO_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_candidates_endpoint_uses_current_user_not_query_user_id():
    app.dependency_overrides.clear()
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_planner_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/candidates/{LO_ID}?user_id={USER_B}&score=1&priority=1&target_language_code=en",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    body = response.json()
    assert body["user_id"] == str(USER_A)
    assert "score" not in body["candidates"][0]
    app.dependency_overrides.clear()


def test_candidates_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/planner/candidates/{LO_ID}",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()

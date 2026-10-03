from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_eligibility_service
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType
from app.domain.models.review import (
    FSRSState,
    ReviewCandidate,
    ReviewCandidateStatus,
    ReviewEligibilityReason,
    ReviewMode,
    initial_review_state,
)
from app.domain.services.review_candidates import ReviewCandidateService
from app.domain.services.review_eligibility import ReviewEligibilityError, ReviewEligibilityService
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_A = UUID("33333333-3333-3333-3333-333333333333")
CONCEPT_B = UUID("44444444-4444-4444-4444-444444444444")
STATE_A = UUID("55555555-5555-5555-5555-555555555555")
STATE_B = UUID("66666666-6666-6666-6666-666666666666")
NOW = datetime(2026, 9, 6, 8, 0, 0, tzinfo=UTC)


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def review_state(
    *,
    user_id=USER_A,
    concept_id=CONCEPT_A,
    review_mode=ReviewMode.CONCEPT_TO_MEANING,
    state=FSRSState.REVIEW,
    due_at=NOW,
    reps=1,
    state_id=STATE_A,
):
    return initial_review_state(
        user_id=user_id,
        concept_id=concept_id,
        review_mode=ReviewMode.CONCEPT_TO_MEANING if not isinstance(review_mode, ReviewMode) else review_mode,
        due_at=due_at,
    ).model_copy(
        update={
            "id": state_id,
            "review_mode": review_mode,
            "state": state,
            "stability": 1.5 if state != FSRSState.NEW else 0,
            "difficulty": 4.5 if state != FSRSState.NEW else 0,
            "elapsed_days": 1 if state != FSRSState.NEW else 0,
            "scheduled_days": 1 if state != FSRSState.NEW else 0,
            "reps": reps,
            "last_reviewed_at": NOW - timedelta(days=1) if state != FSRSState.NEW else None,
        }
    )


class FakeReviewStates:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.updates = 0
        self.inserts = 0

    def list_available_for_user(self, *, user_id, due_at, limit=50):
        return [
            row
            for row in self.rows
            if row.user_id == user_id and row.due_at <= due_at
        ][:limit]

    def get_for_user(self, *, user_id, concept_id, review_mode):
        return next(
            (
                row
                for row in self.rows
                if row.user_id == user_id and row.concept_id == concept_id and row.review_mode == review_mode
            ),
            None,
        )

    def update_scheduling_state(self, *_args, **_kwargs):
        self.updates += 1
        raise AssertionError("ReviewEligibilityService must not mutate ReviewState")

    def create_initial_for_user(self, *_args, **_kwargs):
        self.inserts += 1
        raise AssertionError("ReviewEligibilityService must not create ReviewState")


class FakeConcepts:
    def __init__(self, *, missing=False, language_code="en"):
        self.missing = missing
        self.language_code = language_code
        self.upserts = 0

    def get_by_id(self, concept_id):
        if self.missing:
            return None
        return Concept(
            id=concept_id,
            language_code=self.language_code,
            type=ConceptType.VOCABULARY,
            canonical_text="defer",
            normalized_text="defer",
            sense_key="to postpone an action",
        )

    def upsert_by_normalized(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewEligibilityService must not mutate Concept")


def make_service(rows=None, *, concepts=None, now=NOW):
    states = FakeReviewStates(rows)
    candidate_service = ReviewCandidateService(
        review_states=states,
        concepts=concepts or FakeConcepts(),
        now=now,
    )
    return ReviewEligibilityService(candidates=candidate_service, now=now), states, candidate_service.concepts


def test_owned_candidate_is_eligible():
    service, _, _ = make_service([review_state()])

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is True
    assert result.reasons == []


def test_cross_user_candidate_returns_safe_404():
    service, _, _ = make_service([review_state(user_id=USER_B, state_id=STATE_B)])

    with pytest.raises(ReviewEligibilityError, match="not found"):
        service.evaluate_for_identity(
            current_user(USER_A),
            concept_id=CONCEPT_A,
            review_mode=ReviewMode.CONCEPT_TO_MEANING,
        )


def test_missing_concept_is_ineligible():
    service, _, _ = make_service([review_state()], concepts=FakeConcepts(missing=True))

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.MISSING_CONCEPT]


def test_invalid_review_mode_is_ineligible():
    state = review_state(review_mode="bogus")
    service, _, _ = make_service([])

    result = service.evaluate_for_review_state(current_user(), state)

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.INVALID_REVIEW_MODE]


def test_unsupported_review_mode_is_ineligible():
    state = review_state(review_mode=ReviewMode.SHADOWING_PROMPT)
    service, _, _ = make_service([])

    result = service.evaluate_for_review_state(current_user(), state)

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.UNSUPPORTED_REVIEW_MODE]


def test_invalid_language_is_ineligible():
    service, _, _ = make_service([review_state()], concepts=FakeConcepts(language_code=" "))

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.INVALID_LANGUAGE]


def test_missing_required_context_is_ineligible():
    state = review_state().model_copy(update={"id": None})
    service, _, _ = make_service([])

    result = service.evaluate_for_review_state(current_user(), state)

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.MISSING_REQUIRED_CONTEXT]


@pytest.mark.parametrize(
    ("state", "expected_status"),
    [
        (FSRSState.NEW, ReviewCandidateStatus.NEW),
        (FSRSState.REVIEW, ReviewCandidateStatus.DUE),
        (FSRSState.RELEARNING, ReviewCandidateStatus.OVERDUE),
    ],
)
def test_valid_new_due_and_overdue_candidates_are_eligible(state, expected_status):
    due_at = NOW - timedelta(seconds=20) if expected_status == ReviewCandidateStatus.OVERDUE else NOW
    reps = 0 if state == FSRSState.NEW else 1
    service, _, _ = make_service([review_state(state=state, due_at=due_at, reps=reps)])

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is True
    assert result.candidate_status == expected_status


def test_future_candidate_is_not_eligible():
    service, _, _ = make_service([review_state(due_at=NOW + timedelta(seconds=1))])

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.INVALID_REVIEW_STATE]


def test_malformed_review_state_is_ineligible():
    state = review_state(state=FSRSState.NEW, reps=0).model_copy(update={"reps": 1})
    service, _, _ = make_service([])

    result = service.evaluate_for_review_state(current_user(), state)

    assert result.eligible is False
    assert result.reasons == [ReviewEligibilityReason.INVALID_REVIEW_STATE]


def test_new_state_does_not_require_review_event():
    service, _, _ = make_service([review_state(state=FSRSState.NEW, reps=0)])

    result = service.evaluate_for_identity(
        current_user(),
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.eligible is True
    assert result.candidate_status == ReviewCandidateStatus.NEW


def test_eligibility_is_deterministic():
    service, _, _ = make_service([review_state(due_at=NOW - timedelta(seconds=4))])

    first = service.evaluate_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    second = service.evaluate_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert first == second


def test_collection_returns_one_result_per_candidate_and_neutral_order_only():
    service, _, _ = make_service(
        [
            review_state(concept_id=CONCEPT_B, review_mode=ReviewMode.TEXT_TO_MEANING, state_id=STATE_B),
            review_state(concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING, state_id=STATE_A),
        ]
    )

    result = service.evaluate_collection(current_user())

    assert [item.concept_id for item in result.items] == [CONCEPT_A, CONCEPT_B]
    assert all(item.eligible for item in result.items)
    assert result.metadata["ranking"] == "not_applied"


def test_client_candidate_cannot_override_user_or_language():
    service, _, _ = make_service([])
    candidate = ReviewCandidate(
        candidate_id=f"{USER_A}:{CONCEPT_A}:concept_to_meaning",
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
        review_state_id=STATE_A,
        language_code="client-forged",
        status=ReviewCandidateStatus.DUE,
        due_at=NOW,
        state=FSRSState.REVIEW,
    )

    result = service.evaluate_candidate(current_user(), candidate)

    assert result.eligible is True
    assert "client-forged" not in result.model_dump_json()
    forged_owner = candidate.model_copy(update={"candidate_id": f"{USER_B}:{CONCEPT_A}:concept_to_meaning"})
    with pytest.raises(ReviewEligibilityError, match="not found"):
        service.evaluate_candidate(current_user(USER_A), forged_owner)


def test_no_review_state_review_event_mastery_skill_fsrs_or_session_mutation():
    source = Path("app/domain/services/review_eligibility.py").read_text()

    for forbidden in [
        "update_scheduling_state",
        "ReviewEvent",
        "ReviewScheduler",
        "FSRSAdapter",
        "from fsrs import",
        "review_card",
        "MasteryUpdater",
        "SkillAggregator",
        "LearningSession",
        "SessionActivity",
        "ActivityGenerator",
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
    ]:
        assert forbidden not in source


def test_no_learning_object_selection_relevance_scoring_ranking_or_planner_dependency():
    source = Path("app/domain/services/review_eligibility.py").read_text()

    for forbidden in [
        "LearningObject",
        "LearnerRelevanceService",
        "ConceptMastery",
        "LearnerSkillState",
        "Scorer",
        "PlannerCandidate",
        "PlannerService",
        "priority",
        "learning_value",
        "difficulty_fit",
        "mastery_gap",
        "skill_gap",
    ]:
        assert forbidden not in source


def test_no_legacy_flashcard_mobile_or_neo4j_dependency():
    source = Path("app/domain/services/review_eligibility.py").read_text()

    for forbidden in [
        "flashcards",
        "flashcard_reviews",
        "saved_words",
        "user_vocabulary_progress",
        "get_due_flashcards",
        "neo4j",
        "mobile",
        "public.",
    ]:
        assert forbidden not in source


class AuthVerifier:
    def __init__(self, user_id=USER_A):
        self.user_id = user_id

    def verify(self, token: str):
        return current_user(self.user_id)


class FakeEndpointEligibilityService:
    def __init__(self):
        self.service, _, _ = make_service([review_state()])
        self.received_user_id = None

    def evaluate_collection(self, current_user_arg, *, limit=50):
        self.received_user_id = current_user_arg.id
        return self.service.evaluate_collection(current_user_arg, limit=limit)

    def evaluate_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.received_user_id = current_user_arg.id
        return self.service.evaluate_for_identity(
            current_user_arg,
            concept_id=concept_id,
            review_mode=review_mode,
        )


def test_collection_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get("/api/v1/v3/learner/me/review-candidates/eligibility")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_collection_endpoint_uses_jwt_identity_and_ignores_authority_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointEligibilityService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_eligibility_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/eligibility?user_id={USER_B}&language_code=fr&eligible=true",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["items"][0]["eligible"] is True
    assert "fr" not in str(body)
    assert fake.received_user_id == USER_A
    app.dependency_overrides.clear()


def test_single_endpoint_cross_user_or_missing_candidate_returns_safe_404():
    app.dependency_overrides.clear()
    fake = FakeEndpointEligibilityService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_eligibility_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/{uuid4()}/concept_to_meaning/eligibility",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()


def test_single_endpoint_returns_owned_structural_ineligibility_as_200():
    app.dependency_overrides.clear()
    fake = FakeEndpointEligibilityService()
    fake.service, _, _ = make_service([review_state(due_at=NOW + timedelta(seconds=1))])
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_eligibility_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_A}/concept_to_meaning/eligibility",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert response.json()["eligible"] is False
    assert response.json()["reasons"] == ["invalid_review_state"]
    app.dependency_overrides.clear()

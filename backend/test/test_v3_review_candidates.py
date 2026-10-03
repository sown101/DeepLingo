from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_candidate_service
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType
from app.domain.models.review import (
    FSRSState,
    ReviewCandidateStatus,
    ReviewMode,
    ReviewState,
    initial_review_state,
)
from app.domain.services.review_candidates import ReviewCandidateError, ReviewCandidateService
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_A = UUID("33333333-3333-3333-3333-333333333333")
CONCEPT_B = UUID("44444444-4444-4444-4444-444444444444")
STATE_ID = UUID("55555555-5555-5555-5555-555555555555")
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
    state_id=STATE_ID,
) -> ReviewState:
    return ReviewState(
        id=state_id,
        user_id=user_id,
        concept_id=concept_id,
        review_mode=review_mode,
        fsrs_state=state,
        due_at=due_at,
        stability=2.2 if state != FSRSState.NEW else 0,
        difficulty=5.1 if state != FSRSState.NEW else 0,
        elapsed_days=1 if state != FSRSState.NEW else 0,
        scheduled_days=1 if state != FSRSState.NEW else 0,
        reps=reps,
        lapses=0,
        last_reviewed_at=NOW - timedelta(days=1) if state != FSRSState.NEW else None,
    )


def new_review_state(*, due_at=NOW, user_id=USER_A) -> ReviewState:
    return initial_review_state(
        user_id=user_id,
        concept_id=CONCEPT_A,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
        due_at=due_at,
    ).model_copy(update={"id": STATE_ID})


class FakeReviewStates:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.list_calls = []
        self.updates = 0
        self.inserts = 0

    def list_available_for_user(self, *, user_id, due_at, limit=50):
        self.list_calls.append((user_id, due_at, limit))
        return [
            row
            for row in self.rows
            if row.user_id == user_id and row.due_at <= due_at
        ][:limit]

    def update_scheduling_state(self, *_args, **_kwargs):
        self.updates += 1
        raise AssertionError("ReviewCandidateService must not mutate ReviewState")

    def create_initial_for_user(self, *_args, **_kwargs):
        self.inserts += 1
        raise AssertionError("ReviewCandidateService must not create ReviewState")


class FakeConcepts:
    def __init__(self, *, language_code="en", missing=False):
        self.language_code = language_code
        self.missing = missing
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
        raise AssertionError("ReviewCandidateService must not mutate Concept")


def make_service(rows=None, *, concepts=None, now=NOW):
    states = FakeReviewStates(rows)
    concept_repo = concepts or FakeConcepts()
    return ReviewCandidateService(review_states=states, concepts=concept_repo, now=now), states, concept_repo


def test_new_review_state_is_candidate():
    service, _, _ = make_service([new_review_state(due_at=NOW)])

    result = service.list_candidates(current_user())

    assert len(result.items) == 1
    assert result.items[0].status == ReviewCandidateStatus.NEW
    assert result.items[0].state == FSRSState.NEW
    assert result.items[0].overdue_by_seconds == 0


def test_due_review_state_is_candidate():
    service, _, _ = make_service([review_state(due_at=NOW)])

    result = service.list_candidates(current_user())

    assert result.items[0].status == ReviewCandidateStatus.DUE
    assert result.items[0].overdue_by_seconds == 0


def test_overdue_review_state_is_candidate():
    service, _, _ = make_service([review_state(due_at=NOW - timedelta(seconds=90))])

    result = service.list_candidates(current_user())

    assert result.items[0].status == ReviewCandidateStatus.OVERDUE
    assert result.items[0].overdue_by_seconds == 90


def test_future_review_state_is_not_candidate():
    service, _, _ = make_service([review_state(due_at=NOW + timedelta(seconds=1))])

    result = service.list_candidates(current_user())

    assert result.items == []


def test_new_state_at_now_is_not_overdue():
    service, _, _ = make_service([new_review_state(due_at=NOW)])

    candidate = service.list_candidates(current_user()).items[0]

    assert candidate.status == ReviewCandidateStatus.NEW
    assert candidate.overdue_by_seconds == 0


def test_overdue_duration_is_correct():
    service, _, _ = make_service([review_state(due_at=NOW - timedelta(hours=2, seconds=3))])

    candidate = service.list_candidates(current_user()).items[0]

    assert candidate.overdue_by_seconds == 7203


def test_timezone_aware_comparison_and_non_utc_conversion():
    plus_seven = timezone(timedelta(hours=7))
    due_at = datetime(2026, 9, 6, 14, 59, 0, tzinfo=plus_seven)
    service, _, _ = make_service([review_state(due_at=due_at)])

    candidate = service.list_candidates(current_user()).items[0]

    assert candidate.status == ReviewCandidateStatus.OVERDUE
    assert candidate.due_at == datetime(2026, 9, 6, 7, 59, 0, tzinfo=UTC)
    assert candidate.overdue_by_seconds == 60


def test_naive_datetime_rejected_or_normalized_safely():
    service, _, _ = make_service([], now=datetime(2026, 9, 6, 8, 0, 0))

    with pytest.raises(ReviewCandidateError, match="now must be timezone-aware"):
        service.list_candidates(current_user())

    state = review_state().model_copy(update={"due_at": datetime(2026, 9, 6, 8, 0, 0)})
    service, _, _ = make_service([])
    with pytest.raises(ReviewCandidateError, match="due_at must be timezone-aware"):
        service.get_candidate_for_state(current_user(), state, now=NOW)


def test_candidate_identity_is_deterministic_and_same_state_matches():
    state = review_state(review_mode=ReviewMode.AUDIO_TO_TEXT)
    service, _, _ = make_service([state])

    first = service.list_candidates(current_user()).items[0]
    second = service.get_candidate_for_state(current_user(), state, now=NOW)

    assert first.candidate_id == second.candidate_id
    assert first.candidate_id == f"{USER_A}:{CONCEPT_A}:audio_to_text"


def test_candidate_generation_is_read_only():
    service, states, concepts = make_service([review_state()])

    result = service.list_candidates(current_user())

    assert len(result.items) == 1
    assert states.updates == 0
    assert states.inserts == 0
    assert concepts.upserts == 0


def test_cross_user_isolation():
    service, states, _ = make_service(
        [
            review_state(user_id=USER_A, concept_id=CONCEPT_A),
            review_state(user_id=USER_B, concept_id=CONCEPT_B, state_id=uuid4()),
        ]
    )

    result = service.list_candidates(current_user(USER_A))

    assert [item.concept_id for item in result.items] == [CONCEPT_A]
    assert states.list_calls[0][0] == USER_A


def test_client_cannot_override_language():
    service, _, _ = make_service([review_state()], concepts=FakeConcepts(language_code="JA"))

    candidate = service.list_candidates(current_user()).items[0]

    assert candidate.language_code == "ja"


def test_missing_concept_and_language_fail_closed():
    service, _, _ = make_service([review_state()], concepts=FakeConcepts(missing=True))
    with pytest.raises(ReviewCandidateError, match="Concept not found"):
        service.list_candidates(current_user())

    service, _, _ = make_service([review_state()], concepts=FakeConcepts(language_code=" "))
    with pytest.raises(ReviewCandidateError, match="Concept language"):
        service.list_candidates(current_user())


def test_invalid_review_mode_rejected():
    state = review_state().model_copy(update={"review_mode": "bogus"})
    service, _, _ = make_service([])

    with pytest.raises(ReviewCandidateError, match="invalid review_mode"):
        service.get_candidate_for_state(current_user(), state, now=NOW)


def test_missing_due_at_handled_explicitly():
    state = review_state().model_copy(update={"due_at": None})
    service, _, _ = make_service([])

    with pytest.raises(ReviewCandidateError, match="due_at must be a datetime"):
        service.get_candidate_for_state(current_user(), state, now=NOW)


def test_malformed_new_state_rejected():
    state = new_review_state().model_copy(update={"reps": 1})
    service, _, _ = make_service([])

    with pytest.raises(ReviewCandidateError, match="invalid new-state"):
        service.get_candidate_for_state(current_user(), state, now=NOW)


def test_no_learning_object_selection_relevance_scoring_or_ranking():
    source = Path("app/domain/services/review_candidates.py").read_text()

    assert "LearningObject" not in source
    assert "LearnerRelevance" not in source
    assert "ConceptMastery" not in source
    assert "LearnerSkillState" not in source
    assert "Scorer" not in source
    assert "priority" not in source.casefold()
    assert ".sort(key=lambda item: (str(item.concept_id), item.review_mode.value))" in source


def test_no_review_state_review_event_fsrs_mastery_skill_or_session_mutation():
    source = Path("app/domain/services/review_candidates.py").read_text()

    for forbidden in [
        "update_scheduling_state",
        "ReviewEvent",
        "FSRSAdapter",
        "review_card",
        "MasteryUpdater",
        "SkillAggregator",
        "LearningSession",
        "SessionActivity",
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
    ]:
        assert forbidden not in source


def test_no_legacy_flashcard_planner_mobile_or_neo4j_dependency():
    source = Path("app/domain/services/review_candidates.py").read_text()

    for forbidden in [
        "flashcards",
        "flashcard_reviews",
        "saved_words",
        "user_vocabulary_progress",
        "get_due_flashcards",
        "PlannerCandidate",
        "PlannerService",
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


class FakeEndpointCandidateService:
    def __init__(self):
        self.service, self.states, _ = make_service([review_state()])
        self.received_user_id = None

    def list_candidates(self, current_user_arg, *, limit=50):
        self.received_user_id = current_user_arg.id
        return self.service.list_candidates(current_user_arg, limit=limit)


def test_review_candidates_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get("/api/v1/v3/learner/me/review-candidates")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_review_candidates_endpoint_uses_jwt_identity_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointCandidateService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_candidate_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates?user_id={USER_B}&language_code=fr&mastery_score=1&fsrs_rating=easy",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["items"][0]["candidate_id"] == f"{USER_A}:{CONCEPT_A}:concept_to_meaning"
    assert body["items"][0]["language_code"] == "en"
    assert fake.received_user_id == USER_A
    app.dependency_overrides.clear()

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_selection_service
from app.domain.models.auth import CurrentUser
from app.domain.models.review import (
    REVIEW_SELECTION_MAX_CANDIDATES,
    ReviewCandidateEligibility,
    ReviewCandidateScore,
    ReviewCandidateScoreList,
    ReviewCandidateStatus,
    ReviewMode,
    ReviewScoreFactor,
    ReviewScoreFactorName,
    ReviewScoreFactorStatus,
    ReviewScoreFactors,
    ReviewSelectionRequest,
    ReviewSelectionResult,
)
from app.domain.services.review_selection import REVIEW_SELECTION_POLICY_VERSION, ReviewSelectionService
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_A = UUID("33333333-3333-3333-3333-333333333333")
CONCEPT_B = UUID("44444444-4444-4444-4444-444444444444")
CONCEPT_C = UUID("55555555-5555-5555-5555-555555555555")
CONCEPT_D = UUID("66666666-6666-6666-6666-666666666666")
STATE_A = UUID("77777777-7777-7777-7777-777777777777")
NOW = datetime(2026, 9, 6, 8, 0, 0, tzinfo=UTC)


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def scored_candidate(
    *,
    user_id=USER_A,
    concept_id=CONCEPT_A,
    review_mode=ReviewMode.CONCEPT_TO_MEANING,
    score=0.5,
    eligible=True,
    status=ReviewCandidateStatus.DUE,
):
    mode_value = review_mode.value if isinstance(review_mode, ReviewMode) else str(review_mode)
    candidate_id = f"{user_id}:{concept_id}:{mode_value}"
    eligibility = ReviewCandidateEligibility(
        candidate_id=candidate_id,
        concept_id=concept_id,
        review_mode=review_mode,
        review_state_id=STATE_A,
        candidate_status=status,
        eligible=eligible,
        reasons=[],
    )
    return ReviewCandidateScore(
        candidate_id=candidate_id,
        concept_id=concept_id,
        review_mode=review_mode,
        review_state_id=STATE_A,
        candidate_status=status,
        eligible=eligible,
        score=score if eligible else None,
        factors=_factors() if eligible else None,
        eligibility=eligibility,
        scoring_policy_version="review-scoring-v1",
        generated_at=NOW,
    )


def score_list(items):
    return ReviewCandidateScoreList(items=items, generated_at=NOW)


def selector():
    return ReviewSelectionService(scoring=FakeScoring([]), now=NOW)


def _factors():
    return ReviewScoreFactors(
        mastery_gap=_factor(ReviewScoreFactorName.MASTERY_GAP, 0.5),
        skill_gap=_factor(ReviewScoreFactorName.SKILL_GAP, 0.5),
        relevance=_factor(ReviewScoreFactorName.RELEVANCE, 0.5),
        learning_value=_factor(ReviewScoreFactorName.LEARNING_VALUE, 0.5),
        difficulty_fit=_factor(ReviewScoreFactorName.DIFFICULTY_FIT, 0.5),
        overdue_signal=_factor(ReviewScoreFactorName.OVERDUE_SIGNAL, 0.5),
    )


def _factor(name, value):
    return ReviewScoreFactor(
        name=name,
        value=value,
        configured_weight=0.1,
        effective_weight=0.1,
        weighted_score=0.05,
        status=ReviewScoreFactorStatus.AVAILABLE,
        source="test",
    )


class FakeScoring:
    def __init__(self, items):
        self.items = list(items)
        self.calls = []

    def score_collection(self, current_user_arg, *, now=None, limit=50):
        self.calls.append((current_user_arg.id, now, limit))
        return score_list([item for item in self.items if item.candidate_id.startswith(str(current_user_arg.id))])


def test_only_eligible_candidates_are_selected():
    result = selector().select_scored_candidates(
        score_list(
            [
                scored_candidate(concept_id=CONCEPT_A, score=0.9),
                scored_candidate(concept_id=CONCEPT_B, score=0.99, eligible=False),
            ]
        ),
        ReviewSelectionRequest(max_candidates=10),
        generated_at=NOW,
    )

    assert [item.concept_id for item in result.selected] == [CONCEPT_A]
    assert result.metadata["excluded_ineligible"] == 1


def test_highest_score_selected_first_with_deterministic_tiebreak():
    result = selector().select_scored_candidates(
        score_list(
            [
                scored_candidate(concept_id=CONCEPT_C, score=0.8, review_mode=ReviewMode.TEXT_TO_MEANING),
                scored_candidate(concept_id=CONCEPT_A, score=0.8, review_mode=ReviewMode.AUDIO_TO_TEXT),
                scored_candidate(concept_id=CONCEPT_B, score=0.9, review_mode=ReviewMode.MEANING_TO_CONCEPT),
            ]
        ),
        ReviewSelectionRequest(max_candidates=3),
        generated_at=NOW,
    )

    assert [item.concept_id for item in result.selected] == [CONCEPT_B, CONCEPT_A, CONCEPT_C]
    assert [item.rank_position for item in result.selected] == [1, 2, 3]


def test_max_candidates_is_respected_and_fewer_than_budget_returns_all():
    items = [
        scored_candidate(concept_id=CONCEPT_A, score=0.9),
        scored_candidate(concept_id=CONCEPT_B, score=0.8),
        scored_candidate(concept_id=CONCEPT_C, score=0.7),
    ]

    limited = selector().select_scored_candidates(score_list(items), ReviewSelectionRequest(max_candidates=2), generated_at=NOW)
    roomy = selector().select_scored_candidates(score_list(items), ReviewSelectionRequest(max_candidates=10), generated_at=NOW)

    assert limited.count == 2
    assert len(limited.selected) == 2
    assert roomy.count == 3


def test_zero_candidates_returns_empty_result():
    result = selector().select_scored_candidates(score_list([]), ReviewSelectionRequest(max_candidates=10), generated_at=NOW)

    assert result.selected == []
    assert result.count == 0
    assert result.metadata["session_creation"] == "not_performed"


def test_no_duplicate_candidates_are_selected():
    candidate = scored_candidate(concept_id=CONCEPT_A, score=0.9)

    result = selector().select_scored_candidates(
        score_list([candidate, candidate]),
        ReviewSelectionRequest(max_candidates=10),
        generated_at=NOW,
    )

    assert result.count == 1
    assert result.metadata["excluded_duplicate_candidate"] == 1


def test_same_concept_selected_at_most_once_with_score_primary():
    result = selector().select_scored_candidates(
        score_list(
            [
                scored_candidate(concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING, score=0.95),
                scored_candidate(concept_id=CONCEPT_A, review_mode=ReviewMode.MEANING_TO_CONCEPT, score=0.90),
                scored_candidate(concept_id=CONCEPT_B, review_mode=ReviewMode.CONCEPT_TO_MEANING, score=0.89),
                scored_candidate(concept_id=CONCEPT_C, review_mode=ReviewMode.MEANING_TO_CONCEPT, score=0.88),
            ]
        ),
        ReviewSelectionRequest(max_candidates=3),
        generated_at=NOW,
    )

    assert [(item.concept_id, item.review_mode) for item in result.selected] == [
        (CONCEPT_A, ReviewMode.CONCEPT_TO_MEANING),
        (CONCEPT_B, ReviewMode.CONCEPT_TO_MEANING),
        (CONCEPT_C, ReviewMode.MEANING_TO_CONCEPT),
    ]
    assert result.metadata["excluded_duplicate_concept"] == 1


def test_review_mode_diversity_does_not_override_score():
    result = selector().select_scored_candidates(
        score_list(
            [
                scored_candidate(concept_id=CONCEPT_A, review_mode=ReviewMode.AUDIO_TO_TEXT, score=0.95),
                scored_candidate(concept_id=CONCEPT_B, review_mode=ReviewMode.AUDIO_TO_TEXT, score=0.93),
                scored_candidate(concept_id=CONCEPT_C, review_mode=ReviewMode.AUDIO_TO_TEXT, score=0.92),
                scored_candidate(concept_id=CONCEPT_D, review_mode=ReviewMode.TEXT_TO_MEANING, score=0.60),
            ]
        ),
        ReviewSelectionRequest(max_candidates=3),
        generated_at=NOW,
    )

    assert [item.concept_id for item in result.selected] == [CONCEPT_A, CONCEPT_B, CONCEPT_C]
    assert result.metadata["review_mode_policy"] == "no_hard_limit_v1"


def test_selection_is_deterministic_even_when_input_order_changes():
    first_input = [
        scored_candidate(concept_id=CONCEPT_C, score=0.8),
        scored_candidate(concept_id=CONCEPT_A, score=0.8),
        scored_candidate(concept_id=CONCEPT_B, score=0.8),
    ]
    second_input = list(reversed(first_input))

    first = selector().select_scored_candidates(score_list(first_input), ReviewSelectionRequest(max_candidates=3), generated_at=NOW)
    second = selector().select_scored_candidates(score_list(second_input), ReviewSelectionRequest(max_candidates=3), generated_at=NOW)
    third = selector().select_scored_candidates(score_list(second_input), ReviewSelectionRequest(max_candidates=3), generated_at=NOW)

    assert first == second == third


def test_score_is_preserved_and_not_rewritten_by_selection():
    result = selector().select_scored_candidates(
        score_list([scored_candidate(concept_id=CONCEPT_A, score=0.91)]),
        ReviewSelectionRequest(max_candidates=1),
        generated_at=NOW,
    )

    assert result.selected[0].score == 0.91
    assert "adjustment" not in result.selected[0].model_dump_json()


@pytest.mark.parametrize(
    ("status", "state_concept"),
    [
        (ReviewCandidateStatus.NEW, CONCEPT_A),
        (ReviewCandidateStatus.DUE, CONCEPT_B),
        (ReviewCandidateStatus.OVERDUE, CONCEPT_C),
    ],
)
def test_new_due_and_overdue_candidates_can_be_selected(status, state_concept):
    result = selector().select_scored_candidates(
        score_list([scored_candidate(concept_id=state_concept, status=status, score=0.9)]),
        ReviewSelectionRequest(max_candidates=1),
        generated_at=NOW,
    )

    assert result.count == 1
    assert result.selected[0].candidate_status == status


def test_selection_request_budget_validation():
    with pytest.raises(ValidationError):
        ReviewSelectionRequest(max_candidates=0)
    with pytest.raises(ValidationError):
        ReviewSelectionRequest(max_candidates=-1)
    with pytest.raises(ValidationError):
        ReviewSelectionRequest(max_candidates=REVIEW_SELECTION_MAX_CANDIDATES + 1)

    assert ReviewSelectionRequest(max_candidates=REVIEW_SELECTION_MAX_CANDIDATES).max_candidates == REVIEW_SELECTION_MAX_CANDIDATES


def test_request_rejects_client_score_mastery_language_and_candidate_inputs():
    with pytest.raises(ValidationError):
        ReviewSelectionRequest(
            max_candidates=3,
            user_id=USER_B,
            concept_id=CONCEPT_A,
            score=1,
            mastery=0,
            skill_gap=0,
            language_code="fr",
        )


def test_select_for_user_uses_current_user_and_server_generated_scored_candidates():
    scoring = FakeScoring(
        [
            scored_candidate(user_id=USER_A, concept_id=CONCEPT_A, score=0.9),
            scored_candidate(user_id=USER_B, concept_id=CONCEPT_B, score=0.99),
        ]
    )
    service = ReviewSelectionService(scoring=scoring, now=NOW)

    result = service.select_for_user(current_user(USER_A), ReviewSelectionRequest(max_candidates=10))

    assert [item.concept_id for item in result.selected] == [CONCEPT_A]
    assert scoring.calls[0][0] == USER_A
    assert scoring.calls[0][2] == 200


def test_no_write_fsrs_session_activity_planner_or_legacy_dependencies():
    source = Path("app/domain/services/review_selection.py").read_text()

    for forbidden in [
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
        "OpenAI",
        "LLM",
        "ActivityGenerator",
        "LearningSession",
        "SessionActivity",
        "Attempt",
        "Assessment",
        "ReviewScheduler",
        "FSRSAdapter",
        "review_card",
        "PlannerService",
        "PlannerCandidate",
        "LearningObjectRepository",
        "LearnerRelevanceService",
        "flashcards",
        "saved_words",
        "public.",
        "neo4j",
        "mobile",
        "random",
        "shuffle",
    ]:
        assert forbidden not in source


class AuthVerifier:
    def __init__(self, user_id=USER_A):
        self.user_id = user_id

    def verify(self, token: str):
        return current_user(self.user_id)


class FakeEndpointSelectionService:
    def __init__(self):
        self.received_user_id = None
        self.received_request = None

    def select_for_user(self, current_user_arg, request):
        self.received_user_id = current_user_arg.id
        self.received_request = request
        return ReviewSelectionResult(
            selected=[],
            count=0,
            max_candidates=request.max_candidates,
            generated_at=NOW,
            selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
            metadata={"selection_persistence": "ephemeral"},
        )


def test_selection_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get("/api/v1/v3/learner/me/review-candidates/selection")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_selection_endpoint_uses_jwt_identity_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointSelectionService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_selection_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/selection?max_candidates=3&user_id={USER_B}&score=1&language_code=fr&concept_id={uuid4()}",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert response.json()["max_candidates"] == 3
    assert fake.received_user_id == USER_A
    assert fake.received_request == ReviewSelectionRequest(max_candidates=3)
    app.dependency_overrides.clear()


def test_selection_endpoint_rejects_unbounded_budget():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_selection_service] = lambda: FakeEndpointSelectionService()
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/selection?max_candidates={REVIEW_SELECTION_MAX_CANDIDATES + 1}",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422
    app.dependency_overrides.clear()

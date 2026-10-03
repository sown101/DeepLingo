from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_scoring_service
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType
from app.domain.models.learner import ConceptMastery, LearnerSkillState, MasteryState, SkillType
from app.domain.models.review import (
    FSRSState,
    ReviewCandidate,
    ReviewCandidateStatus,
    ReviewMode,
    ReviewScoreFactor,
    ReviewScoreFactorName,
    initial_review_state,
)
from app.domain.services.review_candidates import ReviewCandidateService
from app.domain.services.review_eligibility import ReviewEligibilityService
from app.domain.services.review_scoring import (
    REVIEW_OVERDUE_NORMALIZATION_SECONDS,
    REVIEW_SCORING_POLICY_VERSION,
    ReviewScoringError,
    ReviewScoringService,
)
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
        return [row for row in self.rows if row.user_id == user_id and row.due_at <= due_at][:limit]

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
        raise AssertionError("ReviewScoringService must not mutate ReviewState")

    def create_initial_for_user(self, *_args, **_kwargs):
        self.inserts += 1
        raise AssertionError("ReviewScoringService must not create ReviewState")


class FakeConcepts:
    def __init__(self, *, missing=False, language_code="en", concept_type=ConceptType.VOCABULARY):
        self.missing = missing
        self.language_code = language_code
        self.concept_type = concept_type
        self.upserts = 0

    def get_by_id(self, concept_id):
        if self.missing:
            return None
        return Concept(
            id=concept_id,
            language_code=self.language_code,
            type=self.concept_type,
            canonical_text="defer",
            normalized_text="defer",
            sense_key="to postpone an action",
        )

    def upsert_by_normalized(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewScoringService must not mutate Concept")


class FakeMastery:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.upserts = 0

    def get_for_user(self, *, user_id, concept_id):
        return self.rows.get((user_id, concept_id))

    def upsert_for_user(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewScoringService must not mutate ConceptMastery")


class FakeSkillStates:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.upserts = 0

    def get_for_user(self, *, user_id, language_code, skill):
        return self.rows.get((user_id, language_code, skill))

    def upsert_initial(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewScoringService must not create LearnerSkillState")

    def upsert_state(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewScoringService must not mutate LearnerSkillState")


def mastery(*, user_id=USER_A, concept_id=CONCEPT_A, recognition=0.25, comprehension=0.5, listening=0.4, recall=0.7, production=0.2):
    return ConceptMastery(
        user_id=user_id,
        concept_id=concept_id,
        recognition=recognition,
        comprehension=comprehension,
        listening=listening,
        recall=recall,
        production=production,
        speaking=0,
        pronunciation=0,
        overall=0.4,
        confidence=0.8,
        state=MasteryState.FAMILIAR,
        sample_count=3,
    )


def skill_state(*, user_id=USER_A, language_code="en", skill=SkillType.VOCABULARY, score=0.4):
    return LearnerSkillState(
        user_id=user_id,
        language_code=language_code,
        skill=skill,
        score=score,
        confidence=0.8,
        sample_count=3,
    )


def make_service(rows=None, *, concepts=None, mastery_repo=None, skill_repo=None, now=NOW):
    states = FakeReviewStates(rows)
    candidate_service = ReviewCandidateService(
        review_states=states,
        concepts=concepts or FakeConcepts(),
        now=now,
    )
    eligibility = ReviewEligibilityService(candidates=candidate_service, now=now)
    service = ReviewScoringService(
        eligibility=eligibility,
        concept_mastery=mastery_repo or FakeMastery(),
        learner_skill_states=skill_repo or FakeSkillStates(),
        now=now,
    )
    return service, states, candidate_service.concepts, service.concept_mastery, service.learner_skill_states


def test_eligible_candidate_is_scored_from_trusted_mastery_skill_and_overdue_signal():
    row = review_state(due_at=NOW - timedelta(days=1))
    service, _, _, _, _ = make_service(
        [row],
        mastery_repo=FakeMastery({(USER_A, CONCEPT_A): mastery(recognition=0.25)}),
        skill_repo=FakeSkillStates({(USER_A, "en", "vocabulary"): skill_state(score=0.4)}),
    )

    result = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert result.eligible is True
    assert result.score == 0.556
    assert result.factors.mastery_gap.value == 0.75
    assert result.factors.skill_gap.value == 0.6
    assert result.factors.overdue_signal.value == round(86400 / (86400 + REVIEW_OVERDUE_NORMALIZATION_SECONDS), 3)
    assert result.factors.relevance.value is None
    assert result.scoring_policy_version == REVIEW_SCORING_POLICY_VERSION


def test_missing_factors_are_unavailable_and_weights_are_renormalized():
    service, _, _, _, _ = make_service([review_state()])

    result = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert result.score == 0
    assert result.factors.mastery_gap.status == "unavailable"
    assert result.factors.skill_gap.status == "unavailable"
    assert result.factors.overdue_signal.status == "available"
    assert result.factors.overdue_signal.effective_weight == 1
    assert result.factors.relevance.reason is not None
    assert "LearnerRelevance" in result.factors.relevance.source


def test_due_and_new_candidates_have_no_artificial_overdue_urgency():
    service, _, _, _, _ = make_service(
        [
            review_state(state=FSRSState.NEW, reps=0),
            review_state(concept_id=CONCEPT_B, state_id=STATE_B, due_at=NOW),
        ]
    )

    result = service.score_collection(current_user())

    assert [item.factors.overdue_signal.value for item in result.items] == [0, 0]
    assert all(item.score == 0 for item in result.items)


def test_review_mode_maps_to_correct_mastery_and_skill_dimensions():
    service, _, _, _, _ = make_service(
        [review_state(review_mode=ReviewMode.AUDIO_TO_TEXT)],
        mastery_repo=FakeMastery({(USER_A, CONCEPT_A): mastery(listening=0.3)}),
        skill_repo=FakeSkillStates({(USER_A, "en", "listening"): skill_state(skill=SkillType.LISTENING, score=0.2)}),
    )

    result = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.AUDIO_TO_TEXT)

    assert result.factors.mastery_gap.source == "ConceptMastery.listening"
    assert result.factors.mastery_gap.value == 0.7
    assert result.factors.skill_gap.source == "LearnerSkillState.listening"
    assert result.factors.skill_gap.value == 0.8


def test_production_skill_gap_is_available_only_for_grammar_concepts():
    service, _, _, _, _ = make_service(
        [review_state(review_mode=ReviewMode.PRODUCTION_PROMPT)],
        concepts=FakeConcepts(concept_type=ConceptType.EXPRESSION),
        mastery_repo=FakeMastery({(USER_A, CONCEPT_A): mastery(production=0.4)}),
        skill_repo=FakeSkillStates({(USER_A, "en", "grammar"): skill_state(skill=SkillType.GRAMMAR, score=0.1)}),
    )

    result = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.PRODUCTION_PROMPT)

    assert result.factors.mastery_gap.value == 0.6
    assert result.factors.skill_gap.status == "unavailable"


def test_ineligible_candidate_is_not_scored_as_zero():
    service, _, _, _, _ = make_service([review_state(review_mode=ReviewMode.SHADOWING_PROMPT)])

    result = service.score_review_state(current_user(), review_state(review_mode=ReviewMode.SHADOWING_PROMPT))

    assert result.eligible is False
    assert result.score is None
    assert result.factors is None
    assert result.metadata["scoring"] == "not_applied"


def test_cross_user_scoring_returns_safe_not_found():
    service, _, _, _, _ = make_service([review_state(user_id=USER_B, state_id=STATE_B)])

    with pytest.raises(ReviewScoringError, match="not found"):
        service.score_for_identity(current_user(USER_A), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)


def test_client_candidate_cannot_override_user_language_or_score_inputs():
    service, _, _, _, _ = make_service(
        [],
        mastery_repo=FakeMastery({(USER_A, CONCEPT_A): mastery(recognition=0.9)}),
        skill_repo=FakeSkillStates({(USER_A, "en", "vocabulary"): skill_state(score=0.9)}),
    )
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

    result = service.score_candidate(current_user(), candidate)
    forged_owner = candidate.model_copy(update={"candidate_id": f"{USER_B}:{CONCEPT_A}:concept_to_meaning"})

    assert result.factors.skill_gap.status == "available"
    assert result.factors.skill_gap.value == 0.1
    assert "client-forged" not in result.model_dump_json()
    with pytest.raises(ReviewScoringError, match="not found"):
        service.score_candidate(current_user(USER_A), forged_owner)


def test_scoring_is_deterministic_and_does_not_mutate_learner_state():
    service, states, concepts, mastery_repo, skill_repo = make_service(
        [review_state(due_at=NOW - timedelta(seconds=1))],
        mastery_repo=FakeMastery({(USER_A, CONCEPT_A): mastery(recognition=0.5)}),
        skill_repo=FakeSkillStates({(USER_A, "en", "vocabulary"): skill_state(score=0.5)}),
    )

    first = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    second = service.score_for_identity(current_user(), concept_id=CONCEPT_A, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert first == second
    assert states.updates == states.inserts == 0
    assert concepts.upserts == 0
    assert mastery_repo.upserts == 0
    assert skill_repo.upserts == 0


def test_factor_validation_rejects_out_of_range_and_unavailable_values():
    with pytest.raises(ValidationError):
        ReviewScoreFactor(
            name=ReviewScoreFactorName.MASTERY_GAP,
            value=1.1,
            configured_weight=0.3,
            status="available",
            source="test",
        )
    with pytest.raises(ValidationError):
        ReviewScoreFactor(
            name=ReviewScoreFactorName.SKILL_GAP,
            value=0.2,
            configured_weight=0.15,
            status="unavailable",
            source="test",
        )


def test_no_db_writes_llm_sessions_fsrs_or_planner_dependencies():
    source = Path("app/domain/services/review_scoring.py").read_text()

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
        "public.",
        "neo4j",
        "mobile",
    ]:
        assert forbidden not in source


class AuthVerifier:
    def __init__(self, user_id=USER_A):
        self.user_id = user_id

    def verify(self, token: str):
        return current_user(self.user_id)


class FakeEndpointScoringService:
    def __init__(self):
        self.service, _, _, _, _ = make_service([review_state()])
        self.received_user_id = None

    def score_collection(self, current_user_arg, *, limit=50):
        self.received_user_id = current_user_arg.id
        return self.service.score_collection(current_user_arg, limit=limit)

    def score_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.received_user_id = current_user_arg.id
        return self.service.score_for_identity(
            current_user_arg,
            concept_id=concept_id,
            review_mode=review_mode,
        )


def test_scoring_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get("/api/v1/v3/learner/me/review-candidates/scoring")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_scoring_endpoint_uses_jwt_identity_and_ignores_client_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointScoringService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_scoring_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/scoring?user_id={USER_B}&score=1&language_code=fr&mastery_gap=0",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["items"][0]["candidate_id"] == f"{USER_A}:{CONCEPT_A}:concept_to_meaning"
    assert "language_code" not in body["items"][0]
    assert fake.received_user_id == USER_A
    app.dependency_overrides.clear()


def test_single_scoring_endpoint_returns_safe_404_for_missing_or_cross_user_candidate():
    app.dependency_overrides.clear()
    fake = FakeEndpointScoringService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_scoring_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/{uuid4()}/concept_to_meaning/scoring",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 404
    app.dependency_overrides.clear()

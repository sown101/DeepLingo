from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_activity_mapper
from app.domain.models.audio import AudioContext, AudioContextAvailability, AudioContextKind
from app.domain.models.auth import CurrentUser
from app.domain.models.learner import ActivityType, LearningSession, SessionActivity
from app.domain.models.knowledge import LearningObject
from app.domain.models.review import (
    REVIEW_SELECTION_MAX_CANDIDATES,
    ReviewActivityPlan,
    ReviewActivityPlanReason,
    ReviewActivityPlanStatus,
    ReviewContext,
    ReviewContextResolutionReason,
    ReviewContextResolutionResult,
    ReviewContextResolutionStatus,
    ReviewMode,
    SelectedReviewCandidate,
)
from app.domain.services.review_activity_mapping import (
    REVIEW_ACTIVITY_MAPPING_POLICY,
    REVIEW_ACTIVITY_MAPPING_POLICY_VERSION,
    ReviewActivityMapper,
    ReviewActivityMappingError,
)
from app.domain.services.review_selection import REVIEW_SELECTION_POLICY_VERSION
from app.domain.models.review import ReviewCandidateStatus
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_ID = UUID("33333333-3333-3333-3333-333333333333")
LO_ID = UUID("44444444-4444-4444-4444-444444444444")
SEGMENT_ID = UUID("55555555-5555-5555-5555-555555555555")
NOW = datetime(2026, 9, 6, 8, 0, 0, tzinfo=UTC)


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def selected_candidate(*, user_id=USER_A, concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING):
    return SelectedReviewCandidate(
        candidate_id=f"{user_id}:{concept_id}:{review_mode.value}",
        concept_id=concept_id,
        review_mode=review_mode,
        review_state_id=uuid4(),
        candidate_status=ReviewCandidateStatus.DUE,
        score=0.91,
        rank_position=1,
        selection_position=1,
        selection_reason="test",
        scoring_policy_version="review-scoring-v1",
        selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
    )


VIDEO_ID = UUID("66666666-6666-6666-6666-666666666666")


def audio_context():
    return AudioContext(
        kind=AudioContextKind.SOURCE_MEDIA_WINDOW,
        provider="youtube",
        video_id=VIDEO_ID,
        external_video_id="yt-123",
        transcript_segment_id=SEGMENT_ID,
        start_ms=1000,
        end_ms=3000,
        availability=AudioContextAvailability.AVAILABLE,
    )


def review_context(*, concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING, learning_object_id=LO_ID, with_audio=False):
    return ReviewContext(
        concept_id=concept_id,
        review_mode=review_mode,
        learning_object_id=learning_object_id,
        transcript_segment_id=SEGMENT_ID,
        source_text="I kept putting it off.",
        language_code="en",
        translation="I kept putting it off.",
        romanizations=[],
        evidence_text="I kept putting it off.",
        previous_context="I had homework.",
        next_context="Then I rushed.",
        start_ms=1000,
        end_ms=3000,
        audio_context=audio_context() if with_audio else None,
        metadata={"resolution_version": "review-context-resolution-v1"},
    )


def resolved_context_result(selected=None, context=None):
    selected = selected or selected_candidate()
    return ReviewContextResolutionResult(
        status=ReviewContextResolutionStatus.RESOLVED,
        context=context or review_context(review_mode=selected.review_mode, concept_id=selected.concept_id),
        selected_candidate=selected,
        generated_at=NOW,
        metadata={"round": "5G-10E-1"},
    )


def unresolved_context_result(selected=None):
    return ReviewContextResolutionResult(
        status=ReviewContextResolutionStatus.UNAVAILABLE,
        context=None,
        selected_candidate=selected,
        reason=ReviewContextResolutionReason.MISSING_SOURCE_TEXT,
        generated_at=NOW,
        metadata={"round": "5G-10E-1"},
    )


class FakeContextResolver:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def resolve_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.calls.append((current_user_arg.id, concept_id, review_mode))
        return self.result


def mapper_with(result):
    resolver = FakeContextResolver(result)
    return ReviewActivityMapper(context_resolver=resolver), resolver


def test_complete_review_mode_mapping_matrix_is_explicit():
    assert set(REVIEW_ACTIVITY_MAPPING_POLICY) == set(ReviewMode)

    expected = {
        ReviewMode.CONCEPT_TO_MEANING: (ReviewActivityPlanStatus.SUPPORTED, ActivityType.MCQ, None),
        ReviewMode.MEANING_TO_CONCEPT: (ReviewActivityPlanStatus.SUPPORTED, ActivityType.CLOZE, None),
        ReviewMode.AUDIO_TO_TEXT: (ReviewActivityPlanStatus.SUPPORTED, ActivityType.DICTATION, None),
        ReviewMode.TEXT_TO_MEANING: (
            ReviewActivityPlanStatus.SUPPORTED,
            ActivityType.TRANSLATION,
            None,
        ),
        ReviewMode.PRODUCTION_PROMPT: (
            ReviewActivityPlanStatus.SUPPORTED,
            ActivityType.SENTENCE_BUILD,
            None,
        ),
        ReviewMode.SHADOWING_PROMPT: (
            ReviewActivityPlanStatus.UNSUPPORTED,
            ActivityType.SHADOWING,
            ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE,
        ),
    }

    for mode, (status, activity_type, reason) in expected.items():
        selected = selected_candidate(review_mode=mode)
        context = review_context(review_mode=mode, with_audio=mode == ReviewMode.AUDIO_TO_TEXT)
        mapper, _ = mapper_with(resolved_context_result(selected, context))

        plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

        assert plan.status == status
        assert plan.activity_type == activity_type
        assert plan.reason == reason
        assert plan.mapping_policy_version == REVIEW_ACTIVITY_MAPPING_POLICY_VERSION


def test_supported_review_modes_map_to_expected_assessable_activity_types():
    cases = [
        (ReviewMode.CONCEPT_TO_MEANING, ActivityType.MCQ, "deterministic_mcq", "recognition"),
        (ReviewMode.MEANING_TO_CONCEPT, ActivityType.CLOZE, "deterministic_cloze", "recall"),
        (ReviewMode.AUDIO_TO_TEXT, ActivityType.DICTATION, "deterministic_dictation", "listening"),
        (ReviewMode.TEXT_TO_MEANING, ActivityType.TRANSLATION, "semantic_translation", "semantic_comprehension"),
        (ReviewMode.PRODUCTION_PROMPT, ActivityType.SENTENCE_BUILD, "semantic_sentence_build", "semantic_production"),
    ]

    for mode, activity_type, assessment, evidence in cases:
        selected = selected_candidate(review_mode=mode)
        context = review_context(review_mode=mode, with_audio=mode == ReviewMode.AUDIO_TO_TEXT)
        mapper, _ = mapper_with(resolved_context_result(selected, context))

        plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

        assert plan.status == ReviewActivityPlanStatus.SUPPORTED
        assert plan.activity_type == activity_type
        assert plan.assessment_capability == assessment
        assert plan.evidence_capability == evidence
        assert plan.review_scheduling_compatible is True
        assert plan.required_context["concept"] is True
        assert plan.required_context["learning_object"] is True
        assert plan.required_context["source_text"] is True


def test_missing_context_returns_unresolved():
    selected = selected_candidate(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    mapper, _ = mapper_with(unresolved_context_result(selected))

    plan = mapper.plan(current_user(), selected, unresolved_context_result(selected))

    assert plan.status == ReviewActivityPlanStatus.UNRESOLVED
    assert plan.reason == ReviewActivityPlanReason.CONTEXT_UNRESOLVED
    assert plan.activity_type == ActivityType.MCQ


def test_audio_mode_without_audio_fails_closed_without_downgrade():
    selected = selected_candidate(review_mode=ReviewMode.AUDIO_TO_TEXT)
    context = review_context(review_mode=ReviewMode.AUDIO_TO_TEXT)
    mapper, _ = mapper_with(resolved_context_result(selected, context))

    plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert plan.status == ReviewActivityPlanStatus.UNRESOLVED
    assert plan.activity_type == ActivityType.DICTATION
    assert plan.reason == ReviewActivityPlanReason.MISSING_AUDIO
    assert plan.activity_type != ActivityType.MCQ


def test_audio_mode_with_trusted_audio_is_supported_dictation():
    selected = selected_candidate(review_mode=ReviewMode.AUDIO_TO_TEXT)
    context = review_context(review_mode=ReviewMode.AUDIO_TO_TEXT, with_audio=True)
    mapper, _ = mapper_with(resolved_context_result(selected, context))

    plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert plan.status == ReviewActivityPlanStatus.SUPPORTED
    assert plan.activity_type == ActivityType.DICTATION
    assert plan.required_context["audio"] is True
    assert plan.evidence_capability == "listening"


def test_production_mode_maps_to_executable_sentence_build():
    selected = selected_candidate(review_mode=ReviewMode.PRODUCTION_PROMPT)
    context = review_context(review_mode=ReviewMode.PRODUCTION_PROMPT)
    mapper, _ = mapper_with(resolved_context_result(selected, context))

    plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert plan.status == ReviewActivityPlanStatus.SUPPORTED
    assert plan.activity_type == ActivityType.SENTENCE_BUILD
    assert plan.reason is None
    assert plan.required_context["production_context"] is True


def test_candidate_and_context_must_match():
    selected = selected_candidate(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    mapper, _ = mapper_with(resolved_context_result(selected))

    wrong_concept = mapper.plan(
        current_user(),
        selected,
        resolved_context_result(selected, review_context(concept_id=uuid4(), review_mode=ReviewMode.CONCEPT_TO_MEANING)),
    )
    wrong_mode = mapper.plan(
        current_user(),
        selected,
        resolved_context_result(selected, review_context(review_mode=ReviewMode.MEANING_TO_CONCEPT)),
    )

    assert wrong_concept.status == ReviewActivityPlanStatus.UNRESOLVED
    assert wrong_mode.status == ReviewActivityPlanStatus.UNRESOLVED
    assert wrong_concept.reason == ReviewActivityPlanReason.INCOMPATIBLE_CONTEXT
    assert wrong_mode.reason == ReviewActivityPlanReason.INCOMPATIBLE_CONTEXT


def test_learning_object_reference_matches_context_without_reselection():
    selected = selected_candidate(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    learning_object_id = uuid4()
    context = review_context(review_mode=ReviewMode.CONCEPT_TO_MEANING, learning_object_id=learning_object_id)
    mapper, _ = mapper_with(resolved_context_result(selected, context))

    plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert plan.learning_object_id == learning_object_id
    assert plan.transcript_segment_id == SEGMENT_ID
    assert plan.metadata["activity_generation"] == "not_performed"


def test_mapping_is_deterministic():
    selected = selected_candidate(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    context = review_context(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    mapper, _ = mapper_with(resolved_context_result(selected, context))

    first = mapper.plan(current_user(), selected, resolved_context_result(selected, context))
    second = mapper.plan(current_user(), selected, resolved_context_result(selected, context))
    third = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert first == second == third


def test_cross_user_selected_candidate_returns_safe_error():
    selected = selected_candidate(user_id=USER_B, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    mapper, _ = mapper_with(resolved_context_result(selected, review_context(review_mode=ReviewMode.CONCEPT_TO_MEANING)))

    try:
        mapper.plan(current_user(USER_A), selected, resolved_context_result(selected))
        assert False, "expected ReviewActivityMappingError"
    except ReviewActivityMappingError as exc:
        assert "not found" in str(exc)


def test_domain_models_remain_separate():
    selected = selected_candidate()
    context = review_context()
    mapper, _ = mapper_with(resolved_context_result(selected, context))
    plan = mapper.plan(current_user(), selected, resolved_context_result(selected, context))

    assert isinstance(plan, ReviewActivityPlan)
    assert not isinstance(plan, SelectedReviewCandidate)
    assert not isinstance(plan, ReviewContext)
    assert not isinstance(plan, LearningObject)
    assert not isinstance(plan, SessionActivity)
    assert not isinstance(plan, LearningSession)


def test_no_generation_llm_persistence_assessment_or_review_mutation_dependencies():
    source = Path("app/domain/services/review_activity_mapping.py").read_text()

    for forbidden in [
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
        "ActivityGenerator",
        "DeterministicActivityGenerator",
        "AIActivityGenerator",
        "CompositeActivityGenerator",
        "LLMProvider",
        "OpenAI",
        "LearningSessionRepository",
        "SessionActivityRepository",
        "AttemptRepository",
        "AssessmentRepository",
        "ConceptMasteryRepository",
        "LearnerSkillStateRepository",
        "ReviewStateRepository",
        "ReviewEventRepository",
        "ReviewScheduler",
        "FSRSAdapter",
        "MasteryUpdater",
        "SkillAggregator",
        "PlannerService",
        "review_card",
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


class FakeEndpointMapper:
    def __init__(self):
        self.received_user_id = None
        self.received_concept_id = None
        self.received_review_mode = None

    def plan_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.received_user_id = current_user_arg.id
        self.received_concept_id = concept_id
        self.received_review_mode = review_mode
        return ReviewActivityPlan(
            status=ReviewActivityPlanStatus.UNSUPPORTED,
            review_mode=review_mode,
            activity_type=ActivityType.TRANSLATION,
            concept_id=None,
            learning_object_id=None,
            required_context={},
            reason=ReviewActivityPlanReason.UNSUPPORTED_GENERATION_CAPABILITY,
            mapping_policy_version=REVIEW_ACTIVITY_MAPPING_POLICY_VERSION,
            generation_capability="unsupported",
            assessment_capability="semantic_translation",
            evidence_capability="semantic_comprehension",
            review_scheduling_compatible=False,
        )


def test_activity_plan_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/concept_to_meaning/activity-plan")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_client_cannot_override_activity_plan_authority_fields():
    app.dependency_overrides.clear()
    fake = FakeEndpointMapper()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_activity_mapper] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/concept_to_meaning/activity-plan"
        f"?user_id={USER_B}&activity_type=dictation&review_mode=audio_to_text&concept_id={uuid4()}"
        f"&learning_object_id={uuid4()}&transcript_segment_id={uuid4()}&source_text=hacked"
        "&translation=hacked&romanization=hacked&language_code=fr&expected_response=hacked"
        f"&max_candidates={REVIEW_SELECTION_MAX_CANDIDATES}",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.received_user_id == USER_A
    assert fake.received_concept_id == CONCEPT_ID
    assert fake.received_review_mode == ReviewMode.CONCEPT_TO_MEANING
    app.dependency_overrides.clear()

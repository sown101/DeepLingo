from uuid import UUID

import pytest

from tests.assessment.answer_fakes import ACTIVITY_ID, CONCEPT_ID, LEARNING_OBJECT_ID, SESSION_A, USER_A

from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Attempt
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.review.domain.models import (
    NoReviewUpdateReason,
    ReviewGrade,
    ReviewMode,
    ReviewState,
    ReviewUpdateContext,
    ReviewUpdateStatus,
    initial_review_state,
)
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.review.domain.update_policy import ReviewUpdatePolicy


ATTEMPT_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
REVIEW_STATE_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


def activity(activity_type: ActivityType, *, expected=None) -> SessionActivity:
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=SESSION_A,
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=activity_type,
        position=1,
        prompt_payload={"activity_kind": activity_type.value},
        expected_response_payload=expected or {"correct_option": "delay"},
        status="active",
    )


def attempt(response=None) -> Attempt:
    return Attempt(
        id=ATTEMPT_ID,
        activity_id=ACTIVITY_ID,
        user_id=USER_A,
        response_payload=response or {"selected_option": "delay"},
    )


def context(
    activity_type: ActivityType,
    *,
    score=1,
    concept_id=CONCEPT_ID,
    learning_session=None,
) -> ReviewUpdateContext:
    return ReviewUpdateContext(
        current_user_id=USER_A,
        activity=activity(activity_type),
        attempt=attempt(),
        learning_session=learning_session,
        score=score,
        concept_id=concept_id,
        learning_object_id=LEARNING_OBJECT_ID,
    )


def learning_session(*, session_type="review", goal=None) -> LearningSession:
    return LearningSession(
        id=SESSION_A,
        user_id=USER_A,
        language_code="en",
        type=session_type,
        goal={} if goal is None else goal,
    )


@pytest.mark.parametrize(
    ("activity_type", "expected_status", "expected_reason"),
    [
        (ActivityType.WATCH, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.EXPOSURE_ONLY),
        (ActivityType.NOTICE, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.EXPOSURE_ONLY),
        (ActivityType.MCQ, ReviewUpdateStatus.UPDATE, None),
        (ActivityType.CLOZE, ReviewUpdateStatus.UPDATE, None),
        (ActivityType.DICTATION, ReviewUpdateStatus.UPDATE, None),
        (ActivityType.RECALL, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.TRANSLATION, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.SENTENCE_BUILD, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.SPEAKING, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.SHADOWING, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.ROLEPLAY, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
        (ActivityType.REVIEW, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.UNSUPPORTED_ACTIVITY),
    ],
)
def test_policy_activity_eligibility_matrix(activity_type, expected_status, expected_reason):
    decision = ReviewUpdatePolicy().decide(context(activity_type))

    assert decision.status == expected_status
    assert decision.reason == expected_reason


@pytest.mark.parametrize(
    ("activity_type", "review_mode"),
    [
        (ActivityType.MCQ, ReviewMode.CONCEPT_TO_MEANING),
        (ActivityType.CLOZE, ReviewMode.MEANING_TO_CONCEPT),
        (ActivityType.DICTATION, ReviewMode.AUDIO_TO_TEXT),
    ],
)
@pytest.mark.parametrize(("score", "grade"), [(1, ReviewGrade.GOOD), (0, ReviewGrade.AGAIN)])
def test_deterministic_binary_grade_mapping(activity_type, review_mode, score, grade):
    decision = ReviewUpdatePolicy().decide(context(activity_type, score=score))

    assert decision.status == ReviewUpdateStatus.UPDATE
    assert decision.grade == grade
    assert decision.review_mode == review_mode
    assert decision.concept_id == CONCEPT_ID
    assert decision.user_id == USER_A


def test_review_origin_uses_explicit_review_mode_provenance():
    session = learning_session(goal={"origin": "review", "review_mode": "concept_to_meaning"})

    decision = ReviewUpdatePolicy().decide(
        context(ActivityType.MCQ, score=1, learning_session=session)
    )

    assert decision.status == ReviewUpdateStatus.UPDATE
    assert decision.review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert "explicit_review_provenance" in decision.provenance


@pytest.mark.parametrize("goal", [{"origin": "review"}, {"origin": "review", "review_mode": "broken"}, {}])
def test_review_origin_missing_or_malformed_review_mode_fails_closed(goal):
    session = learning_session(session_type="review", goal=goal)

    decision = ReviewUpdatePolicy().decide(
        context(ActivityType.MCQ, score=1, learning_session=session)
    )

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == NoReviewUpdateReason.INVALID_REVIEW_MODE
    assert decision.review_mode is None
    assert decision.grade is None
    assert "invalid_review_provenance" in decision.provenance


def test_review_origin_inconsistent_activity_type_and_review_mode_does_not_fallback():
    session = learning_session(goal={"origin": "review", "review_mode": "meaning_to_concept"})

    decision = ReviewUpdatePolicy().decide(
        context(ActivityType.MCQ, score=1, learning_session=session)
    )

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == NoReviewUpdateReason.INVALID_REVIEW_MODE
    assert decision.review_mode is None
    assert "inconsistent_review_provenance" in decision.provenance


def test_ordinary_activity_type_fallback_still_updates_non_review_activity():
    session = learning_session(session_type="practice", goal={"origin": "planner"})

    decision = ReviewUpdatePolicy().decide(
        context(ActivityType.MCQ, score=1, learning_session=session)
    )

    assert decision.status == ReviewUpdateStatus.UPDATE
    assert decision.review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert "activity_type_fallback" in decision.provenance


@pytest.mark.parametrize("score", [0.25, 0.5, 0.75])
def test_non_binary_deterministic_score_does_not_invent_grade(score):
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=score))

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == NoReviewUpdateReason.INSUFFICIENT_MAPPING


def test_missing_score_or_concept_does_not_update():
    no_score = context(ActivityType.MCQ, score=None)
    no_concept = context(ActivityType.MCQ, concept_id=None)

    assert ReviewUpdatePolicy().decide(no_score).reason == NoReviewUpdateReason.MISSING_SCORE
    assert ReviewUpdatePolicy().decide(no_concept).reason == NoReviewUpdateReason.MISSING_CONCEPT


def review_state(review_mode=ReviewMode.CONCEPT_TO_MEANING) -> ReviewState:
    return initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID, review_mode=review_mode).model_copy(
        update={"id": REVIEW_STATE_ID}
    )


def test_fsrs_adapter_is_the_only_direct_fsrs_boundary_for_review_scheduler():
    adapter = FSRSAdapter()
    state = review_state()

    transition = adapter.apply(review_state=state, grade=ReviewGrade.GOOD)

    assert transition.previous_state.reps == 0
    assert transition.review_state.reps == 1
    assert transition.reviewed_at.tzinfo is not None
    scheduler_source = open("app/modules/review/application/scheduler.py", encoding="utf-8").read()
    adapter_source = open("app/modules/review/infrastructure/fsrs_adapter.py", encoding="utf-8").read()
    assert "from fsrs import" not in scheduler_source
    assert "from fsrs import" in adapter_source


def test_policy_has_zero_persistence_writes_and_no_mastery_mutation_path():
    source = open("app/modules/review/domain/update_policy.py", encoding="utf-8").read()

    for forbidden in [
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
        "ReviewStateRepository",
        "ReviewEventRepository",
        "ConceptMasteryRepository",
        "LearnerSkillStateRepository",
        "MasteryUpdater",
        "SkillAggregator",
        "Scheduler(",
    ]:
        assert forbidden not in source


def test_no_python_path_writes_review_state_or_events_outside_the_atomic_application():
    """FSRS moves are committed only by the assessment application RPC (state, event and marker together)."""
    from pathlib import Path
    writers = [str(path) for path in Path("app").rglob("*.py") if "update_scheduling_state" in path.read_text(encoding="utf-8")]
    assert writers == []
    for repository in ("review_events.py", "review_states.py"):
        source = Path("app/modules/review/infrastructure", repository).read_text(encoding="utf-8")
        assert ".insert(" not in source and ".update(" not in source, repository
    scheduler_source = open("app/modules/review/application/scheduler.py", encoding="utf-8").read()
    adapter_source = open("app/modules/review/infrastructure/fsrs_adapter.py", encoding="utf-8").read()
    assert "ConceptMasteryRepository" not in scheduler_source
    assert "LearnerSkillStateRepository" not in scheduler_source
    assert "from fsrs import" not in scheduler_source
    assert "from fsrs import" in adapter_source


def test_no_legacy_flashcard_or_planner_dependency_in_review_update_path():
    for path in [
        "app/modules/review/domain/update_policy.py",
        "app/modules/review/application/scheduler.py",
        "app/modules/review/domain/models.py",
        "app/modules/review/infrastructure/review_states.py",
        "app/modules/review/infrastructure/review_events.py",
    ]:
        source = open(path, encoding="utf-8").read()
        for forbidden in [
            "flashcards",
            "flashcard_reviews",
            "user_vocabulary_progress",
            "public.",
            "PlannerService",
        ]:
            assert forbidden not in source


def test_client_authority_fields_are_not_review_update_inputs():
    fields = set(ReviewUpdateContext.model_fields)

    assert "grade" not in fields
    assert "review_state_id" not in fields
    assert "due_at" not in fields
    assert "stability" not in fields
    assert "difficulty" not in fields
    assert "reps" not in fields
    assert "lapses" not in fields
    assert "provenance" not in fields


def test_static_schema_audit_for_review_event_provenance_and_rls():
    review_events_sql = open("supabase/migrations/024_review_events.sql", encoding="utf-8").read()
    hardening_sql = open("supabase/migrations/030_review_transition_hardening.sql", encoding="utf-8").read()
    rls_sql = open("supabase/migrations/029_rls.sql", encoding="utf-8").read()

    assert "provenance text not null default 'review_update_policy'" in review_events_sql
    assert "assessments_attempt_authoritative_unique unique (attempt_id)" in hardening_sql
    assert "add column assessment_id uuid" in hardening_sql
    assert "alter column assessment_id set not null" in hardening_sql
    assert "review_events_assessment_authoritative_unique unique (assessment_id)" in hardening_sql
    assert "grant select on\n  v3.review_states,\n  v3.review_events\nto authenticated" in rls_sql
    assert "on v3.review_states for insert" not in rls_sql
    assert "on v3.review_states for update" not in rls_sql
    assert "on v3.review_events for insert" not in rls_sql
    assert "on v3.review_events for update" not in rls_sql

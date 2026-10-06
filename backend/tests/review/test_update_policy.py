from tests.assessment.test_evidence_application import (
    seed_attempt,
    ACTIVITY_ID,
    ASSESSMENT_ID,
    CONCEPT_ID,
    LEARNING_OBJECT_ID,
    SESSION_A,
    USER_A,
    FakeActivities,
    FakeAssessments,
    FakeAttempts,
    FakeConcepts,
    FakeLearningObjects,
    FakeMastery,
    FakeSessions,
    FakeSkillStates,
    current_user,
)
from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from uuid import UUID, uuid4

import pytest

from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.knowledge import LearningObject
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Assessment, Attempt, AttemptCreateRequest, Evidence
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.learner.domain.models import MasteryDimension
from app.modules.review.domain.models import (
    FSRSState,
    NoReviewUpdateReason,
    ReviewGrade,
    ReviewMode,
    ReviewState,
    ReviewUpdateContext,
    ReviewUpdateStatus,
    initial_review_state,
    scheduling_snapshot,
)
from app.modules.review.infrastructure.fsrs_adapter import FSRSAdapter
from app.modules.assessment.application.evidence_application import (
    MasteryEvidenceService,
    MasteryPersistenceError,
)
from app.modules.review.application.scheduler import ReviewScheduler, ReviewSchedulingError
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


def assessment(*, score=1, assessor_type="deterministic", feedback=None) -> Assessment:
    return Assessment(
        id=ASSESSMENT_ID,
        attempt_id=ATTEMPT_ID,
        assessor_type=assessor_type,
        overall_score=score,
        feedback=feedback or {"assessment": {"status": "assessed"}},
    )


def evidence(*, score=1, confidence=1, dimension=MasteryDimension.RECOGNITION) -> Evidence:
    return Evidence(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        dimension=dimension,
        score=score,
        confidence=confidence,
        provenance="deterministic_mcq",
    )


def context(
    activity_type: ActivityType,
    *,
    score=1,
    status="created",
    assessor_type="deterministic",
    evidence_rows=None,
    feedback=None,
    learning_session=None,
) -> ReviewUpdateContext:
    return ReviewUpdateContext(
        current_user_id=USER_A,
        activity=activity(activity_type),
        attempt=attempt(),
        learning_session=learning_session,
        assessment=assessment(score=score, assessor_type=assessor_type, feedback=feedback),
        evidence=[evidence(score=score)] if evidence_rows is None else evidence_rows,
        assessment_status=status,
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
        (ActivityType.RECALL, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.INVALID_ASSESSMENT),
        (ActivityType.TRANSLATION, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.INVALID_ASSESSMENT),
        (ActivityType.SENTENCE_BUILD, ReviewUpdateStatus.NO_UPDATE, NoReviewUpdateReason.INVALID_ASSESSMENT),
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


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("reused", NoReviewUpdateReason.DUPLICATE_ASSESSMENT),
        ("no_evidence", NoReviewUpdateReason.NO_VALIDATED_OUTCOME),
        ("unsupported", NoReviewUpdateReason.NO_VALIDATED_OUTCOME),
    ],
)
def test_non_created_assessments_do_not_update_review_state(status, reason):
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, status=status))

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == reason


def test_missing_assessment_or_evidence_does_not_update():
    no_assessment = context(ActivityType.MCQ)
    no_assessment.assessment = None
    no_evidence = context(ActivityType.MCQ, evidence_rows=[])

    assert ReviewUpdatePolicy().decide(no_assessment).reason == NoReviewUpdateReason.MISSING_ASSESSMENT
    assert ReviewUpdatePolicy().decide(no_evidence).reason == NoReviewUpdateReason.MISSING_EVIDENCE


def semantic_feedback(*, status="accepted", reason=None, verdict="correct") -> dict:
    return {
        "assessment": {
            "metadata": {
                "verdict": verdict,
                "semantic_assessment_version": "5g8b-semantic-assessment",
            }
        },
        "policy": {
            "semantic_evidence_status": status,
            "no_evidence_reason": reason,
        },
    }


@pytest.mark.parametrize(
    ("activity_type", "review_mode"),
    [
        (ActivityType.RECALL, ReviewMode.MEANING_TO_CONCEPT),
        (ActivityType.TRANSLATION, ReviewMode.TEXT_TO_MEANING),
        (ActivityType.SENTENCE_BUILD, ReviewMode.PRODUCTION_PROMPT),
    ],
)
@pytest.mark.parametrize(("score", "grade"), [(1, ReviewGrade.GOOD), (0, ReviewGrade.AGAIN)])
def test_accepted_semantic_binary_outcome_can_update(activity_type, review_mode, score, grade):
    row = evidence(score=score, confidence=0.91, dimension=MasteryDimension.RECALL)
    decision = ReviewUpdatePolicy().decide(
        context(
            activity_type,
            score=score,
            assessor_type="llm",
            evidence_rows=[row],
            feedback=semantic_feedback(verdict="correct" if score == 1 else "incorrect"),
        )
    )

    assert decision.status == ReviewUpdateStatus.UPDATE
    assert decision.grade == grade
    assert decision.review_mode == review_mode


@pytest.mark.parametrize("score", [0.25, 0.5, 0.75])
def test_semantic_partial_scores_do_not_update_without_calibration(score):
    row = evidence(score=score, confidence=0.91, dimension=MasteryDimension.RECALL)
    decision = ReviewUpdatePolicy().decide(
        context(
            ActivityType.RECALL,
            score=score,
            assessor_type="llm",
            evidence_rows=[row],
            feedback=semantic_feedback(verdict="partially_correct"),
        )
    )

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == NoReviewUpdateReason.INSUFFICIENT_MAPPING


@pytest.mark.parametrize(
    ("policy_status", "policy_reason", "verdict", "expected_reason"),
    [
        ("no_evidence", "low_confidence", "correct", NoReviewUpdateReason.LOW_CONFIDENCE),
        ("accepted", None, "uncertain", NoReviewUpdateReason.UNCERTAIN_SEMANTIC_ASSESSMENT),
        ("no_evidence", "uncertain_assessment", "uncertain", NoReviewUpdateReason.UNCERTAIN_SEMANTIC_ASSESSMENT),
    ],
)
def test_low_confidence_or_uncertain_semantic_outcomes_do_not_update(
    policy_status,
    policy_reason,
    verdict,
    expected_reason,
):
    decision = ReviewUpdatePolicy().decide(
        context(
            ActivityType.RECALL,
            score=1,
            assessor_type="llm",
            feedback=semantic_feedback(status=policy_status, reason=policy_reason, verdict=verdict),
        )
    )

    assert decision.status == ReviewUpdateStatus.NO_UPDATE
    assert decision.reason == expected_reason


class FakeReviewStates:
    def __init__(self, state: ReviewState | None = None):
        self.state = state
        self.updates = []
        self.lock = Lock()

    def get_for_user(self, *, user_id, concept_id, review_mode):
        if (
            self.state
            and self.state.user_id == user_id
            and self.state.concept_id == concept_id
            and self.state.review_mode == review_mode
        ):
            return self.state
        return None

    def update_scheduling_state(self, review_state):
        with self.lock:
            self.updates.append(review_state)
            self.state = review_state
            return review_state


class FakeReviewEvents:
    def __init__(self):
        self.events = []
        self.lock = Lock()

    def get_for_assessment(self, *, assessment_id):
        with self.lock:
            return next((event for event in self.events if event.assessment_id == assessment_id), None)

    def append(self, event):
        with self.lock:
            existing = next((row for row in self.events if row.assessment_id == event.assessment_id), None)
            if existing is not None:
                raise RuntimeError("duplicate review event")
            self.events.append(event)
            return event


class FailingReviewEvents(FakeReviewEvents):
    def append(self, event):
        raise RuntimeError("event write failed")


def review_state(review_mode=ReviewMode.CONCEPT_TO_MEANING) -> ReviewState:
    return initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID, review_mode=review_mode).model_copy(
        update={"id": REVIEW_STATE_ID}
    )


def test_review_scheduler_executes_fsrs_and_persists_state_plus_event():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=1))
    states = FakeReviewStates(review_state())
    events = FakeReviewEvents()
    scheduler = ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter())

    result = scheduler.apply(decision)

    assert result.review_state.state in {FSRSState.LEARNING, FSRSState.REVIEW, FSRSState.RELEARNING}
    assert result.review_state.stability > 0
    assert result.review_state.difficulty > 0
    assert result.review_state.due_at > result.previous_state.due_at
    assert result.review_state.reps == 1
    assert len(states.updates) == 1
    assert len(events.events) == 1
    assert events.events[0].assessment_id == ASSESSMENT_ID
    assert events.events[0].rating == ReviewGrade.GOOD
    assert events.events[0].provenance.startswith("review_update_policy:mcq")
    assert "prompt" not in str(events.events[0].model_dump(mode="json"))
    assert "expected_answer" not in str(events.events[0].model_dump(mode="json"))


def test_review_scheduler_again_records_lapse_and_append_only_event():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=0))
    states = FakeReviewStates(review_state())
    events = FakeReviewEvents()

    result = ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter()).apply(decision)

    assert result.review_state.lapses == 1
    assert result.review_event.rating == ReviewGrade.AGAIN
    assert len(events.events) == 1
    assert not hasattr(events, "update")
    assert not hasattr(events, "delete")


def test_review_scheduler_reuses_existing_review_event_without_second_transition():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=1))
    states = FakeReviewStates(review_state())
    events = FakeReviewEvents()
    scheduler = ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter())

    first = scheduler.apply(decision)
    second = scheduler.apply(decision)

    assert first.status == "created"
    assert second.status == "reused"
    assert len(states.updates) == 1
    assert len(events.events) == 1
    assert second.review_event.assessment_id == decision.assessment_id


def test_review_event_after_snapshot_matches_persisted_review_state():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=1))
    states = FakeReviewStates(review_state())
    events = FakeReviewEvents()

    result = ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter()).apply(decision)

    assert result.review_event.previous_scheduling_state == scheduling_snapshot(result.previous_state)
    assert result.review_event.resulting_scheduling_state == scheduling_snapshot(result.review_state)
    assert result.review_event.resulting_scheduling_state["reps"] == 1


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


def test_no_update_decision_produces_zero_review_writes():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.WATCH, evidence_rows=[]))
    states = FakeReviewStates(review_state())
    events = FakeReviewEvents()

    result = ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter()).apply(decision)

    assert result is None
    assert states.updates == []
    assert events.events == []


def test_missing_review_state_fails_closed_without_event():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=1))
    states = FakeReviewStates(None)
    events = FakeReviewEvents()

    with pytest.raises(ReviewSchedulingError):
        ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter()).apply(decision)

    assert states.updates == []
    assert events.events == []


def test_review_event_append_failure_is_explicit_not_clean_success():
    decision = ReviewUpdatePolicy().decide(context(ActivityType.MCQ, score=1))
    states = FakeReviewStates(review_state())
    events = FailingReviewEvents()

    with pytest.raises(ReviewSchedulingError, match="ReviewEvent append failed"):
        ReviewScheduler(review_states=states, review_events=events, adapter=FSRSAdapter()).apply(decision)

    assert len(states.updates) == 1


class IntegrationReviewStates(FakeReviewStates):
    pass


class IntegrationReviewEvents(FakeReviewEvents):
    pass


_DEFAULT_REVIEW_STATE = object()


def make_mastery_service_with_review(*, response=None, state=_DEFAULT_REVIEW_STATE):
    activity_row = activity(ActivityType.MCQ)
    learning_object = LearningObject(
        id=LEARNING_OBJECT_ID,
        concept_id=CONCEPT_ID,
        video_id=uuid4(),
        transcript_segment_id=uuid4(),
        evidence_text="putting it off",
        start_ms=0,
        end_ms=1000,
    )
    review_states = IntegrationReviewStates(review_state() if state is _DEFAULT_REVIEW_STATE else state)
    review_events = IntegrationReviewEvents()
    service = MasteryEvidenceService(
        attempts=FakeAttempts(),
        assessments=FakeAssessments(),
        mastery=FakeMastery(),
        sessions=FakeSessions(),
        activities=FakeActivities(activity_row),
        learning_objects=FakeLearningObjects(learning_object),
        skill_states=FakeSkillStates(),
        concepts=FakeConcepts(),
        review_scheduler=ReviewScheduler(review_states=review_states, review_events=review_events, adapter=FSRSAdapter()),
    )
    created_attempt = seed_attempt(service,
        current_user(USER_A),
        AttemptCreateRequest(activity_id=ACTIVITY_ID, response_payload=response or {"selected_option": "delay"}),
    )
    return service, created_attempt, review_states, review_events


def test_mastery_pipeline_can_apply_one_review_update_after_valid_assessment():
    service, created_attempt, review_states, review_events = make_mastery_service_with_review()

    result = service.assess_attempt(current_user(USER_A), created_attempt.id)

    assert result.status == "created"
    assert result.review_update["status"] == "update"
    assert result.review_update["grade"] == "good"
    assert result.review_schedule["review_state"]["reps"] == 1
    assert len(review_states.updates) == 1
    assert len(review_events.events) == 1


def test_duplicate_assessment_does_not_produce_second_review_update():
    service, created_attempt, review_states, review_events = make_mastery_service_with_review()

    first = service.assess_attempt(current_user(USER_A), created_attempt.id)
    second = service.assess_attempt(current_user(USER_A), created_attempt.id)

    assert first.status == "created"
    assert second.status == "reused"
    assert second.review_update is None
    assert len(review_states.updates) == 1
    assert len(review_events.events) == 1


def test_concurrent_duplicate_assessment_has_one_review_transition():
    service, created_attempt, review_states, review_events = make_mastery_service_with_review()

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(
                lambda _: service.assess_attempt(current_user(USER_A), created_attempt.id),
                range(10),
            )
        )

    assert sum(1 for result in results if result.status == "created") == 1
    assert sum(1 for result in results if result.status == "reused") == 9
    assert service.assessments.inserts == 1
    assert service.mastery.upserts == 1
    assert service.skill_states.upserts == 2
    assert len(service.skill_states.rows) == 2
    assert len(review_states.updates) == 1
    assert len(review_events.events) == 1


def test_review_scheduling_failure_is_not_reported_as_clean_success():
    service, created_attempt, _, _ = make_mastery_service_with_review(state=None)

    with pytest.raises(MasteryPersistenceError, match="review scheduling failed"):
        service.assess_attempt(current_user(USER_A), created_attempt.id)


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


def test_review_scheduler_is_only_review_state_mutation_business_path():
    scheduler_source = open("app/modules/review/application/scheduler.py", encoding="utf-8").read()
    adapter_source = open("app/modules/review/infrastructure/fsrs_adapter.py", encoding="utf-8").read()
    state_service_source = open("app/modules/review/application/state.py", encoding="utf-8").read()
    policy_source = open("app/modules/review/domain/update_policy.py", encoding="utf-8").read()

    assert scheduler_source.count("update_scheduling_state") == 1
    assert "update_scheduling_state" not in state_service_source
    assert "update_scheduling_state" not in policy_source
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

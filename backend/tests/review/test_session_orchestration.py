from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.review import get_review_session_orchestration_service
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.learning.application.views import (
    ActivityExecution,
    ActivityExecutionResult,
    DictationExecution,
    MCQExecution,
    SentenceBuildExecution,
    TranslationExecution,
)
from app.modules.learning.domain.audio import AudioContextKind, AudioExecutionPayload
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Assessment, Attempt, Evidence
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.learner.domain.models import MasteryDimension
from app.modules.review.domain.models import (
    ReviewCandidateStatus,
    ReviewMode,
    ReviewSelectionResult,
    ReviewUpdateContext,
    ReviewUpdateStatus,
    SelectedReviewCandidate,
)
from app.modules.review.domain.materialization import (
    ReviewMaterializationReservation,
    ReviewMaterializationStatus,
)
from app.modules.review.application.views import ReviewSessionStartRequest, ReviewSessionStatus
from app.modules.review.application.materialization import ReviewActivityMaterializationError
from app.modules.review.application.session_orchestration import (
    REVIEW_SESSION_ORCHESTRATION_VERSION,
    ReviewSessionOrchestrationError,
    ReviewSessionOrchestrationService,
)
from app.modules.review.domain.update_policy import ReviewUpdatePolicy
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_ID = UUID("33333333-3333-3333-3333-333333333333")
SESSION_ID_2 = UUID("33333333-3333-3333-3333-333333333334")
ACTIVITY_1 = UUID("44444444-4444-4444-4444-444444444441")
ACTIVITY_2 = UUID("44444444-4444-4444-4444-444444444442")
ACTIVITY_3 = UUID("44444444-4444-4444-4444-444444444443")
ACTIVITY_4 = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_5 = UUID("44444444-4444-4444-4444-444444444445")
CONCEPT_1 = UUID("55555555-5555-5555-5555-555555555551")
CONCEPT_2 = UUID("55555555-5555-5555-5555-555555555552")
LO_1 = UUID("66666666-6666-6666-6666-666666666661")
LO_2 = UUID("66666666-6666-6666-6666-666666666662")
REVIEW_STATE_1 = UUID("77777777-7777-7777-7777-777777777771")
REVIEW_STATE_2 = UUID("77777777-7777-7777-7777-777777777772")
REVIEW_STATE_3 = UUID("77777777-7777-7777-7777-777777777773")
CONCEPT_3 = UUID("55555555-5555-5555-5555-555555555553")
LO_3 = UUID("66666666-6666-6666-6666-666666666663")
CONCEPT_4 = UUID("55555555-5555-5555-5555-555555555554")
LO_4 = UUID("66666666-6666-6666-6666-666666666664")
REVIEW_STATE_4 = UUID("77777777-7777-7777-7777-777777777774")
CONCEPT_5 = UUID("55555555-5555-5555-5555-555555555555")
LO_5 = UUID("66666666-6666-6666-6666-666666666665")
REVIEW_STATE_5 = UUID("77777777-7777-7777-7777-777777777775")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def selected(
    *,
    concept_id=CONCEPT_1,
    review_mode=ReviewMode.CONCEPT_TO_MEANING,
    review_state_id=REVIEW_STATE_1,
    status=ReviewCandidateStatus.DUE,
    position=1,
):
    return SelectedReviewCandidate(
        candidate_id=f"{USER_A}:{concept_id}:{review_mode.value}",
        concept_id=concept_id,
        review_mode=review_mode,
        review_state_id=review_state_id,
        source_review_state_version=5,
        language_code="en",
        candidate_status=status,
        score=0.9,
        rank_position=position,
        selection_position=position,
        selection_reason="test",
        scoring_policy_version="review-scoring-v1",
        selection_policy_version="review-selection-v1",
    )


class FakePreferences:
    def __init__(self, language_code="en"):
        self.language_code = language_code

    def list_for_user(self, user_id):
        from app.modules.learner.domain.models import UserLanguagePreference

        if user_id != USER_A:
            return []
        return [
            UserLanguagePreference(
                id=uuid4(),
                user_id=user_id,
                language_code=self.language_code,
                level="beginner",
                is_primary=True,
            )
        ]


class FakeSelection:
    def __init__(self, items):
        self.items = items
        self.calls = 0

    def select_for_user(self, current_user_arg, request):
        self.calls += 1
        return ReviewSelectionResult(
            selected=self.items[: request.max_candidates],
            count=min(len(self.items), request.max_candidates),
            max_candidates=request.max_candidates,
            generated_at=datetime.now(UTC),
            selection_policy_version="review-selection-v1",
        )


class FakeSessions:
    def __init__(self):
        self.rows = {}
        self.ids = [SESSION_ID, SESSION_ID_2]
        self.created = 0
        self.status_updates = []

    def get_for_user(self, *, session_id, user_id):
        row = self.rows.get(session_id)
        return row if row and row.user_id == user_id else None

    def start_or_resume_review_session(self, *, user_id, language_code, goal, max_items):
        existing = next(
            (
                row
                for row in self.rows.values()
                if row.user_id == user_id and row.language_code == language_code and row.status in {"planned", "active"}
            ),
            None,
        )
        if existing:
            return existing, False
        self.created += 1
        session_id = self.ids.pop(0)
        session = LearningSession(
            id=session_id,
            user_id=user_id,
            language_code=language_code,
            type="review",
            status="active",
            goal={**goal, "session_policy_version": REVIEW_SESSION_ORCHESTRATION_VERSION},
        )
        self.rows[session.id] = session
        return session, True

    def list_active_5h_review_for_user_language(self, *, user_id, language_code, policy_version):
        return [
            row
            for row in self.rows.values()
            if row.user_id == user_id
            and row.language_code == language_code
            and row.status in {"planned", "active"}
            and row.type == "review"
            and row.goal.get("session_policy_version") == policy_version
        ]

    def update_status_for_user(self, *, session_id, user_id, status):
        row = self.get_for_user(session_id=session_id, user_id=user_id)
        if row is None:
            return None
        updated = row.model_copy(update={"status": status})
        self.rows[session_id] = updated
        self.status_updates.append((session_id, status))
        return updated


class FakeActivities:
    def __init__(self):
        self.rows = {}
        self.ids = [ACTIVITY_1, ACTIVITY_2, ACTIVITY_3, ACTIVITY_4, ACTIVITY_5]

    def get_by_id(self, activity_id):
        return self.rows.get(activity_id)

    def list_for_session(self, session_id):
        return sorted([row for row in self.rows.values() if row.session_id == session_id], key=lambda item: item.position)

    def add_reserved(self, payload, session_id, position):
        activity_id = self.ids.pop(0)
        activity = SessionActivity(
            id=activity_id,
            session_id=session_id,
            concept_id=UUID(payload["concept_id"]),
            learning_object_id=UUID(payload["learning_object_id"]),
            activity_type=ActivityType(payload["activity_type"]),
            position=position,
            review_origin=True,
            review_mode=payload["review_mode"],
            review_state_id=UUID(payload["review_state_id"]),
            source_review_state_version=payload["source_review_state_version"],
            review_provenance_version="review-provenance-v3-activity",
            status="planned",
        )
        self.rows[activity.id] = activity
        return activity

    def materialize(self, activity_id):
        row = self.rows[activity_id]
        updated = row.model_copy(
            update={
                "status": "active",
                "prompt_payload": {"activity_kind": row.activity_type.value, "question": "Meaning?", "options": ["a", "b", "c", "d"], "_materialization": {"provenance": {}}},
                "expected_response_payload": {"correct_option": 0},
            }
        )
        self.rows[activity_id] = updated
        return updated


class FakeMaterializations:
    def __init__(self, activities):
        self.activities = activities
        self.rows = {}
        self.reserve_calls = 0

    def add(self, payload):
        self.reserve_calls += 1
        activity = self.activities.add_reserved(payload, UUID(payload["learning_session_id"]), payload["position"])
        reservation = ReviewMaterializationReservation(
            materialization_id=uuid4(),
            user_id=UUID(payload["user_id"]),
            concept_id=UUID(payload["concept_id"]),
            review_mode=ReviewMode(payload["review_mode"]),
            review_state_id=UUID(payload["review_state_id"]),
            source_review_state_version=payload["source_review_state_version"],
            learning_session_id=UUID(payload["learning_session_id"]),
            session_activity_id=activity.id,
            activity_type=activity.activity_type,
            status=ReviewMaterializationStatus.RESERVED,
            created=True,
        )
        self.rows[activity.id] = reservation
        return reservation

    def list_for_session(self, *, user_id, learning_session_id):
        return [row for row in self.rows.values() if row.user_id == user_id and row.learning_session_id == learning_session_id]

    def get_for_session_activity(self, *, user_id, session_activity_id):
        row = self.rows.get(session_activity_id)
        return row if row and row.user_id == user_id else None

    def activate(self, activity_id):
        row = self.rows[activity_id].model_copy(update={"status": ReviewMaterializationStatus.ACTIVE, "created": False})
        self.rows[activity_id] = row
        return row


class FakeMaterializationService:
    def __init__(self, materializations, activities, *, fail=False, unavailable_concepts=None):
        self.materializations = materializations
        self.activities = activities
        self.fail = fail
        self.unavailable_concepts = set(unavailable_concepts or [])
        self.materialize_calls = 0

    def reserve_for_selected(self, current_user_arg, selected_candidate, *, learning_session_id, position):
        if selected_candidate.concept_id in self.unavailable_concepts:
            raise ReviewActivityMaterializationError("opportunity unavailable")
        activity_type_by_mode = {
            ReviewMode.CONCEPT_TO_MEANING: "mcq",
            ReviewMode.MEANING_TO_CONCEPT: "cloze",
            ReviewMode.AUDIO_TO_TEXT: "dictation",
            ReviewMode.TEXT_TO_MEANING: "translation",
            ReviewMode.PRODUCTION_PROMPT: "sentence_build",
        }
        activity_type = activity_type_by_mode[selected_candidate.review_mode]
        learning_object_id = {
            CONCEPT_1: LO_1,
            CONCEPT_2: LO_2,
            CONCEPT_3: LO_3,
            CONCEPT_4: LO_4,
            CONCEPT_5: LO_5,
        }[selected_candidate.concept_id]
        return self.materializations.add(
            {
                "user_id": str(current_user_arg.id),
                "language_code": selected_candidate.language_code,
                "concept_id": str(selected_candidate.concept_id),
                "review_mode": selected_candidate.review_mode.value,
                "review_state_id": str(selected_candidate.review_state_id),
                "source_review_state_version": selected_candidate.source_review_state_version,
                "activity_type": activity_type,
                "learning_object_id": str(learning_object_id),
                "learning_session_id": str(learning_session_id),
                "position": position,
            }
        )

    def materialize_reserved_activity(self, current_user_arg, session_activity_id):
        self.materialize_calls += 1
        if self.fail:
            raise ReviewActivityMaterializationError("generation failed")
        activity = self.activities.materialize(session_activity_id)
        self.materializations.activate(session_activity_id)
        return execution_for(activity)


class FakeExecution:
    def __init__(self, activities):
        self.activities = activities

    def get_execution(self, current_user_arg, session_activity_id):
        activity = self.activities.get_by_id(session_activity_id)
        if activity is None or activity.status != "active":
            raise ValueError("activity_not_ready")
        return execution_for(activity)


class FakeAttempts:
    def __init__(self):
        self.rows = {}

    def list_for_activity_user(self, *, activity_id, user_id):
        return [row for row in self.rows.values() if row.activity_id == activity_id and row.user_id == user_id]


class FakeAssessments:
    def __init__(self):
        self.rows = {}

    def get_first_for_attempt(self, attempt_id):
        return self.rows.get(attempt_id)


class FakeApplications:
    def __init__(self):
        self.rows = set()

    def get_for_assessment(self, *, assessment_id, user_id):
        return assessment_id if assessment_id in self.rows else None


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail:
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


def execution_for(activity):
    if activity.activity_type == ActivityType.DICTATION:
        execution = DictationExecution(
            audio=AudioExecutionPayload(
                kind=AudioContextKind.SOURCE_MEDIA_WINDOW,
                provider="youtube",
                external_video_id="yt-123",
                start_ms=1000,
                end_ms=3000,
            ),
            start_ms=1000,
            end_ms=3000,
        )
    elif activity.activity_type == ActivityType.TRANSLATION:
        execution = TranslationExecution(
            instruction="Translate the highlighted expression as it is used here.",
            source_text="I kept putting it off.",
            target_text="putting it off",
            response_language="vi",
        )
    elif activity.activity_type == ActivityType.SENTENCE_BUILD:
        execution = SentenceBuildExecution(
            instruction="Write your own sentence using the expression below.",
            target_expression="put something off",
            meaning_hint="to delay doing something",
            response_language="en",
        )
    else:
        execution = MCQExecution(question="Meaning?", options=["a", "b", "c", "d"])
    return ActivityExecutionResult(
        status="ready",
        activity=ActivityExecution(
            session_activity_id=activity.id,
            activity_type=activity.activity_type,
            learning_object_id=activity.learning_object_id,
            language_code="en",
            execution=execution,
        ),
        metadata={
            "expected_answers_exposed": False,
            "review_materialization_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "source_review_state_id": str(activity.review_state_id),
            "source_review_state_version": activity.source_review_state_version,
            "review_provenance_version": activity.review_provenance_version,
        },
    )


def make_service(items=None, *, fail_materialization=False, unavailable_concepts=None):
    activities = FakeActivities()
    materializations = FakeMaterializations(activities)
    attempts = FakeAttempts()
    assessments = FakeAssessments()
    applications = FakeApplications()
    service = ReviewSessionOrchestrationService(
        selection=FakeSelection(
            [selected(), selected(concept_id=CONCEPT_2, review_mode=ReviewMode.MEANING_TO_CONCEPT, review_state_id=REVIEW_STATE_2, position=2)]
            if items is None
            else items
        ),
        materialization=FakeMaterializationService(
            materializations,
            activities,
            fail=fail_materialization,
            unavailable_concepts=unavailable_concepts,
        ),
        execution=FakeExecution(activities),
        sessions=FakeSessions(),
        activities=activities,
        materializations=materializations,
        attempts=attempts,
        assessments=assessments,
        assessment_applications=applications,
        language_preferences=FakePreferences(),
    )
    return service, activities, materializations, attempts, assessments, applications


def mark_applied(attempts, assessments, applications, activity_id):
    attempt = Attempt(id=uuid4(), activity_id=activity_id, user_id=USER_A, attempt_number=1, response_payload={"selected_option": 0})
    assessment = Assessment(id=uuid4(), attempt_id=attempt.id, assessor_type="deterministic", overall_score=1)
    attempts.rows[attempt.id] = attempt
    assessments.rows[attempt.id] = assessment
    applications.rows.add(assessment.id)


def assert_no_internal_review_metadata(payload):
    body = payload if isinstance(payload, str) else __import__("json").dumps(payload, default=str)
    for forbidden in [
        "review_materialization_id",
        "source_review_state_id",
        "source_review_state_version",
        "review_state_id",
        "review_provenance_version",
        "correct_option",
        "expected_response_payload",
        "candidate_score",
        "fsrs",
        "validator",
        "llm",
    ]:
        assert forbidden not in body


def test_queue_preview_is_ephemeral_counts_only_and_hides_scores():
    service, activities, materializations, *_ = make_service()

    preview = service.preview_queue(current_user(), ReviewSessionStartRequest(max_items=10))

    assert preview.available_count == 2
    assert preview.due_count == 2
    assert preview.metadata["authoritative_for_start"] is False
    assert "score" not in preview.model_dump_json()
    assert activities.rows == {}
    assert materializations.rows == {}


def test_start_creates_one_review_session_with_multiple_reserved_activities_and_first_ready():
    service, activities, materializations, *_ = make_service()

    result = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))

    assert result.created is True
    assert result.session.id == SESSION_ID
    assert result.session.type == "review"
    assert result.current_activity.activity.session_activity_id == ACTIVITY_1
    assert result.progress.total == 2
    assert result.progress.ready == 1
    assert len(activities.rows) == 2
    assert {row.session_id for row in activities.rows.values()} == {SESSION_ID}
    assert [row.position for row in activities.list_for_session(SESSION_ID)] == [1, 2]
    assert activities.rows[ACTIVITY_1].status == "active"
    assert activities.rows[ACTIVITY_2].status == "planned"
    assert materializations.reserve_calls == 2
    assert_no_internal_review_metadata(result.current_activity.model_dump(mode="json"))


def test_start_retry_resumes_same_active_session_without_duplicate_batch():
    service, activities, materializations, *_ = make_service()

    first = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))
    second = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))

    assert first.session.id == second.session.id
    assert second.created is False
    assert len(activities.rows) == 2
    assert materializations.reserve_calls == 2


def test_start_reconciles_active_but_complete_session_before_creating_new_session():
    service, activities, materializations, *_ = make_service(items=[selected()])
    first = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))
    mark_applied(service.attempts, service.assessments, service.assessment_applications, ACTIVITY_1)

    second = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))

    assert first.session.id == SESSION_ID
    assert second.session.id == SESSION_ID_2
    assert second.created is True
    assert service.sessions.rows[SESSION_ID].status == "completed"
    assert activities.rows[ACTIVITY_2].session_id == SESSION_ID_2
    assert materializations.reserve_calls == 2


def test_start_resumes_when_assessment_exists_without_application():
    service, activities, materializations, *_ = make_service(items=[selected()])
    first = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))
    attempt = Attempt(id=uuid4(), activity_id=ACTIVITY_1, user_id=USER_A, attempt_number=1, response_payload={})
    assessment = Assessment(id=uuid4(), attempt_id=attempt.id, assessor_type="deterministic", overall_score=1)
    service.attempts.rows[attempt.id] = attempt
    service.assessments.rows[attempt.id] = assessment

    second = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))

    assert second.session.id == first.session.id
    assert second.created is False
    assert service.sessions.rows[SESSION_ID].status == "active"
    assert len(activities.rows) == 1
    assert materializations.reserve_calls == 1


def test_start_returns_nothing_due_after_reconciling_complete_session_without_new_candidates():
    service, activities, *_ = make_service(items=[])
    session = LearningSession(
        id=SESSION_ID,
        user_id=USER_A,
        language_code="en",
        type="review",
        status="active",
        goal={"session_policy_version": REVIEW_SESSION_ORCHESTRATION_VERSION, "origin": "review"},
    )
    service.sessions.rows[SESSION_ID] = session
    activity = SessionActivity(
        id=ACTIVITY_1,
        session_id=SESSION_ID,
        concept_id=CONCEPT_1,
        learning_object_id=LO_1,
        activity_type=ActivityType.MCQ,
        position=1,
        review_origin=True,
        review_mode=ReviewMode.CONCEPT_TO_MEANING.value,
        review_state_id=REVIEW_STATE_1,
        source_review_state_version=5,
        review_provenance_version="review-provenance-v3-activity",
        status="active",
        prompt_payload={"activity_kind": "mcq", "_materialization": {"provenance": {}}},
        expected_response_payload={"correct_option": 0},
    )
    activities.rows[ACTIVITY_1] = activity
    mark_applied(service.attempts, service.assessments, service.assessment_applications, ACTIVITY_1)

    result = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))

    assert result.status == ReviewSessionStatus.NOTHING_DUE
    assert result.session is None
    assert service.sessions.rows[SESSION_ID].status == "completed"
    assert service.sessions.created == 0


def test_start_reserves_fewer_activities_when_some_candidates_are_unavailable():
    service, activities, materializations, *_ = make_service(unavailable_concepts={CONCEPT_1})

    result = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))

    assert result.created is True
    assert result.progress.total == 1
    assert len(activities.rows) == 1
    assert next(iter(activities.rows.values())).concept_id == CONCEPT_2
    assert materializations.reserve_calls == 1


def test_audio_to_text_candidate_with_missing_audio_is_omitted_not_downgraded():
    items = [
        selected(concept_id=CONCEPT_1, review_mode=ReviewMode.CONCEPT_TO_MEANING, review_state_id=REVIEW_STATE_1, position=1),
        selected(concept_id=CONCEPT_3, review_mode=ReviewMode.AUDIO_TO_TEXT, review_state_id=REVIEW_STATE_3, position=2),
    ]
    service, activities, materializations, *_ = make_service(items=items, unavailable_concepts={CONCEPT_3})

    result = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=2))

    assert result.progress.total == 1
    assert materializations.reserve_calls == 1
    assert len(activities.rows) == 1
    activity = next(iter(activities.rows.values()))
    assert activity.concept_id == CONCEPT_1
    assert activity.activity_type == ActivityType.MCQ
    assert activity.review_mode == ReviewMode.CONCEPT_TO_MEANING.value


def test_next_materializes_next_reserved_activity_and_retry_returns_same_ready_activity():
    service, *_ = make_service()
    service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))
    mark_applied(service.attempts, service.assessments, service.assessment_applications, ACTIVITY_1)

    first_next = service.next_activity(current_user(), SESSION_ID)
    retry_next = service.next_activity(current_user(), SESSION_ID)

    assert first_next.current_activity.activity.session_activity_id == ACTIVITY_2
    assert retry_next.current_activity.activity.session_activity_id == ACTIVITY_2
    assert service.materialization.materialize_calls == 2
    assert_no_internal_review_metadata(first_next.current_activity.model_dump(mode="json"))


def test_mixed_review_session_lazily_serves_all_five_supported_activity_types():
    items = [
        selected(concept_id=CONCEPT_1, review_mode=ReviewMode.CONCEPT_TO_MEANING, review_state_id=REVIEW_STATE_1, position=1),
        selected(concept_id=CONCEPT_4, review_mode=ReviewMode.TEXT_TO_MEANING, review_state_id=REVIEW_STATE_4, position=2),
        selected(concept_id=CONCEPT_5, review_mode=ReviewMode.PRODUCTION_PROMPT, review_state_id=REVIEW_STATE_5, position=3),
        selected(concept_id=CONCEPT_3, review_mode=ReviewMode.AUDIO_TO_TEXT, review_state_id=REVIEW_STATE_3, position=4),
        selected(concept_id=CONCEPT_2, review_mode=ReviewMode.MEANING_TO_CONCEPT, review_state_id=REVIEW_STATE_2, position=5),
    ]
    service, activities, materializations, attempts, assessments, applications = make_service(items=items)

    start = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=5))
    assert start.progress.total == 5
    assert start.current_activity.activity.activity_type == ActivityType.MCQ

    mark_applied(attempts, assessments, applications, ACTIVITY_1)
    second = service.next_activity(current_user(), SESSION_ID)
    assert second.current_activity.activity.activity_type == ActivityType.TRANSLATION
    assert second.current_activity.activity.execution.target_text == "putting it off"
    assert "trì hoãn" not in second.current_activity.model_dump_json()
    assert_no_internal_review_metadata(second.current_activity.model_dump(mode="json"))

    mark_applied(attempts, assessments, applications, ACTIVITY_2)
    third = service.next_activity(current_user(), SESSION_ID)
    assert third.current_activity.activity.activity_type == ActivityType.SENTENCE_BUILD
    assert third.current_activity.activity.execution.target_expression == "put something off"
    assert third.current_activity.activity.execution.meaning_hint == "to delay doing something"
    assert "I kept putting it off." not in third.current_activity.model_dump_json()
    assert "semantic_target" not in third.current_activity.model_dump_json()
    assert_no_internal_review_metadata(third.current_activity.model_dump(mode="json"))

    mark_applied(attempts, assessments, applications, ACTIVITY_3)
    fourth = service.next_activity(current_user(), SESSION_ID)
    assert fourth.current_activity.activity.activity_type == ActivityType.DICTATION
    assert fourth.current_activity.activity.execution.audio.provider == "youtube"
    assert fourth.current_activity.activity.execution.audio.external_video_id == "yt-123"
    assert "I kept putting it off." not in fourth.current_activity.model_dump_json()
    assert_no_internal_review_metadata(fourth.current_activity.model_dump(mode="json"))

    mark_applied(attempts, assessments, applications, ACTIVITY_4)
    fifth = service.next_activity(current_user(), SESSION_ID)
    assert fifth.current_activity.activity.activity_type == ActivityType.CLOZE

    modes_by_position = [activity.review_mode for activity in activities.list_for_session(SESSION_ID)]
    assert modes_by_position == [
        ReviewMode.CONCEPT_TO_MEANING.value,
        ReviewMode.TEXT_TO_MEANING.value,
        ReviewMode.PRODUCTION_PROMPT.value,
        ReviewMode.AUDIO_TO_TEXT.value,
        ReviewMode.MEANING_TO_CONCEPT.value,
    ]
    assert [row.activity_type for row in activities.list_for_session(SESSION_ID)] == [
        ActivityType.MCQ,
        ActivityType.TRANSLATION,
        ActivityType.SENTENCE_BUILD,
        ActivityType.DICTATION,
        ActivityType.CLOZE,
    ]
    assert len(materializations.rows) == 5

    mark_applied(attempts, assessments, applications, ACTIVITY_5)
    completed = service.get_state(current_user(), SESSION_ID)
    assert completed.status == ReviewSessionStatus.COMPLETED
    assert completed.progress.completed == 5


def test_next_reports_materialization_failure_without_marking_session_complete():
    service, *_ = make_service(fail_materialization=True)
    result = service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=10))

    assert result.status == ReviewSessionStatus.MATERIALIZATION_FAILED
    assert result.session.status == "active"
    assert result.progress.total == 2
    assert result.progress.completed == 0
    assert "generation failed" in result.messages


def test_completion_requires_assessment_application_not_attempt_alone():
    service, *_ = make_service(items=[selected()])
    service.start_or_resume(current_user(), ReviewSessionStartRequest(max_items=1))
    attempt = Attempt(id=uuid4(), activity_id=ACTIVITY_1, user_id=USER_A, attempt_number=1, response_payload={})
    service.attempts.rows[attempt.id] = attempt

    state = service.get_state(current_user(), SESSION_ID)
    assert state.status == ReviewSessionStatus.ACTIVE
    assert state.progress.completed == 0

    assessment = Assessment(id=uuid4(), attempt_id=attempt.id, assessor_type="deterministic", overall_score=1)
    service.assessments.rows[attempt.id] = assessment
    service.assessment_applications.rows.add(assessment.id)
    completed = service.get_state(current_user(), SESSION_ID)

    assert completed.status == ReviewSessionStatus.COMPLETED
    assert completed.progress.completed == 1
    assert completed.session.status == "completed"


def test_cross_user_cannot_read_or_get_next_review_session():
    service, *_ = make_service()
    service.start_or_resume(current_user(USER_A), ReviewSessionStartRequest(max_items=1))

    with pytest.raises(ReviewSessionOrchestrationError):
        service.get_state(current_user(USER_B), SESSION_ID)
    with pytest.raises(ReviewSessionOrchestrationError):
        service.next_activity(current_user(USER_B), SESSION_ID)


def test_activity_level_review_provenance_overrides_missing_session_review_mode():
    activity = SessionActivity(
        id=ACTIVITY_1,
        session_id=SESSION_ID,
        concept_id=CONCEPT_1,
        learning_object_id=LO_1,
        activity_type=ActivityType.MCQ,
        position=1,
        review_origin=True,
        review_mode=ReviewMode.CONCEPT_TO_MEANING.value,
        review_state_id=REVIEW_STATE_1,
        source_review_state_version=5,
        review_provenance_version="review-provenance-v3-activity",
        status="active",
        prompt_payload={"activity_kind": "mcq"},
        expected_response_payload={"correct_option": 0},
    )
    session = LearningSession(id=SESSION_ID, user_id=USER_A, language_code="en", type="review", goal={"origin": "review"})
    object.__setattr__(session, "_review_activity", activity)
    attempt = Attempt(id=uuid4(), activity_id=ACTIVITY_1, user_id=USER_A, response_payload={"selected_option": 0})
    assessment = Assessment(id=uuid4(), attempt_id=attempt.id, assessor_type="deterministic", overall_score=1)
    evidence = Evidence(
        user_id=USER_A,
        concept_id=CONCEPT_1,
        attempt_id=attempt.id,
        assessment_id=assessment.id,
        activity_id=activity.id,
        learning_object_id=LO_1,
        dimension=MasteryDimension.RECOGNITION,
        score=1,
        weight=1,
        confidence=1,
    )

    decision = ReviewUpdatePolicy().decide(
        ReviewUpdateContext(
            current_user_id=USER_A,
            activity=activity,
            attempt=attempt,
            learning_session=session,
            assessment=assessment,
            evidence=[evidence],
            assessment_status="created",
        )
    )

    assert decision.status == ReviewUpdateStatus.UPDATE
    assert decision.review_mode == ReviewMode.CONCEPT_TO_MEANING


def test_review_session_routes_are_registered_and_use_current_user():
    app.dependency_overrides.clear()
    service, *_ = make_service(items=[selected()])
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_session_orchestration_service] = lambda: service
    client = TestClient(app)

    response = client.post(
        "/api/v1/v3/learner/me/review-sessions?user_id=22222222-2222-2222-2222-222222222222",
        json={"max_items": 1, "candidate_id": "hacked"},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 422

    response = client.post(
        "/api/v1/v3/learner/me/review-sessions",
        json={"max_items": 1},
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert response.json()["session"]["user_id"] == str(USER_A)
    assert_no_internal_review_metadata(response.text)

    response = client.get(
        f"/api/v1/v3/learner/me/review-sessions/{SESSION_ID}/next",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert_no_internal_review_metadata(response.text)
    assert "/api/v1/v3/learner/me/review-sessions/{session_id}/next" in {route.path for route in app.routes}
    app.dependency_overrides.clear()


def test_static_5h1_migration_adds_activity_provenance_and_session_rpcs():
    sql = __import__("pathlib").Path("supabase/migrations/033_review_session_orchestration.sql").read_text()

    assert "add column if not exists review_origin boolean not null default false" in sql
    assert "add column if not exists review_mode v3.review_mode" in sql
    assert "add column if not exists review_state_id uuid references v3.review_states(id)" in sql
    assert "source_review_state_version integer" in sql
    assert "learning_sessions_one_active_5h_review_session_idx" in sql
    assert "create or replace function v3.start_or_resume_review_session" in sql
    assert "create or replace function v3.reserve_review_materialization(p_payload jsonb)" in sql
    assert "security invoker" in sql
    assert "set search_path = v3, extensions" in sql
    assert "revoke all on function v3.start_or_resume_review_session" in sql
    assert "grant execute on function v3.start_or_resume_review_session" in sql
    assert "security definer" not in sql.casefold()


def test_static_5h1b_migration_drops_session_unique_and_preserves_opportunity_unique():
    sql_032 = __import__("pathlib").Path("supabase/migrations/032_review_materialization_reservation.sql").read_text()
    sql_034 = __import__("pathlib").Path("supabase/migrations/034_review_session_lifecycle_fix.sql").read_text()

    assert "constraint review_materializations_session_unique unique (learning_session_id)" in sql_032
    assert "drop constraint if exists review_materializations_session_unique" in sql_034
    assert "review_materializations_opportunity_unique" in sql_032
    assert "review_materializations_opportunity_unique" in sql_034
    assert "unique (learning_session_id)" not in sql_034
    assert "security definer" not in sql_034.casefold()

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_activity_materialization_service
from app.core.security import AuthenticationError
from app.domain.models.activity_execution import ActivityExecutionResult
from app.domain.models.audio import AudioContext, AudioContextAvailability, AudioContextKind
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType, LearningObject
from app.domain.models.learner import ActivityType, LearningSession, SessionActivity
from app.domain.models.review import (
    ReviewCandidateStatus,
    ReviewContext,
    ReviewContextResolutionResult,
    ReviewContextResolutionStatus,
    ReviewMode,
    SelectedReviewCandidate,
    initial_review_state,
)
from app.domain.models.review_materialization import (
    ReviewMaterializationReservation,
    ReviewMaterializationStatus,
)
from app.domain.models.v3 import (
    SegmentRomanization,
    SegmentTranslation,
    TranscriptSegment,
    UserLanguagePreference,
    Video,
    VideoTranscript,
)
from app.domain.services.activity_execution import ExecutionDeliveryService
from app.domain.services.activity_generation import AIActivityGenerator, ActivityGenerationService, CompositeActivityGenerator, DeterministicActivityGenerator
from app.domain.services.activity_persistence import ActivityPersistenceService
from app.domain.services.activity_validation import ActivityValidationService
from app.domain.services.review_activity_mapping import REVIEW_ACTIVITY_MAPPING_POLICY_VERSION, ReviewActivityMapper
from app.domain.services.review_activity_materialization import (
    REVIEW_ACTIVITY_MATERIALIZATION_VERSION,
    REVIEW_PROVENANCE_VERSION,
    ReviewActivityMaterializationError,
    ReviewActivityMaterializationService,
)
from app.domain.services.review_selection import REVIEW_SELECTION_POLICY_VERSION
from app.main import app
from test_v3_activity_generation import FakeLLMProvider, valid_cloze_output, valid_mcq_output


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
SESSION_ID = UUID("33333333-3333-3333-3333-333333333333")
ACTIVITY_ID = UUID("44444444-4444-4444-4444-444444444444")
SESSION_ID_2 = UUID("33333333-3333-3333-3333-333333333334")
ACTIVITY_ID_2 = UUID("44444444-4444-4444-4444-444444444445")
CONCEPT_ID = UUID("55555555-5555-5555-5555-555555555555")
LO_ID = UUID("66666666-6666-6666-6666-666666666666")
SEGMENT_ID = UUID("77777777-7777-7777-7777-777777777777")
TRANSCRIPT_ID = UUID("88888888-8888-8888-8888-888888888888")
VIDEO_ID = UUID("81818181-8181-8181-8181-818181818181")
ROMANIZATION_SYSTEM_ID = UUID("99999999-9999-9999-9999-999999999999")
REVIEW_STATE_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
MATERIALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
NOW = datetime(2026, 9, 7, 8, 0, 0, tzinfo=UTC)


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def selected_candidate(*, user_id=USER_A, review_mode=ReviewMode.CONCEPT_TO_MEANING):
    return SelectedReviewCandidate(
        candidate_id=f"{user_id}:{CONCEPT_ID}:{review_mode.value}",
        concept_id=CONCEPT_ID,
        review_mode=review_mode,
        review_state_id=REVIEW_STATE_ID,
        candidate_status=ReviewCandidateStatus.DUE,
        score=0.91,
        rank_position=1,
        selection_position=1,
        selection_reason="test",
        scoring_policy_version="review-scoring-v1",
        selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
    )


def review_context(*, review_mode=ReviewMode.CONCEPT_TO_MEANING):
    audio_context = None
    if review_mode == ReviewMode.AUDIO_TO_TEXT:
        audio_context = AudioContext(
            kind=AudioContextKind.SOURCE_MEDIA_WINDOW,
            provider="youtube",
            video_id=VIDEO_ID,
            external_video_id="yt-123",
            transcript_segment_id=SEGMENT_ID,
            start_ms=1000,
            end_ms=3000,
            availability=AudioContextAvailability.AVAILABLE,
        )
    return ReviewContext(
        concept_id=CONCEPT_ID,
        review_mode=review_mode,
        learning_object_id=LO_ID,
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
        audio_context=audio_context,
        metadata={"resolution_version": "review-context-resolution-v1"},
    )


def context_result(*, review_mode=ReviewMode.CONCEPT_TO_MEANING, user_id=USER_A):
    selected = selected_candidate(user_id=user_id, review_mode=review_mode)
    return ReviewContextResolutionResult(
        status=ReviewContextResolutionStatus.RESOLVED,
        context=review_context(review_mode=review_mode),
        selected_candidate=selected,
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


class FakeSessions:
    def __init__(self):
        self.rows = {}
        self.created = []
        self.deleted = []
        self.ids = [SESSION_ID, SESSION_ID_2]

    def get_for_user(self, *, session_id, user_id):
        row = self.rows.get(session_id)
        if row and row.user_id == user_id:
            return row
        return None

    def create_for_user(self, data):
        row_id = self.ids.pop(0) if self.ids else uuid4()
        row = LearningSession(id=row_id, **data)
        self.rows[row.id] = row
        self.created.append(data)
        return row

    def delete_for_user(self, *, session_id, user_id):
        self.deleted.append((session_id, user_id))
        row = self.rows.get(session_id)
        if row and row.user_id == user_id:
            self.rows.pop(session_id, None)


class FakeActivities:
    def __init__(self, *, fail_create=False, fail_update=False):
        self.rows = {}
        self.created = []
        self.materialize_calls = 0
        self.fail_create = fail_create
        self.fail_update = fail_update
        self.ids = [ACTIVITY_ID, ACTIVITY_ID_2]

    def get_by_id(self, activity_id):
        return self.rows.get(activity_id)

    def create_many(self, rows):
        if self.fail_create:
            raise RuntimeError("activity insert failed")
        created = []
        for row in rows:
            row_id = self.ids.pop(0) if self.ids else uuid4()
            activity = SessionActivity(id=row_id, **row)
            self.rows[activity.id] = activity
            self.created.append(row)
            created.append(activity)
        return created

    def update_materialized_payload(self, *, activity_id, prompt_payload, expected_response_payload, status):
        self.materialize_calls += 1
        if self.fail_update:
            return None
        row = self.rows.get(activity_id)
        if row is None:
            return None
        updated = row.model_copy(
            deep=True,
            update={
                "prompt_payload": prompt_payload,
                "expected_response_payload": expected_response_payload,
                "status": status,
            },
        )
        self.rows[activity_id] = updated
        return updated


    def materialize_if_absent(self, *, user_id, activity_id, prompt_payload, expected_response_payload):
        row = self.rows.get(activity_id)
        if row is not None and (row.prompt_payload or row.expected_response_payload is not None):
            return row, False
        return self.update_materialized_payload(
            activity_id=activity_id, prompt_payload=prompt_payload,
            expected_response_payload=expected_response_payload, status="active",
        ), True


class FakeReviewStates:
    def __init__(self, *, version=5, state_id=REVIEW_STATE_ID, user_id=USER_A, review_mode=ReviewMode.CONCEPT_TO_MEANING):
        self.row = initial_review_state(
            user_id=user_id,
            concept_id=CONCEPT_ID,
            review_mode=review_mode,
            due_at=NOW,
        ).model_copy(update={"id": state_id, "version": version})

    def get_for_user(self, *, user_id, concept_id, review_mode):
        if self.row.user_id == user_id and self.row.concept_id == concept_id and self.row.review_mode == review_mode:
            return self.row
        return None


class FakeMaterializations:
    def __init__(self, *, sessions: FakeSessions, activities: FakeActivities):
        self.sessions = sessions
        self.activities = activities
        self.rows = {}
        self.reserve_calls = 0
        self.active_calls = 0
        self.failed_calls = 0
        self.lock = Lock()

    def reserve(self, payload):
        with self.lock:
            self.reserve_calls += 1
            key = (
                payload["user_id"],
                payload["concept_id"],
                payload["review_mode"],
                payload["review_state_id"],
                payload["source_review_state_version"],
            )
            existing = self.rows.get(key)
            if existing is not None:
                return existing.model_copy(update={"created": False})
            session = self.sessions.create_for_user(
                {
                    "user_id": payload["user_id"],
                    "language_code": payload["language_code"],
                    "type": "review",
                    "status": "planned",
                    "goal": payload["goal"],
                    "time_budget_seconds": None,
                }
            )
            activity = self.activities.create_many(
                [
                    {
                        "session_id": str(session.id),
                        "concept_id": payload["concept_id"],
                        "learning_object_id": payload["learning_object_id"],
                        "activity_type": payload["activity_type"],
                        "position": 1,
                        "prompt_payload": {},
                        "expected_response_payload": None,
                        "status": "planned",
                        "review_origin": True,
                        "review_mode": payload["review_mode"],
                        "review_state_id": payload["review_state_id"],
                        "source_review_state_version": payload["source_review_state_version"],
                        "review_provenance_version": payload["goal"]["review_provenance_version"],
                    }
                ]
            )[0]
            reservation = ReviewMaterializationReservation(
                materialization_id=MATERIALIZATION_ID if not self.rows else uuid4(),
                user_id=UUID(payload["user_id"]),
                concept_id=UUID(payload["concept_id"]),
                review_mode=ReviewMode(payload["review_mode"]),
                review_state_id=UUID(payload["review_state_id"]),
                source_review_state_version=payload["source_review_state_version"],
                learning_session_id=session.id,
                session_activity_id=activity.id,
                activity_type=ActivityType(payload["activity_type"]),
                status=ReviewMaterializationStatus.RESERVED,
                created=True,
                metadata={"reservation_version": "review-materialization-reservation-v1"},
            )
            self.rows[key] = reservation
            return reservation

    def mark_active(self, *, materialization_id, user_id, session_activity_id):
        self.active_calls += 1
        for key, row in list(self.rows.items()):
            if (
                row.materialization_id == materialization_id
                and row.user_id == user_id
                and row.session_activity_id == session_activity_id
            ):
                updated = row.model_copy(update={"status": ReviewMaterializationStatus.ACTIVE, "created": False})
                self.rows[key] = updated
                return updated
        raise ValueError("materialization_not_found")

    def mark_failed(self, *, materialization_id, user_id, session_activity_id, reason):
        self.failed_calls += 1
        for key, row in list(self.rows.items()):
            if (
                row.materialization_id == materialization_id
                and row.user_id == user_id
                and row.session_activity_id == session_activity_id
            ):
                status = row.status if row.status == ReviewMaterializationStatus.ACTIVE else ReviewMaterializationStatus.FAILED
                updated = row.model_copy(update={"status": status, "created": False, "metadata": {"last_failure_reason": reason}})
                self.rows[key] = updated
                return updated
        raise ValueError("materialization_not_found")

class FakeLearningObjects:
    def __init__(self, row=None):
        self.row = row or LearningObject(
            id=LO_ID,
            concept_id=CONCEPT_ID,
            video_id=VIDEO_ID,
            transcript_segment_id=SEGMENT_ID,
            evidence_text="I kept putting it off.",
            previous_context="I had homework.",
            next_context="Then I rushed.",
            start_ms=1000,
            end_ms=3000,
            raw_ai_diagnostics={
                "enrichment": {
                    "contextual_meaning": "to delay doing something",
                    "explanation": "The expression means to delay an action.",
                }
            },
        )
        self.upserts = 0

    def get_by_id(self, learning_object_id):
        return self.row if self.row and learning_object_id == self.row.id else None


class FakeConcepts:
    def __init__(self):
        self.upserts = 0
        self.row = Concept(
            id=CONCEPT_ID,
            language_code="en",
            type=ConceptType.PHRASAL_VERB,
            canonical_text="put something off",
            normalized_text="put something off",
            sense_key="to delay doing something",
        )
        self.rows = {self.row.id: self.row}

    def get_by_id(self, concept_id):
        return self.rows.get(concept_id)


class FakeSegments:
    def __init__(self, row=None):
        self.row = row or TranscriptSegment(
            id=SEGMENT_ID,
            transcript_id=TRANSCRIPT_ID,
            sequence_number=3,
            start_ms=1000,
            end_ms=3000,
            text="I kept putting it off.",
        )
        self.upserts = 0

    def get_by_id(self, segment_id):
        return self.row if self.row and segment_id == self.row.id else None


class FakeTranscripts:
    def __init__(self):
        self.row = VideoTranscript(id=TRANSCRIPT_ID, video_id=VIDEO_ID, language_code="en", is_original=True)

    def get_by_id(self, transcript_id):
        return self.row if transcript_id == self.row.id else None


class FakeVideos:
    def __init__(self, row=None):
        self.row = row or Video(
            id=VIDEO_ID,
            source="youtube",
            external_video_id="yt-123",
            original_language_code="en",
            title="Test video",
            duration_ms=60000,
        )

    def get_by_id(self, video_id):
        return self.row if self.row and video_id == self.row.id else None


class FakeTranslations:
    def __init__(self, language_code="en"):
        self.upserts = 0
        self.row = SegmentTranslation(
            transcript_segment_id=SEGMENT_ID,
            language_code=language_code,
            text="Tôi cứ trì hoãn việc đó." if language_code == "vi" else "I kept putting it off.",
            source="caption_track",
        )

    def get_by_segment_language(self, transcript_segment_id, language_code):
        if transcript_segment_id == self.row.transcript_segment_id and language_code == self.row.language_code:
            return self.row
        return None


class FakeRomanizations:
    def __init__(self):
        self.upserts = 0
        self.rows = [
            SegmentRomanization(
                transcript_segment_id=SEGMENT_ID,
                romanization_system_id=ROMANIZATION_SYSTEM_ID,
                text="I kept putting it off.",
            )
        ]

    def list_for_segment(self, transcript_segment_id):
        return [row for row in self.rows if row.transcript_segment_id == transcript_segment_id]


class FakeLanguagePreferences:
    def get_by_language_for_user(self, *, user_id, language_code):
        if user_id != USER_A or language_code != "en":
            return None
        return UserLanguagePreference(
            user_id=user_id,
            language_code=language_code,
            support_language_code="vi",
            is_primary=True,
        )


class CountingValidationService(ActivityValidationService):
    def __init__(self, *, generation_service):
        super().__init__(generation_service=generation_service)
        self.calls = 0

    def validate(self, current_user_arg, session_activity_id, generated_activity):
        self.calls += 1
        return super().validate(current_user_arg, session_activity_id, generated_activity)


class CountingPersistenceService(ActivityPersistenceService):
    def __init__(self, *, generation_service, activities):
        super().__init__(generation_service=generation_service, activities=activities)
        self.calls = 0

    def persist(self, current_user_arg, session_activity_id, request):
        self.calls += 1
        return super().persist(current_user_arg, session_activity_id, request)


class CountingExecutionService(ExecutionDeliveryService):
    def __init__(self, *, generation_service):
        super().__init__(generation_service=generation_service)
        self.calls = 0

    def get_execution(self, current_user_arg, session_activity_id):
        self.calls += 1
        return super().get_execution(current_user_arg, session_activity_id)


class FakeAssessmentRepository:
    inserts = 0

    def insert(self, data):
        self.inserts += 1
        raise AssertionError("review materialization must not create assessments")


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


def make_materialization_service(*, review_mode=ReviewMode.CONCEPT_TO_MEANING, fail_update=False, segment=None):
    sessions = FakeSessions()
    activities = FakeActivities(fail_update=fail_update)
    review_states = FakeReviewStates(review_mode=review_mode)
    materializations = FakeMaterializations(sessions=sessions, activities=activities)
    provider_response = valid_mcq_output(options=["delay", "finish", "lose", "repeat"])
    if review_mode == ReviewMode.MEANING_TO_CONCEPT:
        provider_response = valid_cloze_output()
    provider = FakeLLMProvider(responses=[provider_response] * 5)
    learning_object = FakeLearningObjects()
    if review_mode in {ReviewMode.TEXT_TO_MEANING, ReviewMode.PRODUCTION_PROMPT}:
        learning_object.row = learning_object.row.model_copy(
            update={
                "evidence_text": "putting it off",
                "raw_ai_diagnostics": {
                    "enrichment": {
                        "source_language_code": "en",
                        "target_language_code": "vi",
                        "contextual_meaning": "trì hoãn việc gì đó",
                        "translation": "Tôi cứ trì hoãn việc đó.",
                    }
                },
            }
        )
    generation = ActivityGenerationService(
        sessions=sessions,
        activities=activities,
        learning_objects=learning_object,
        concepts=FakeConcepts(),
        transcript_segments=FakeSegments(segment),
        transcripts=FakeTranscripts(),
        videos=FakeVideos(),
        translations=FakeTranslations("vi" if review_mode in {ReviewMode.TEXT_TO_MEANING, ReviewMode.PRODUCTION_PROMPT} else "en"),
        romanizations=FakeRomanizations(),
        language_preferences=FakeLanguagePreferences(),
        generator=CompositeActivityGenerator(
            deterministic=DeterministicActivityGenerator(),
            ai=AIActivityGenerator(provider=provider, max_retries=0),
        ),
    )
    validation = CountingValidationService(generation_service=generation)
    persistence = CountingPersistenceService(generation_service=generation, activities=activities)
    execution = CountingExecutionService(generation_service=generation)
    mapper = ReviewActivityMapper(context_resolver=FakeContextResolver(context_result(review_mode=review_mode)))
    service = ReviewActivityMaterializationService(
        mapper=mapper,
        sessions=sessions,
        activities=activities,
        review_states=review_states,
        materializations=materializations,
        generation_service=generation,
        validation_service=validation,
        persistence_service=persistence,
        execution_service=execution,
    )
    return service, {
        "sessions": sessions,
        "activities": activities,
        "review_states": review_states,
        "materializations": materializations,
        "generation": generation,
        "validation": validation,
        "persistence": persistence,
        "execution": execution,
        "provider": provider,
    }


def materialize(review_mode=ReviewMode.CONCEPT_TO_MEANING):
    service, parts = make_materialization_service(review_mode=review_mode)
    result = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=review_mode)
    return result, parts


def serialized(result: ActivityExecutionResult) -> str:
    return str(result.model_dump(mode="json"))


def assert_no_answer_leakage(result: ActivityExecutionResult):
    body = serialized(result)
    for forbidden in [
        "correct_option",
        "correct_option_text",
        "expected_answer",
        "expected_response",
        "target_span",
        "validator",
        "raw_ai_diagnostics",
        "prompt_version",
        "model",
        "provenance",
    ]:
        assert forbidden not in body


def test_concept_to_meaning_materializes_validated_executable_mcq():
    result, parts = materialize(ReviewMode.CONCEPT_TO_MEANING)

    activity = parts["activities"].rows[ACTIVITY_ID]
    session = parts["sessions"].rows[SESSION_ID]
    assert result.status == "ready"
    assert result.activity.activity_type == ActivityType.MCQ
    assert result.activity.execution.options == ["delay", "finish", "lose", "repeat"]
    assert session.user_id == USER_A
    assert session.type == "review"
    assert session.goal["origin"] == "review"
    assert session.goal["review_mode"] == "concept_to_meaning"
    assert session.goal["review_provenance_version"] == REVIEW_PROVENANCE_VERSION
    assert session.goal["source_review_state_id"] == str(REVIEW_STATE_ID)
    assert session.goal["source_review_state_version"] == 5
    assert activity.status == "active"
    assert activity.activity_type == ActivityType.MCQ
    assert activity.concept_id == CONCEPT_ID
    assert activity.learning_object_id == LO_ID
    assert parts["validation"].calls == 1
    assert parts["persistence"].calls == 1
    assert parts["execution"].calls == 1
    assert parts["activities"].materialize_calls == 1
    assert_no_answer_leakage(result)


def test_meaning_to_concept_materializes_validated_executable_contextual_cloze():
    result, parts = materialize(ReviewMode.MEANING_TO_CONCEPT)

    session = parts["sessions"].rows[SESSION_ID]
    activity = parts["activities"].rows[ACTIVITY_ID]
    assert result.status == "ready"
    assert result.activity.activity_type == ActivityType.CLOZE
    assert result.activity.execution.cloze_text == "I kept ______ it off."
    assert session.goal["origin"] == "review"
    assert session.goal["review_mode"] == "meaning_to_concept"
    assert session.goal["semantic_note"] == "meaning_to_concept_v1_is_source_grounded_contextual_recall"
    assert activity.status == "active"
    assert activity.expected_response_payload["answer"] == "putting"


def test_audio_to_text_materializes_validated_executable_dictation_with_safe_audio():
    result, parts = materialize(ReviewMode.AUDIO_TO_TEXT)

    activity = next(iter(parts["activities"].rows.values()))
    assert result.status == "ready"
    assert result.activity.activity_type == ActivityType.DICTATION
    assert result.activity.execution.audio.kind.value == "source_media_window"
    assert result.activity.execution.audio.provider == "youtube"
    assert result.activity.execution.audio.external_video_id == "yt-123"
    assert result.activity.execution.audio.start_ms == 1000
    assert result.activity.execution.audio.end_ms == 3000
    assert activity.review_origin is True
    assert activity.review_mode == ReviewMode.AUDIO_TO_TEXT.value
    assert activity.review_state_id == REVIEW_STATE_ID
    assert activity.source_review_state_version == 5
    assert activity.expected_response_payload["text"] == "I kept putting it off."
    assert "I kept putting it off." not in serialized(result)
    assert "expected_response_payload" not in serialized(result)
    assert parts["validation"].calls == 1
    assert parts["persistence"].calls == 1
    assert_no_answer_leakage(result)


def test_text_to_meaning_materializes_target_focused_translation_with_explicit_provenance():
    result, parts = materialize(ReviewMode.TEXT_TO_MEANING)

    activity = parts["activities"].rows[ACTIVITY_ID]
    session = parts["sessions"].rows[SESSION_ID]
    assert result.status == "ready"
    assert result.activity.activity_type == ActivityType.TRANSLATION
    assert result.activity.execution.instruction == "Translate the highlighted expression as it is used here."
    assert result.activity.execution.source_text == "I kept putting it off."
    assert result.activity.execution.target_text == "putting it off"
    assert result.activity.execution.response_language == "vi"
    assert activity.review_origin is True
    assert activity.review_mode == ReviewMode.TEXT_TO_MEANING.value
    assert activity.review_state_id == REVIEW_STATE_ID
    assert activity.source_review_state_version == 5
    assert activity.review_provenance_version == REVIEW_PROVENANCE_VERSION
    assert session.goal["semantic_note"] == "text_to_meaning_v1_is_target_focused_contextual_translation"
    assert "trì hoãn việc gì đó" not in serialized(result)
    assert "Tôi cứ trì hoãn việc đó." not in serialized(result)
    assert "semantic_target" not in serialized(result)
    assert_no_answer_leakage(result)


def test_text_to_meaning_materialization_fails_closed_without_support_language():
    service, parts = make_materialization_service(review_mode=ReviewMode.TEXT_TO_MEANING)

    class MissingSupportLanguage:
        def get_by_language_for_user(self, *, user_id, language_code):
            return UserLanguagePreference(
                user_id=user_id,
                language_code=language_code,
                support_language_code=None,
                is_primary=True,
            )

    parts["generation"].language_preferences = MissingSupportLanguage()

    with pytest.raises(ReviewActivityMaterializationError, match="Reservation retained for retry"):
        service.materialize_for_identity(
            current_user(),
            concept_id=CONCEPT_ID,
            review_mode=ReviewMode.TEXT_TO_MEANING,
        )

    activity = parts["activities"].rows[ACTIVITY_ID]
    assert activity.activity_type == ActivityType.TRANSLATION
    assert activity.status == "planned"
    assert parts["materializations"].failed_calls == 1
    assert parts["validation"].calls == 0
    assert parts["persistence"].calls == 0


def test_production_prompt_materializes_safe_sentence_build_with_review_provenance():
    result, parts = materialize(ReviewMode.PRODUCTION_PROMPT)

    activity = parts["activities"].rows[ACTIVITY_ID]
    session = parts["sessions"].rows[SESSION_ID]
    assert result.status == "ready"
    assert result.activity.activity_type == ActivityType.SENTENCE_BUILD
    assert result.activity.execution.target_expression == "put something off"
    assert result.activity.execution.meaning_hint == "trì hoãn việc gì đó"
    assert result.activity.execution.response_language == "en"
    assert activity.review_origin is True
    assert activity.review_mode == ReviewMode.PRODUCTION_PROMPT.value
    assert activity.review_state_id == REVIEW_STATE_ID
    assert activity.source_review_state_version == 5
    assert activity.review_provenance_version == REVIEW_PROVENANCE_VERSION
    assert session.goal["semantic_note"] == "production_prompt_v1_is_independent_concept_production"
    assert "I kept putting it off." not in serialized(result)
    assert "semantic_target" not in serialized(result)
    assert "reference_usage" not in serialized(result)
    assert_no_answer_leakage(result)


def test_production_prompt_materialization_fails_closed_without_trusted_meaning():
    service, parts = make_materialization_service(review_mode=ReviewMode.PRODUCTION_PROMPT)
    learning_object = parts["generation"].learning_objects.row
    parts["generation"].learning_objects.row = learning_object.model_copy(
        update={"raw_ai_diagnostics": {}}
    )

    with pytest.raises(ReviewActivityMaterializationError, match="Reservation retained for retry"):
        service.materialize_for_identity(
            current_user(),
            concept_id=CONCEPT_ID,
            review_mode=ReviewMode.PRODUCTION_PROMPT,
        )

    activity = parts["activities"].rows[ACTIVITY_ID]
    assert activity.activity_type == ActivityType.SENTENCE_BUILD
    assert activity.status == "planned"
    assert parts["validation"].calls == 0
    assert parts["persistence"].calls == 0
    assert parts["provider"].calls == 0


def test_unsupported_review_modes_fail_closed_without_executable_activity():
    review_mode = ReviewMode.SHADOWING_PROMPT
    service, parts = make_materialization_service(review_mode=review_mode)

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=review_mode)

    assert parts["sessions"].rows == {}
    assert parts["activities"].rows == {}
    assert parts["validation"].calls == 0
    assert parts["persistence"].calls == 0
    assert parts["provider"].calls == 0


def test_user_isolation_rejects_cross_user_review_candidate_before_writes():
    sessions = FakeSessions()
    activities = FakeActivities()
    generation = ActivityGenerationService(
        sessions=sessions,
        activities=activities,
        learning_objects=FakeLearningObjects(),
        concepts=FakeConcepts(),
        transcript_segments=FakeSegments(),
        transcripts=FakeTranscripts(),
        generator=AIActivityGenerator(provider=FakeLLMProvider(responses=[valid_mcq_output()]), max_retries=0),
    )
    mapper = ReviewActivityMapper(context_resolver=FakeContextResolver(context_result(user_id=USER_B)))
    service = ReviewActivityMaterializationService(
        mapper=mapper,
        sessions=sessions,
        activities=activities,
        review_states=FakeReviewStates(review_mode=ReviewMode.CONCEPT_TO_MEANING),
        materializations=FakeMaterializations(sessions=sessions, activities=activities),
        generation_service=generation,
        validation_service=ActivityValidationService(generation_service=generation),
        persistence_service=ActivityPersistenceService(generation_service=generation, activities=activities),
        execution_service=ExecutionDeliveryService(generation_service=generation),
    )

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(USER_A), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert sessions.rows == {}
    assert activities.rows == {}


def test_materialization_uses_server_resolved_identity_and_context_without_reselection():
    result, parts = materialize(ReviewMode.CONCEPT_TO_MEANING)

    session = parts["sessions"].created[0]
    activity = parts["activities"].created[0]
    assert session["user_id"] == str(USER_A)
    assert session["language_code"] == "en"
    assert activity["concept_id"] == str(CONCEPT_ID)
    assert activity["learning_object_id"] == str(LO_ID)
    assert activity["activity_type"] == "mcq"
    assert result.metadata["source_grounding"] == "preserved_from_review_context"


def test_generation_failure_retains_reserved_review_session_and_activity_for_retry():
    empty_segment = TranscriptSegment(
        id=SEGMENT_ID,
        transcript_id=TRANSCRIPT_ID,
        sequence_number=3,
        start_ms=1000,
        end_ms=3000,
        text="   ",
    )
    service, parts = make_materialization_service(segment=empty_segment)

    with pytest.raises(ReviewActivityMaterializationError) as exc:
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert "Reservation retained for retry" in str(exc.value)
    assert parts["sessions"].rows[SESSION_ID].status == "planned"
    assert parts["sessions"].deleted == []
    assert parts["activities"].rows[ACTIVITY_ID].status == "planned"
    assert parts["activities"].materialize_calls == 0
    assert parts["materializations"].failed_calls == 1


def test_validation_failure_retains_reservation_without_persisting_payload():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    original_validate = parts["validation"].validate

    def reject(current_user_arg, session_activity_id, generated_activity):
        result = original_validate(current_user_arg, session_activity_id, generated_activity)
        return result.model_copy(update={"validated_activity": None, "status": "rejected", "reasons": ["forced"]})

    parts["validation"].validate = reject

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert parts["sessions"].rows[SESSION_ID].status == "planned"
    assert parts["sessions"].deleted == []
    assert parts["activities"].rows[ACTIVITY_ID].status == "planned"
    assert parts["activities"].materialize_calls == 0
    assert parts["materializations"].failed_calls == 1


def test_persistence_failure_retains_reservation_and_does_not_return_executable_activity():
    service, parts = make_materialization_service(fail_update=True)

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert parts["sessions"].rows[SESSION_ID].status == "planned"
    assert parts["sessions"].deleted == []
    assert parts["activities"].rows[ACTIVITY_ID].status == "planned"
    assert parts["activities"].materialize_calls == 1
    assert parts["materializations"].failed_calls == 1


def test_active_retry_reuses_same_execution_unit_without_regeneration():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)

    first = service.materialize_for_identity(
        current_user(),
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )
    second = service.materialize_for_identity(
        current_user(),
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert first.activity.session_activity_id == ACTIVITY_ID
    assert second.activity.session_activity_id == ACTIVITY_ID
    assert len(parts["sessions"].rows) == 1
    assert len(parts["activities"].rows) == 1
    assert len(parts["materializations"].rows) == 1
    assert parts["provider"].calls == 1
    assert parts["validation"].calls == 1
    assert parts["persistence"].calls == 1
    assert parts["materializations"].reserve_calls == 2
    assert second.metadata["reservation_status"] == "active"


def test_concurrent_same_opportunity_converges_to_one_session_activity():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: service.materialize_for_identity(
                    current_user(),
                    concept_id=CONCEPT_ID,
                    review_mode=ReviewMode.CONCEPT_TO_MEANING,
                ),
                range(2),
            )
        )

    assert {result.activity.session_activity_id for result in results} == {ACTIVITY_ID}
    assert len(parts["sessions"].rows) == 1
    assert len(parts["activities"].rows) == 1
    assert len(parts["materializations"].rows) == 1


def test_interrupted_reserved_materialization_retries_same_session_activity():
    empty_segment = TranscriptSegment(
        id=SEGMENT_ID,
        transcript_id=TRANSCRIPT_ID,
        sequence_number=3,
        start_ms=1000,
        end_ms=3000,
        text="   ",
    )
    service, parts = make_materialization_service(segment=empty_segment)

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    parts["generation"].transcript_segments.row = TranscriptSegment(
        id=SEGMENT_ID,
        transcript_id=TRANSCRIPT_ID,
        sequence_number=3,
        start_ms=1000,
        end_ms=3000,
        text="I kept putting it off.",
    )
    result = service.materialize_for_identity(
        current_user(),
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )

    assert result.status == "ready"
    assert result.activity.session_activity_id == ACTIVITY_ID
    assert len(parts["sessions"].rows) == 1
    assert len(parts["activities"].rows) == 1
    assert parts["materializations"].failed_calls == 1
    assert parts["materializations"].active_calls == 1


def test_validation_failure_retry_uses_same_reserved_activity():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    original_validate = parts["validation"].validate

    def reject_once(current_user_arg, session_activity_id, generated_activity):
        parts["validation"].validate = original_validate
        result = original_validate(current_user_arg, session_activity_id, generated_activity)
        return result.model_copy(update={"validated_activity": None, "status": "rejected", "reasons": ["forced"]})

    parts["validation"].validate = reject_once

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    result = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert result.activity.session_activity_id == ACTIVITY_ID
    assert len(parts["sessions"].rows) == 1
    assert len(parts["activities"].rows) == 1


def test_persistence_failure_retry_uses_same_reserved_activity():
    service, parts = make_materialization_service(fail_update=True)

    with pytest.raises(ReviewActivityMaterializationError):
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    parts["activities"].fail_update = False
    result = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert result.activity.session_activity_id == ACTIVITY_ID
    assert len(parts["sessions"].rows) == 1
    assert len(parts["activities"].rows) == 1


def test_execution_delivery_failure_keeps_active_materialization_for_retry():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    original_get_execution = parts["execution"].get_execution

    def fail_once(current_user_arg, session_activity_id):
        parts["execution"].get_execution = original_get_execution
        raise RuntimeError("delivery failed")

    parts["execution"].get_execution = fail_once

    with pytest.raises(ReviewActivityMaterializationError) as exc:
        service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert "Reservation retained for retry" not in str(exc.value)
    assert parts["sessions"].deleted == []
    assert parts["activities"].rows[ACTIVITY_ID].status == "active"
    assert next(iter(parts["materializations"].rows.values())).status == ReviewMaterializationStatus.ACTIVE
    result = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    assert result.activity.session_activity_id == ACTIVITY_ID
    assert parts["provider"].calls == 1


def test_future_review_state_version_creates_new_legitimate_materialization():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)

    first = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    parts["review_states"].row = parts["review_states"].row.model_copy(update={"version": 6})
    second = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert first.activity.session_activity_id == ACTIVITY_ID
    assert second.activity.session_activity_id == ACTIVITY_ID_2
    assert len(parts["materializations"].rows) == 2
    assert len(parts["sessions"].rows) == 2
    assert len(parts["activities"].rows) == 2


def test_reserved_source_version_is_provenance_not_stale_execution_gate():
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)

    result = service.materialize_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    parts["review_states"].row = parts["review_states"].row.model_copy(update={"version": 6})
    execution = parts["execution"].get_execution(current_user(), result.activity.session_activity_id)

    assert execution.status == "ready"
    assert result.metadata["source_review_state_version"] == 5


def test_materialization_does_not_mutate_learning_state_or_fsrs():
    result, parts = materialize(ReviewMode.CONCEPT_TO_MEANING)

    assert result.status == "ready"
    assert "attempt" not in serialized(result).casefold()
    assert "assessment" not in serialized(result).casefold()
    assert "mastery" not in serialized(result).casefold()
    assert "skill" not in serialized(result).casefold()
    assert "fsrs" not in serialized(result).casefold()
    assert parts["provider"].calls == 1


class FakeEndpointService:
    def __init__(self):
        self.last_user = None
        self.last_concept_id = None
        self.last_review_mode = None

    def materialize_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.last_user = current_user_arg
        self.last_concept_id = concept_id
        self.last_review_mode = review_mode
        return ActivityExecutionResult(
            status="ready",
            activity=None,
            metadata={
                "round": "5G-10E-3",
                "materialization_version": REVIEW_ACTIVITY_MATERIALIZATION_VERSION,
            },
        )


def test_materialization_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.post(f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/concept_to_meaning/materialize")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_materialization_endpoint_uses_current_user_and_ignores_client_overrides():
    app.dependency_overrides.clear()


def test_materialization_route_factory_wires_reservation_repository():
    source = Path("app/api/routers/v3_learner.py").read_text()

    assert "ReviewMaterializationRepository(supabase_service)" in source
    assert "review_states=ReviewStateRepository(supabase_service)" in source
    assert "materializations=ReviewMaterializationRepository(supabase_service)" in source
    fake = FakeEndpointService()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_activity_materialization_service] = lambda: fake
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/concept_to_meaning/materialize"
        f"?user_id={USER_B}&activity_type=dictation&learning_object_id={uuid4()}"
        "&expected_answer=hacked&correct_option=2&score=1&review_rating=easy&language=ja",
        json={
            "user_id": str(USER_B),
            "activity_type": "dictation",
            "learning_object_id": str(uuid4()),
            "expected_response_payload": {"answer": "hacked"},
            "score": 1,
            "review_rating": "easy",
        },
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.last_user.id == USER_A
    assert fake.last_concept_id == CONCEPT_ID
    assert fake.last_review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert "hacked" not in str(response.json())
    app.dependency_overrides.clear()


def test_materialization_endpoint_rejects_invalid_token():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(fail=True)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/concept_to_meaning/materialize",
        headers={"Authorization": "Bearer expired"},
    )

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_materialization_route_is_registered():
    paths = {route.path for route in app.routes}

    assert "/api/v1/v3/learner/me/review-candidates/{concept_id}/{review_mode}/materialize" in paths


def test_review_materialization_write_path_is_limited_to_session_activity_materialization():
    source = Path("app/domain/services/review_activity_materialization.py").read_text()

    assert "create_for_user" not in source
    assert "create_many" not in source
    assert "delete_for_user" not in source
    assert "materializations.reserve" in source
    assert "materializations.mark_active" in source
    assert "materializations.mark_failed" in source
    assert "generation_service.generate" in source
    assert "validation_service.validate" in source
    assert "persistence_service.persist" in source
    assert "execution_service.get_execution" in source
    assert "AttemptRepository" not in source
    assert "AssessmentRepository" not in source
    assert "ConceptMasteryRepository" not in source
    assert "LearnerSkillStateRepository" not in source
    assert "ReviewStateRepository" in source
    assert "ReviewEventRepository" not in source
    assert "ReviewScheduler" not in source
    assert "FSRSAdapter" not in source
    assert ".upsert" not in source
    assert "public." not in source
    assert "legacy" not in source.casefold()
    assert "neo4j" not in source.casefold()
    assert "mobile" not in source.casefold()


def test_no_parallel_review_generator_was_introduced():
    source = Path("app/domain/services/review_activity_materialization.py").read_text()

    assert "ReviewActivityGenerator" not in source
    assert "AIActivityGenerator" not in source
    assert "DeterministicActivityGenerator" not in source
    assert "LLMProvider" not in source


def test_static_review_materialization_migration_defines_server_owned_opportunity_identity():
    sql = Path("supabase/migrations/032_review_materialization_reservation.sql").read_text()

    assert "create table if not exists v3.review_materializations" in sql
    assert "source_review_state_version integer not null" in sql
    assert "review_materializations_opportunity_unique unique" in sql
    assert "user_id,\n    concept_id,\n    review_mode,\n    review_state_id,\n    source_review_state_version" in sql
    assert "references v3.learning_sessions(id)" in sql
    assert "references v3.session_activities(id)" in sql
    assert "alter table v3.review_materializations enable row level security" in sql
    assert "to authenticated\n  using ((select auth.uid()) = user_id)" in sql
    assert "create or replace function v3.reserve_review_materialization(p_payload jsonb)" in sql
    assert "security invoker" in sql
    assert "set search_path = v3, extensions" in sql
    assert "grant execute on function v3.reserve_review_materialization(jsonb) to service_role" in sql
    assert "rs.version = v_source_review_state_version" in sql
    assert "type,\n    status,\n    goal" in sql
    assert "activity_type,\n    position,\n    prompt_payload" in sql
    assert "mark_review_materialization_active" in sql
    assert "mark_review_materialization_failed" in sql
    assert "security definer" not in sql.casefold()

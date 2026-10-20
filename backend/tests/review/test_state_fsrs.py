from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.review import get_review_state_service
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.knowledge import Concept, ConceptType
from app.modules.review.domain.models import (
    FSRSState,
    ReviewEvent,
    ReviewMode,
    ReviewRating,
    ReviewState,
    fsrs_library_info,
    initial_review_state,
    serialize_review_event_for_insert,
    serialize_review_state_for_insert,
)
from app.modules.review.application.state import ReviewStateError, ReviewStateService
from app.main import app
from app.modules.review.infrastructure.review_events import ReviewEventRepository
from app.modules.review.infrastructure.review_states import ReviewStateRepository


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_ID = UUID("33333333-3333-3333-3333-333333333333")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


class FakeConcepts:
    def __init__(self):
        self.rows = {
            CONCEPT_ID: Concept(
                id=CONCEPT_ID,
                language_code="en",
                type=ConceptType.VOCABULARY,
                canonical_text="defer",
                normalized_text="defer",
                sense_key="to postpone an action",
            )
        }

    def get_by_id(self, concept_id):
        return self.rows.get(concept_id)


class FakeReviewStates:
    def __init__(self):
        self.rows = {}
        self.created = []

    def get_for_user(self, *, user_id, concept_id, review_mode=ReviewMode.CONCEPT_TO_MEANING):
        return self.rows.get((user_id, concept_id, review_mode))

    def create_initial_for_user(self, *, user_id, concept_id, review_mode=ReviewMode.CONCEPT_TO_MEANING, due_at=None):
        state = initial_review_state(user_id=user_id, concept_id=concept_id, review_mode=review_mode, due_at=due_at)
        self.rows[(user_id, concept_id, review_mode)] = state
        self.created.append(state)
        return state


def make_service():
    states = FakeReviewStates()
    return ReviewStateService(review_states=states, concepts=FakeConcepts()), states


def test_review_state_identity_includes_user_concept_and_review_mode():
    due = datetime(2026, 1, 1, tzinfo=UTC)
    state = ReviewState(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.AUDIO_TO_TEXT,
        due_at=due,
        fsrs_state=FSRSState.NEW,
    )

    assert state.user_id == USER_A
    assert state.concept_id == CONCEPT_ID
    assert state.review_mode == ReviewMode.AUDIO_TO_TEXT
    assert state.state == FSRSState.NEW


def test_initial_review_state_is_conservative_and_not_fake_mature_state():
    state = initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID)

    assert state.state == FSRSState.NEW
    assert state.review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert state.reps == 0
    assert state.lapses == 0
    assert state.elapsed_days == 0
    assert state.scheduled_days == 0
    assert state.stability == 0
    assert state.difficulty == 0
    assert state.last_reviewed_at is None
    assert state.due_at.tzinfo is not None


@pytest.mark.parametrize(
    "field,value",
    [
        ("stability", -0.1),
        ("difficulty", -0.1),
        ("difficulty", 10.1),
        ("elapsed_days", -1),
        ("scheduled_days", -1),
        ("reps", -1),
        ("lapses", -1),
    ],
)
def test_fsrs_field_ranges_are_validated(field, value):
    data = {
        "user_id": USER_A,
        "concept_id": CONCEPT_ID,
        "review_mode": ReviewMode.CONCEPT_TO_MEANING,
        "due_at": datetime.now(UTC),
        field: value,
    }

    with pytest.raises(ValidationError):
        ReviewState(**data)


def test_new_review_state_rejects_existing_review_history_fields():
    with pytest.raises(ValidationError):
        ReviewState(
            user_id=USER_A,
            concept_id=CONCEPT_ID,
            review_mode=ReviewMode.CONCEPT_TO_MEANING,
            due_at=datetime.now(UTC),
            fsrs_state=FSRSState.NEW,
            reps=1,
        )
    with pytest.raises(ValidationError):
        ReviewState(
            user_id=USER_A,
            concept_id=CONCEPT_ID,
            review_mode=ReviewMode.CONCEPT_TO_MEANING,
            due_at=datetime.now(UTC),
            fsrs_state=FSRSState.NEW,
            last_reviewed_at=datetime.now(UTC),
        )


def test_review_state_service_uses_current_user_and_does_not_accept_client_user_id():
    service, states = make_service()
    states.rows[(USER_A, CONCEPT_ID, ReviewMode.CONCEPT_TO_MEANING)] = initial_review_state(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
    )
    states.rows[(USER_B, CONCEPT_ID, ReviewMode.CONCEPT_TO_MEANING)] = ReviewState(
        user_id=USER_B,
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
        due_at=datetime.now(UTC) + timedelta(days=10),
        fsrs_state=FSRSState.REVIEW,
        stability=9,
        difficulty=3,
        elapsed_days=2,
        scheduled_days=10,
        reps=5,
        lapses=0,
    )

    result = service.get_for_concept(current_user(USER_A), concept_id=CONCEPT_ID)

    assert result.user_id == USER_A
    assert result.review_state.user_id == USER_A
    assert result.review_state.reps == 0


def test_review_mode_identity_allows_multiple_scheduling_contexts():
    service, states = make_service()
    states.rows[(USER_A, CONCEPT_ID, ReviewMode.CONCEPT_TO_MEANING)] = initial_review_state(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )
    states.rows[(USER_A, CONCEPT_ID, ReviewMode.AUDIO_TO_TEXT)] = ReviewState(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.AUDIO_TO_TEXT,
        due_at=datetime.now(UTC) + timedelta(days=2),
        fsrs_state=FSRSState.LEARNING,
    )

    meaning = service.get_for_concept(
        current_user(USER_A),
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
    )
    audio = service.get_for_concept(
        current_user(USER_A),
        concept_id=CONCEPT_ID,
        review_mode=ReviewMode.AUDIO_TO_TEXT,
    )

    assert meaning.review_state.review_mode == ReviewMode.CONCEPT_TO_MEANING
    assert audio.review_state.review_mode == ReviewMode.AUDIO_TO_TEXT


def test_initialize_review_state_is_idempotent_and_server_owned():
    service, states = make_service()
    due_at = datetime(2026, 1, 2, tzinfo=UTC)

    first = service.initialize_for_concept(current_user(USER_A), concept_id=CONCEPT_ID, due_at=due_at)
    second = service.initialize_for_concept(current_user(USER_A), concept_id=CONCEPT_ID, due_at=due_at + timedelta(days=1))

    assert first == second
    assert first.user_id == USER_A
    assert first.due_at == due_at
    assert len(states.created) == 1


def test_missing_concept_fails_closed_without_creating_review_state():
    service, states = make_service()

    with pytest.raises(ReviewStateError):
        service.initialize_for_concept(current_user(USER_A), concept_id=uuid4())

    assert states.created == []


def test_transition_execution_fails_explicitly_in_5g9a():
    service, states = make_service()
    states.rows[(USER_A, CONCEPT_ID, ReviewMode.CONCEPT_TO_MEANING)] = initial_review_state(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
    )

    with pytest.raises(ReviewStateError, match="not implemented"):
        service.preview_transition(
            current_user(USER_A),
            concept_id=CONCEPT_ID,
            rating=ReviewRating.GOOD,
        )


def test_review_state_is_separate_from_concept_mastery_fields():
    fields = set(ReviewState.model_fields)

    assert "overall" not in fields
    assert "recognition" not in fields
    assert "comprehension" not in fields
    assert "listening" not in fields
    assert "recall" not in fields
    assert "production" not in fields
    assert "speaking" not in fields
    assert "confidence" not in fields
    assert "sample_count" not in fields
    assert "last_assessed_at" not in fields


def test_review_state_is_separate_from_attempt_and_assessment_payloads():
    fields = set(ReviewState.model_fields)

    assert "response_payload" not in fields
    assert "feedback" not in fields
    assert "overall_score" not in fields
    assert "raw_ai_diagnostics" not in fields
    assert "assessor_type" not in fields


def test_review_event_is_append_only_and_rejects_answer_prompt_leakage():
    event = ReviewEvent(
        review_state_id=uuid4(),
        assessment_id=uuid4(),
        attempt_id=uuid4(),
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
        rating=ReviewRating.GOOD,
        previous_scheduling_state={"fsrs_state": "new", "reps": 0},
        resulting_scheduling_state={"fsrs_state": "learning", "reps": 1},
        reviewed_at=datetime.now(UTC),
    )

    payload = serialize_review_event_for_insert(event)

    assert payload["rating"] == 3
    assert "review_state_id" in payload
    assert "answer" not in payload["previous_scheduling_state"]
    with pytest.raises(ValidationError):
        ReviewEvent(
            review_state_id=uuid4(),
            assessment_id=uuid4(),
            review_mode=ReviewMode.CONCEPT_TO_MEANING,
            rating=ReviewRating.GOOD,
            previous_scheduling_state={"prompt": "hidden"},
            resulting_scheduling_state={"fsrs_state": "review"},
            reviewed_at=datetime.now(UTC),
        )


def test_fsrs_dependency_is_versioned_and_execution_is_scheduler_owned():
    info = fsrs_library_info()

    assert info.package_name == "fsrs"
    assert info.selected_version == "6.3.1"
    assert info.installed_version == "6.3.1"
    assert info.execution_enabled is True


class Result:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def select(self, value):
        self.calls.append(("select", value))
        return self

    def eq(self, field, value):
        self.calls.append(("eq", field, value))
        return self

    def lte(self, field, value):
        self.calls.append(("lte", field, value))
        return self

    def order(self, field, **kwargs):
        self.calls.append(("order", field, kwargs))
        return self

    def limit(self, value):
        self.calls.append(("limit", value))
        return self

    def insert(self, payload):
        self.calls.append(("insert", payload))
        self.data = [{**payload, "id": str(uuid4())}]
        return self

    def execute(self):
        return Result(self.data)


class FakeSupabaseClient:
    def __init__(self, data=None):
        self.data = data or []
        self.schema_name = None
        self.table_name = None
        self.query = None

    def schema(self, name):
        self.schema_name = name
        return self

    def table(self, name):
        self.table_name = name
        self.query = FakeQuery(self.data)
        return self.query


def test_review_state_repository_targets_v3_and_scopes_identity():
    row = serialize_review_state_for_insert(initial_review_state(user_id=USER_A, concept_id=CONCEPT_ID))
    row["id"] = str(uuid4())
    client = FakeSupabaseClient([row])
    repo = ReviewStateRepository(client)

    state = repo.get_for_user(user_id=USER_A, concept_id=CONCEPT_ID, review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert client.schema_name == "v3"
    assert client.table_name == "review_states"
    assert ("eq", "user_id", str(USER_A)) in client.query.calls
    assert ("eq", "concept_id", str(CONCEPT_ID)) in client.query.calls
    assert ("eq", "review_mode", "concept_to_meaning") in client.query.calls
    assert state.user_id == USER_A


def test_due_query_repository_uses_user_due_at_and_limit():
    client = FakeSupabaseClient([])
    repo = ReviewStateRepository(client)
    due_at = datetime.now(UTC)

    rows = repo.list_due_for_user(user_id=USER_A, due_at=due_at, limit=25)

    assert rows == []
    assert ("eq", "user_id", str(USER_A)) in client.query.calls
    assert any(call[0] == "lte" and call[1] == "due_at" for call in client.query.calls)
    assert ("order", "due_at", {}) in client.query.calls
    assert ("limit", 25) in client.query.calls
    assert not any(call[:2] == ("eq", "review_mode") for call in client.query.calls)


def test_due_query_can_ask_for_one_review_mode_before_the_limit():
    client = FakeSupabaseClient([])
    repo = ReviewStateRepository(client)

    repo.list_due_for_user(user_id=USER_A, due_at=datetime.now(UTC), limit=10,
                           review_mode=ReviewMode.CONCEPT_TO_MEANING)

    assert ("eq", "review_mode", "concept_to_meaning") in client.query.calls
    assert ("limit", 10) in client.query.calls


def test_create_initial_repository_serializes_server_owned_state():
    client = FakeSupabaseClient([])
    repo = ReviewStateRepository(client)

    state = repo.create_initial_for_user(user_id=USER_A, concept_id=CONCEPT_ID)

    insert_calls = [call for call in client.query.calls if call[0] == "insert"]
    assert len(insert_calls) == 1
    payload = insert_calls[0][1]
    assert payload["user_id"] == str(USER_A)
    assert payload["concept_id"] == str(CONCEPT_ID)
    assert payload["fsrs_state"] == "new"
    assert payload["reps"] == 0
    assert state.user_id == USER_A


def test_review_event_repository_only_appends_and_lists():
    row = {
        "id": str(uuid4()),
        "review_state_id": str(uuid4()),
        "assessment_id": str(uuid4()),
        "attempt_id": None,
        "review_mode": "concept_to_meaning",
        "rating": 3,
        "previous_scheduling_state": {"fsrs_state": "new"},
        "resulting_scheduling_state": {"fsrs_state": "learning"},
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    client = FakeSupabaseClient([row])
    repo = ReviewEventRepository(client)

    events = repo.list_for_review_state(review_state_id=UUID(row["review_state_id"]))

    assert client.schema_name == "v3"
    assert client.table_name == "review_events"
    assert ("eq", "review_state_id", row["review_state_id"]) in client.query.calls
    assert events[0].rating == ReviewRating.GOOD
    assert not hasattr(repo, "update")
    assert not hasattr(repo, "delete")


class AuthVerifier:
    def __init__(self, user_id=USER_A):
        self.user_id = user_id

    def verify(self, token: str):
        return current_user(self.user_id)


class FakeEndpointReviewService:
    def __init__(self):
        self.service, self.states = make_service()
        self.received_user_id = None

    def get_for_concept(self, current_user, *, concept_id, review_mode=ReviewMode.CONCEPT_TO_MEANING):
        self.received_user_id = current_user.id
        return self.service.get_for_concept(current_user, concept_id=concept_id, review_mode=review_mode)


def test_review_state_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/review-states/{CONCEPT_ID}")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_review_state_endpoint_uses_jwt_identity_and_ignores_query_user_id():
    app.dependency_overrides.clear()
    fake = FakeEndpointReviewService()
    fake.states.rows[(USER_A, CONCEPT_ID, ReviewMode.CONCEPT_TO_MEANING)] = initial_review_state(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
    )
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_state_service] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-states/{CONCEPT_ID}?user_id={USER_B}",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == str(USER_A)
    assert body["review_state"]["user_id"] == str(USER_A)
    assert fake.received_user_id == USER_A
    app.dependency_overrides.clear()


def test_no_legacy_flashcard_dependency_in_review_state_foundation():
    sources = [
        "app/modules/review/domain/models.py",
        "app/modules/review/application/state.py",
        "app/modules/review/infrastructure/review_states.py",
        "app/modules/review/infrastructure/review_events.py",
    ]
    for path in sources:
        text = open(path, encoding="utf-8").read()
        for forbidden in ["flashcards", "flashcard_reviews", "user_vocabulary_progress", "public."]:
            assert forbidden not in text


def test_review_state_service_does_not_mutate_mastery_or_planner():
    source = open("app/modules/review/application/state.py", encoding="utf-8").read()

    assert "ConceptMasteryRepository" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source
    assert "PlannerService" not in source
    assert "upsert_for_user" not in source

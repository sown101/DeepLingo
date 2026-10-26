"""Learner data export: only the signed-in learner's rows, no hidden answers or internals."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learner import get_learner_data_export_service
from app.main import app
from app.modules.assessment.infrastructure.data_export import AssessmentDataSection
from app.modules.content.infrastructure.data_export import ConceptLabels, LibraryDataSection
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.data_export import EXPORT_FORMAT, LearnerDataExportService
from app.modules.learner.infrastructure.data_export import LearnerOwnDataSection
from app.modules.learning.infrastructure.data_export import LearningDataSection
from app.modules.review.infrastructure.data_export import ReviewDataSection

USER, OTHER = str(uuid4()), str(uuid4())
CONCEPT = str(uuid4())


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.table, self.columns, self.eqs, self.ins = db, table, "*", {}, None

    def select(self, columns):
        self.columns = columns
        return self

    def eq(self, column, value):
        self.eqs[column] = value
        return self

    def in_(self, column, values):
        self.ins = (column, set(values))
        return self

    def limit(self, _):
        return self

    def execute(self):
        self.db.queries.append((self.table, self.columns, dict(self.eqs)))
        rows = [row for row in self.db.tables.get(self.table, [])
                if all(row.get(column) == value for column, value in self.eqs.items())
                and (self.ins is None or row.get(self.ins[0]) in self.ins[1])]
        wanted = self.columns.split(",")
        return SimpleNamespace(data=[{key: row.get(key) for key in wanted} for row in rows])


class FakeClient:
    def __init__(self, tables):
        self.tables, self.queries = tables, []

    def schema(self, name):
        assert name == "v3"
        return self

    def table(self, name):
        return FakeQuery(self, name)


def database():
    session, other_session, activity, attempt, state = (str(uuid4()) for _ in range(5))
    video, item = str(uuid4()), str(uuid4())
    return FakeClient({
        "profiles": [{"id": USER, "display_name": "Sơn", "timezone": "Asia/Ho_Chi_Minh", "created_at": "t"},
                     {"id": OTHER, "display_name": "Someone else"}],
        "learner_known_concepts": [{"user_id": USER, "concept_id": CONCEPT, "language_code": "en", "created_at": "t"},
                                   {"user_id": OTHER, "concept_id": str(uuid4()), "language_code": "en", "created_at": "t"}],
        "learner_companion_memory": [{"user_id": USER, "kind": "interest", "text": "Thích bóng đá"}],
        "learner_videos": [{"id": item, "user_id": USER, "video_id": video, "created_at": "t"}],
        "learner_video_workspaces": [{"library_item_id": item, "user_id": USER, "position_ms": 520_000},
                                     {"library_item_id": str(uuid4()), "user_id": OTHER, "position_ms": 1}],
        "videos": [{"id": video, "title": "Neil's job", "external_video_id": "abc"}],
        "learning_sessions": [{"id": session, "user_id": USER, "status": "completed"},
                              {"id": other_session, "user_id": OTHER, "status": "active"}],
        "session_activities": [{"id": activity, "session_id": session, "concept_id": CONCEPT,
                                "activity_type": "cloze", "expected_response_payload": {"answer": "secret"},
                                "prompt_payload": {"cloze": "x"}},
                               {"id": str(uuid4()), "session_id": other_session, "activity_type": "mcq"}],
        "attempts": [{"id": attempt, "user_id": USER, "activity_id": activity, "response_payload": {"text": "fly"}}],
        "review_states": [{"id": state, "user_id": USER, "concept_id": CONCEPT, "review_mode": "recall",
                           "due_at": "t", "stability": 3.2, "difficulty": 5.1}],
        "review_events": [{"review_state_id": state, "rating": 3, "reviewed_at": "t",
                           "previous_scheduling_state": {"stability": 1}}],
        "concepts": [{"id": CONCEPT, "canonical_text": "fly"}],
    })


def exporter(db):
    return LearnerDataExportService(
        sections=[LearnerOwnDataSection(db), LibraryDataSection(db), LearningDataSection(db),
                  AssessmentDataSection(db), ReviewDataSection(db)],
        concept_labels=ConceptLabels(db),
    )


def test_export_contains_only_the_learners_rows_and_labels_referenced_concepts():
    db = database()
    document = exporter(db).export(USER)

    assert document["format"] == EXPORT_FORMAT and document["user_id"] == USER
    assert document["learner"]["profile"]["display_name"] == "Sơn"
    assert [row["concept_id"] for row in document["learner"]["known_concepts"]] == [CONCEPT]
    assert document["learner"]["companion_memory"][0]["text"] == "Thích bóng đá"
    assert document["library"][0]["video"]["title"] == "Neil's job"
    assert [row["watch_position_ms"] for row in document["library"]] == [520_000]
    assert [row["status"] for row in document["learning"]["sessions"]] == ["completed"]
    assert len(document["learning"]["activities"]) == 1
    assert document["assessment"]["attempts"][0]["response_payload"] == {"text": "fly"}
    # B4.3: the grade lives on the attempt; no separate assessment section (and no feedback text) is exported.
    assert set(document["assessment"]) == {"attempts"}
    assert document["review"]["review_events"][0]["rating"] == 3
    assert document["concepts"] == {CONCEPT: "fly"}
    for table, _, filters in db.queries:
        if table in {"learner_known_concepts", "learning_sessions", "attempts", "review_states", "learner_videos",
                     "learner_companion_memory", "learner_video_workspaces"}:
            assert filters == {"user_id": USER}


def test_export_leaves_out_hidden_answers_ai_diagnostics_and_scheduling_internals():
    text = str(exporter(database()).export(USER))
    for hidden in ("secret", "expected_response_payload", "prompt_payload", "raw_ai_diagnostics", "internal",
                   "stability", "difficulty", "previous_scheduling_state", "Someone else"):
        assert hidden not in text


def test_section_names_must_be_unique():
    db = database()
    with pytest.raises(ValueError):
        LearnerDataExportService(sections=[LibraryDataSection(db), LibraryDataSection(db)])


def test_export_route_is_authenticated_and_downloads_a_json_file():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=USER)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_learner_data_export_service] = lambda: exporter(database())
    try:
        client = TestClient(app)
        assert client.get("/api/v1/v3/learner/me/export").status_code == 401
        response = client.get("/api/v1/v3/learner/me/export", headers={"Authorization": "Bearer owner.test.jwt"})
        assert response.status_code == 200
        assert response.headers["content-disposition"] == 'attachment; filename="deeplingo-my-data.json"'
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["user_id"] == USER
        assert client.get(f"/api/v1/v3/learner/me/export?user_id={OTHER}",
                          headers={"Authorization": "Bearer owner.test.jwt"}).json()["user_id"] == USER
    finally:
        app.dependency_overrides.clear()

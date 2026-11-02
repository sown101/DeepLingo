from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.bootstrap.wiring.grammar_review import get_grammar_review_service
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.grammar_bank import GrammarBank
from app.modules.content.infrastructure.grammar_banks import GrammarBanks
from app.modules.learning.application.grammar_review import GrammarAnswerRequest, GrammarReviewError, GrammarReviewService
from tests.content.test_grammar_bank import approved, draft
from tests.learner.test_data_export import FakeClient
from app.modules.learning.infrastructure.data_export import LearningDataSection


class Store:
    def __init__(self):
        self.rows = {}

    def record(self, user_id, values):
        key = (user_id, values["attempt_id"])
        old = self.rows.setdefault(key, values.copy())
        return {"conflict": old != values}

    def summary(self, user_id):
        totals = {}
        for (owner, _), row in self.rows.items():
            if owner == user_id:
                item = totals.setdefault(row["grammar_key"], {"grammar_key": row["grammar_key"], "correct_count": 0, "incorrect_count": 0})
                item["correct_count" if row["is_correct"] else "incorrect_count"] += 1
        return list(totals.values())


@pytest.fixture
def setup():
    user = CurrentUser(id=uuid4())
    bank = GrammarBank.model_validate(approved())
    store = Store()
    profiles = SimpleNamespace(get_profile_for_user=lambda uid: SimpleNamespace(language_code="en", support_language_code="vi"))
    banks = SimpleNamespace(for_language=lambda language, support: [bank])
    service = GrammarReviewService(profiles=profiles, banks=banks, results=store)
    return user, bank, store, service


def request(bank, **changes):
    return GrammarAnswerRequest.model_validate({"question_id": bank.points[0].questions[0].id,
        "selected_option_id": "a", "attempt_id": str(uuid4()), "bank_hash": bank.content_hash(), **changes})


def test_delivery_filters_and_hides_all_answer_material(setup):
    user, bank, store, service = setup
    assert service.catalog(user)["questions"] == []
    view = service.catalog(user, level="A1", topic_key="test_topic", grammar_key=bank.points[0].key)
    assert len(view["questions"]) == 2
    assert set(view["questions"][0]) == {"id", "grammar_key", "prompt", "options"}
    assert "explanation" not in str(view) and "correct_option_id" not in str(view)
    assert store.rows == {}


def test_grading_replay_conflict_and_private_totals(setup):
    user, bank, store, service = setup
    answer = request(bank)
    assert service.answer(user, answer)["is_correct"] is True
    assert service.answer(user, answer)["is_correct"] is True
    assert len(store.rows) == 1
    with pytest.raises(GrammarReviewError, match="attempt_conflict"):
        service.answer(user, request(bank, attempt_id=answer.attempt_id, selected_option_id="b"))
    assert service.answer(user, request(bank, selected_option_id="b"))["is_correct"] is False
    assert service.catalog(user)["points"][0]["correct_count"] == 1
    assert service.catalog(user)["points"][0]["incorrect_count"] == 1
    assert service.catalog(CurrentUser(id=uuid4()))["points"][0]["correct_count"] == 0


@pytest.mark.parametrize("changes", [{"question_id": "foreign"}, {"selected_option_id": "foreign"}, {"bank_hash": "0" * 64}])
def test_bad_selectors_do_not_write(setup, changes):
    user, bank, store, service = setup
    with pytest.raises(GrammarReviewError):
        service.answer(user, request(bank, **changes))
    assert store.rows == {}


@pytest.mark.parametrize("field", ["user_id", "is_correct", "correct_option_id", "score", "language"])
def test_client_cannot_send_authority_fields(setup, field):
    with pytest.raises(ValidationError):
        request(setup[1], **{field: "forged"})


def test_owner_approved_banks_are_served_and_unsupported_languages_do_not_become_paths():
    banks = GrammarBanks()
    # Each language serves exactly the levels the owner has approved so far.
    assert [bank.level for bank in banks.for_language("en", "vi")] == ["A1", "A2", "B1", "B2", "C1", "C2"]
    assert [bank.level for bank in banks.for_language("zh", "vi")] == [f"HSK{n}" for n in range(1, 7)]
    assert banks.for_language("zh", "en") == []
    assert banks.for_language("../../", "vi") == []


def test_filesystem_adapter_still_refuses_unapproved_banks(tmp_path):
    import json
    (tmp_path / "en").mkdir()
    (tmp_path / "en/a1.json").write_text(json.dumps(draft()), encoding="utf-8")
    assert GrammarBanks(tmp_path).for_language("en", "vi") == []


def test_unapproved_or_wrong_language_bank_fails_closed(setup):
    user, bank, store, service = setup
    service.banks.for_language = lambda *args: [GrammarBank.model_validate(draft())]
    with pytest.raises(ValueError, match="approval"):
        service.catalog(user)
    service.banks.for_language = lambda *args: [bank]
    service.profiles.get_profile_for_user = lambda uid: SimpleNamespace(language_code="zh", support_language_code="vi")
    with pytest.raises(GrammarReviewError, match="language_mismatch"):
        service.catalog(user)
    assert store.rows == {}


def test_export_is_scoped_to_owner_and_has_no_answer_key():
    user, other = str(uuid4()), str(uuid4())
    db = FakeClient({"learner_grammar_review_results": [{"user_id": owner, "question_id": owner,
        "correct_option_id": "hidden"} for owner in [user, other]]})
    rows = LearningDataSection(db).export(user)["grammar_review_results"]
    assert [row["question_id"] for row in rows] == [user]
    assert "correct_option_id" not in rows[0]


def test_real_routes_auth_strict_body_and_sanitized_storage_errors(setup):
    user, bank, store, service = setup
    app.dependency_overrides[get_grammar_review_service] = lambda: service
    try:
        client = TestClient(app)
        assert client.get("/api/v1/v3/learner/me/grammar-review").status_code == 401
        app.dependency_overrides[require_authenticated_user] = lambda: user
        assert client.get("/api/v1/v3/learner/me/grammar-review?level=A1").status_code == 200
        payload = request(bank).model_dump(mode="json")
        assert client.post("/api/v1/v3/learner/me/grammar-review/answers", json={**payload, "is_correct": True}).status_code == 422
        assert client.post("/api/v1/v3/learner/me/grammar-review/answers", json=payload).status_code == 200
        def fail(*args):
            raise RuntimeError("PRIVATE_PROVIDER_OR_DATABASE_BODY")
        store.record = fail
        response = client.post("/api/v1/v3/learner/me/grammar-review/answers", json=payload)
        assert response.status_code == 503 and "PRIVATE_PROVIDER" not in response.text
    finally:
        app.dependency_overrides.pop(get_grammar_review_service, None)
        app.dependency_overrides.pop(require_authenticated_user, None)


def test_loader_serves_only_approved_banks_lowest_level_first_and_skips_drafts(tmp_path):
    import json
    from tests.content.test_grammar_bank import approved
    (tmp_path / "en").mkdir()
    for name, level, ready in (("b1.json", "B1", True), ("a2.json", "A2", True), ("b2.json", "B2", False)):
        value = approved() if ready else draft()
        value["level"] = level
        for point in value["points"]:
            point["key"] = f"en.{level.lower()}.test_point"
            for number, question in enumerate(point["questions"], 1):
                question["id"] = f"{point['key']}.{number}"
        if ready:
            from app.modules.content.domain.grammar_bank import GrammarBank
            value["approval"]["content_sha256"] = GrammarBank.model_validate({**value, "approval": None}).content_hash()
            value["approval"]["sample_question_ids"] = [value["points"][0]["questions"][0]["id"]]
        (tmp_path / "en" / name).write_text(json.dumps(value), encoding="utf-8")
    assert [bank.level for bank in GrammarBanks(tmp_path).for_language("en", "vi")] == ["A2", "B1"]
    assert GrammarBanks(tmp_path).for_language("zh", "vi") == []


def test_catalog_carries_a_points_lesson_and_never_an_answer(setup):
    import copy
    from tests.content.test_grammar_bank import lesson
    user, _, store, service = setup
    value = copy.deepcopy(approved())
    value["points"][0]["lesson"] = lesson()
    value["approval"]["content_sha256"] = GrammarBank.model_validate({**value, "approval": None}).content_hash()
    taught = GrammarBank.model_validate(value)
    service.banks.for_language = lambda *args: [taught]
    view = service.catalog(user)
    assert view["points"][0]["lesson"]["summary"] == "Synthetic summary."
    assert "correct_option_id" not in str(view) and "explanation" not in str(view)
    assert "lesson" not in GrammarReviewService(profiles=service.profiles, banks=SimpleNamespace(
        for_language=lambda *a: [GrammarBank.model_validate(approved())]), results=store).catalog(user)["points"][0]

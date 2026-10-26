"""ADR-021 G3: memory ranking, reinforcement instead of copies, and learner edits."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learner import get_companion_memory_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.companion_memory import MemoryEditError
from app.modules.learner.domain.companion_memory import MemoryKind, clean_learner_note, note_key
from tests.learner.test_companion_memory import OTHER, USER, note, service


def test_notes_seen_more_often_come_first_within_their_kind():
    rare = note(MemoryKind.RECURRING_ERROR, "Quên -s", example_quote="He like", count=1)
    common = note(MemoryKind.RECURRING_ERROR, "Sai trật tự từ", example_quote="I go school", count=4)
    third = note(MemoryKind.RECURRING_ERROR, "Quên mạo từ", example_quote="I see dog", count=2)
    chosen = service(notes=[rare, common, third]).notes_for_session(USER, language_code="en")
    assert [item.text for item in chosen] == ["Sai trật tự từ", "Quên mạo từ"]


def test_the_same_note_written_again_raises_its_count_instead_of_adding_a_copy():
    stored = note(MemoryKind.INTEREST, "Thích bóng đá")
    memory = service(notes=[stored])
    again = note(MemoryKind.INTEREST, "  thích BÓNG đá ")
    fresh = note(MemoryKind.INTEREST, "Thích nấu ăn")
    assert memory.remember(USER, language_code="en", notes=[again, fresh], practised_items=[], source_entry="home")
    assert memory.notes.added == [fresh]
    assert memory.notes.reinforced == [(USER, [stored.id])] and stored.usage_count == 2


def test_only_the_learners_own_active_notes_can_be_reinforced():
    mine = note(MemoryKind.PREFERENCE, "Muốn nói chậm")
    practised = note(MemoryKind.PRACTISED_ITEM, "fly", concept_id=uuid4())
    foreign = note(MemoryKind.PREFERENCE, "other learner", user=OTHER)
    other_language = note(MemoryKind.PREFERENCE, "zh note", language="zh")
    memory = service(notes=[mine, practised, foreign, other_language])
    memory.remember(USER, language_code="en", notes=[], practised_items=[], source_entry="home",
                    reinforced=[mine.id, practised.id, foreign.id, other_language.id, uuid4(), mine.id])
    assert memory.notes.reinforced == [(USER, [mine.id])]
    assert foreign.usage_count == 1 and other_language.usage_count == 1


def test_a_learner_can_correct_a_note_but_not_a_practised_word():
    error = note(MemoryKind.RECURRING_ERROR, "Quên -s", example_quote="He like")
    word = note(MemoryKind.PRACTISED_ITEM, "fly", concept_id=uuid4())
    memory = service(notes=[error, word])

    edited = memory.edit(USER, error.id, "  Quên thêm -s cho he/she\n<b>!</b> ")
    assert edited.text == "Quên thêm -s cho he/she b ! /b" and edited.example_quote == "He like"

    def code(callable_):
        with pytest.raises(MemoryEditError) as raised:
            callable_()
        return raised.value.status_code, raised.value.code

    assert code(lambda: memory.edit(USER, word.id, "x")) == (422, "memory_note_not_editable")
    assert code(lambda: memory.edit(USER, error.id, " ")) == (422, "memory_note_invalid")
    assert code(lambda: memory.edit(USER, error.id, "x" * 201)) == (422, "memory_note_invalid")
    assert code(lambda: memory.edit(OTHER, error.id, "x")) == (409, "memory_off")
    assert code(lambda: memory.edit(USER, uuid4(), "x")) == (404, "memory_note_not_found")
    assert code(lambda: service(enabled=False, notes=[error]).edit(USER, error.id, "x")) == (409, "memory_off")


def test_note_helpers():
    assert note_key(" Thích  BÓNG đá ") == note_key("thích bóng đá")
    assert clean_learner_note("a\tb\u0000c") == "a b c"
    assert clean_learner_note("") is None


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=USER)
    kept = note(MemoryKind.INTEREST, "Thích bóng đá")
    foreign = note(MemoryKind.INTEREST, "not yours", user=OTHER)
    memory = service(notes=[kept, foreign])
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_companion_memory_service] = lambda: memory
    try:
        yield SimpleNamespace(client=TestClient(app), memory=memory, kept=kept, foreign=foreign,
                              headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_memory_edit_api(api):
    url = "/api/v1/v3/learner/me/companion/memory"
    assert api.client.patch(f"{url}/{api.kept.id}", json={"text": "x"}).status_code == 401
    edited = api.client.patch(f"{url}/{api.kept.id}", headers=api.headers, json={"text": "Thích xem bóng đá"})
    assert edited.status_code == 200 and edited.json()["text"] == "Thích xem bóng đá"
    assert api.client.patch(f"{url}/{api.foreign.id}", headers=api.headers,
                            json={"text": "x"}).json()["detail"]["code"] == "memory_note_not_found"
    assert api.client.patch(f"{url}/{api.kept.id}", headers=api.headers,
                            json={"text": "x", "user_id": str(OTHER)}).status_code == 422
    assert api.foreign.text == "not yours"

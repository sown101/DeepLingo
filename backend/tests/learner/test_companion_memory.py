"""ADR-018 phase 2: learner-owned companion memory, consent and the memory API."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learner import get_companion_memory_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.companion_memory import CompanionMemoryService
from app.modules.learner.domain.companion_memory import (
    CompanionMemoryNote,
    CompanionMemorySetting,
    MemoryKind,
    memory_status,
)

USER, OTHER = uuid4(), uuid4()


class FakeSettings:
    def __init__(self, enabled=None):
        self.rows = {} if enabled is None else {USER: CompanionMemorySetting(user_id=USER, memory_enabled=enabled)}

    def get(self, user_id):
        return self.rows.get(user_id)

    def set_enabled(self, user_id, enabled):
        self.rows[user_id] = CompanionMemorySetting(user_id=user_id, memory_enabled=enabled,
                                                    decided_at=datetime.now(UTC))
        return self.rows[user_id]


class FakeNotes:
    def __init__(self, notes=()):
        self.notes = list(notes)
        self.added, self.practised, self.pruned, self.deleted_all = [], [], 0, []

    def list_active(self, user_id, *, language_code):
        return [note for note in self.notes if note.user_id == user_id and note.language_code == language_code]

    def list_all(self, user_id):
        return [note for note in self.notes if note.user_id == user_id]

    def add(self, notes):
        self.added.extend(notes)
        return len(notes)

    def record_practised_items(self, user_id, *, language_code, items, source_entry):
        self.practised.append((user_id, language_code, items, source_entry))

    def reinforce(self, user_id, note_ids):
        self.reinforced = getattr(self, "reinforced", []) + [(user_id, list(note_ids))]
        for note in self.notes:
            if note.user_id == user_id and note.id in note_ids:
                note.usage_count += 1

    def update_text(self, user_id, note_id, text):
        for note in self.notes:
            if note.user_id == user_id and note.id == note_id:
                note.text = text
                return note
        return None

    def prune(self, user_id, *, language_code):
        self.pruned += 1

    def delete_one(self, user_id, note_id):
        before = len(self.notes)
        self.notes = [note for note in self.notes if not (note.user_id == user_id and note.id == note_id)]
        return len(self.notes) < before

    def delete_all(self, user_id):
        self.deleted_all.append(user_id)
        self.notes = [note for note in self.notes if note.user_id != user_id]


def note(kind, text, *, user=USER, language="en", count=1, **extra):
    return CompanionMemoryNote(id=uuid4(), user_id=user, language_code=language, kind=kind, text=text,
                               usage_count=count, updated_at=datetime.now(UTC), **extra)


def service(enabled=True, notes=()):
    return CompanionMemoryService(settings=FakeSettings(enabled), notes=FakeNotes(notes))


def test_status_is_ask_until_the_learner_decides():
    assert memory_status(None) == "ask"
    assert service(enabled=None).status(USER) == "ask"
    assert service(enabled=True).status(USER) == "on"
    assert service(enabled=False).status(USER) == "off"


def test_turning_memory_off_deletes_every_note():
    memory = service(enabled=True, notes=[note(MemoryKind.INTEREST, "Thích bóng đá")])
    view = memory.set_enabled(USER, False)
    assert view.status == "off" and view.notes == []
    assert memory.notes.deleted_all == [USER] and memory.notes.notes == []


def test_nothing_is_read_or_written_without_consent():
    for enabled in (None, False):
        memory = service(enabled=enabled, notes=[note(MemoryKind.INTEREST, "x")])
        assert memory.notes_for_session(USER, language_code="en") == []
        assert memory.view(USER).notes == []
        assert memory.remember(USER, language_code="en", notes=[note(MemoryKind.INTEREST, "y")],
                               practised_items=[(uuid4(), "fly")], source_entry="video") is False
        assert memory.notes.added == [] and memory.notes.practised == []


def test_session_notes_are_a_small_balanced_selection_in_the_learning_language():
    notes = [
        *[note(MemoryKind.INTEREST, f"interest {index}") for index in range(4)],
        note(MemoryKind.PREFERENCE, "Muốn nhiều tiếng Việt hơn"),
        note(MemoryKind.RECURRING_ERROR, "Quên thêm -s", example_quote="He like"),
        *[note(MemoryKind.SESSION_SUMMARY, f"summary {index}") for index in range(3)],
        note(MemoryKind.PRACTISED_ITEM, "airport", count=5, concept_id=uuid4()),
        note(MemoryKind.PRACTISED_ITEM, "fly", count=9, concept_id=uuid4()),
        note(MemoryKind.INTEREST, "Trung Quốc", language="zh"),
        note(MemoryKind.INTEREST, "someone else", user=OTHER),
    ]
    chosen = service(notes=notes).notes_for_session(USER, language_code="en")
    texts = [item.text for item in chosen]
    assert texts == ["Muốn nhiều tiếng Việt hơn", "Quên thêm -s", "interest 0", "interest 1", "summary 0",
                     "fly", "airport"]


def test_remember_stores_only_this_learner_and_language_and_prunes():
    memory = service()
    mine = note(MemoryKind.INTEREST, "Thích du lịch")
    assert memory.remember(USER, language_code="en", notes=[mine, note(MemoryKind.INTEREST, "x", user=OTHER),
                                                            note(MemoryKind.INTEREST, "y", language="zh")],
                           practised_items=[(uuid4(), "fly")], source_entry="video")
    assert memory.notes.added == [mine] and memory.notes.pruned == 1
    assert memory.notes.practised[0][3] == "video"


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=USER)
    memory = service(enabled=None)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_companion_memory_service] = lambda: memory
    try:
        yield SimpleNamespace(client=TestClient(app), memory=memory, headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_memory_api_consent_view_and_delete(api):
    url = "/api/v1/v3/learner/me/companion/memory"
    assert api.client.get(url).status_code == 401
    assert api.client.get(url, headers=api.headers).json() == {"status": "ask", "notes": []}
    assert api.client.put(f"{url}/settings", headers=api.headers, json={"enabled": True, "user_id": str(OTHER)}
                          ).status_code == 422
    on = api.client.put(f"{url}/settings", headers=api.headers, json={"enabled": True})
    assert on.status_code == 200 and on.json()["status"] == "on"

    kept = note(MemoryKind.RECURRING_ERROR, "Quên chia động từ", example_quote="I go yesterday")
    foreign = note(MemoryKind.INTEREST, "not yours", user=OTHER)
    api.memory.notes.notes = [kept, foreign]
    listed = api.client.get(url, headers=api.headers).json()
    assert [item["text"] for item in listed["notes"]] == ["Quên chia động từ"]
    assert "user_id" not in str(listed)

    assert api.client.delete(f"{url}/{foreign.id}", headers=api.headers).status_code == 404
    assert api.client.delete(f"{url}/{kept.id}", headers=api.headers).status_code == 204
    assert api.client.delete(url, headers=api.headers).status_code == 204
    assert api.memory.notes.deleted_all == [USER]
    off = api.client.put(f"{url}/settings", headers=api.headers, json={"enabled": False})
    assert off.json() == {"status": "off", "notes": []}

"""ADR-018 phase 2 in the conversation: memory context, end-of-session notes, finish route."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.speaking import get_companion_service, get_speaking_rate_limiter
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.contracts import CompanionMemoryNote, MemoryKind
from app.modules.learning.domain.companion import CompanionEntry
from app.platform.rate_limit import SlidingWindowLimiter
from tests.learning.test_companion import (
    AIRPORT,
    FLY,
    ITEM_ID,
    OWNER,
    USER,
    error_of,
    make_service,
    speech,
    turn_output,
)


class FakeMemory:
    def __init__(self, status="on", notes=(), fail=False):
        self._status, self.notes, self.fail = status, list(notes), fail
        self.remembered = []

    def status(self, user_id):
        return self._status

    def notes_for_session(self, user_id, *, language_code):
        return list(self.notes)

    def remember(self, user_id, *, language_code, notes, practised_items, source_entry, reinforced=()):
        if self.fail:
            raise RuntimeError("database down")
        self.remembered.append(SimpleNamespace(user_id=user_id, language=language_code, notes=notes,
                                               practised=practised_items, entry=source_entry,
                                               reinforced=list(reinforced)))
        return True


def memory_output(*notes):
    return {"notes": list(notes)}


def with_memory(service, memory):
    service.memory = memory
    return service


PREFERENCE = CompanionMemoryNote(user_id=OWNER, language_code="en", kind=MemoryKind.PREFERENCE,
                                 text="Muốn nghe chậm hơn")
PRACTISED = CompanionMemoryNote(user_id=OWNER, language_code="en", kind=MemoryKind.PRACTISED_ITEM,
                                text="airport", usage_count=3, concept_id=UUID(AIRPORT.concept_id))


def test_start_shows_consent_state_and_uses_notes_only_when_memory_is_on():
    asking = with_memory(make_service(), FakeMemory(status="ask", notes=[PREFERENCE]))
    view = asking.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert view.memory_status == "ask" and "<memory>" not in asking.model.prompts[0]

    on = with_memory(make_service(), FakeMemory(notes=[PREFERENCE, PRACTISED]))
    view = on.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    prompt = on.model.prompts[0]
    assert view.memory_status == "on"
    assert "- preference: Muốn nghe chậm hơn" in prompt and "- practised_item: airport (used 3 times)" in prompt
    assert on.tickets.read(view.session_ticket).memory_notes[0] == "preference: Muốn nghe chậm hơn"


def test_a_closing_turn_stores_validated_notes_and_practised_items():
    proposals = memory_output(
        {"kind": "interest", "text": "Thích kể về công việc ở nông trại", "example_quote": None, "same_as": None},
        {"kind": "recurring_error", "text": "Quên thì quá khứ", "example_quote": "I work in farm", "same_as": None},
        {"kind": "recurring_error", "text": "Invented quote", "example_quote": "I am a pilot", "same_as": None},
        {"kind": "session_summary", "text": "Luyện kể về công việc.", "example_quote": None, "same_as": None},
    )
    service = with_memory(make_service(outputs=(turn_output(), turn_output(next="close"), proposals),
                                       texts=["I work in farm and I fly to the airport"]), FakeMemory())
    view = service.turn(USER, service.start(USER, CompanionEntry.VIDEO, ITEM_ID).session_ticket, speech())

    assert view.finished
    stored = service.memory.remembered[0]
    assert [(note.kind.value, note.example_quote) for note in stored.notes] == [
        ("interest", None), ("recurring_error", "I work in farm"), ("session_summary", None)]
    assert all(note.prompt_version == "companion-memory-v2" for note in stored.notes)
    assert {text for _, text in stored.practised} == {"fly", "airport"} and stored.entry == "video"
    assert "<conversation>" in service.model.prompts[-1]


def test_finish_after_leaving_remembers_once_and_spends_the_ticket():
    service = with_memory(make_service(
        outputs=(turn_output(), turn_output(), memory_output()), texts=["I like flying"]), FakeMemory())
    ticket = service.turn(USER, service.start(USER, CompanionEntry.VIDEO, ITEM_ID).session_ticket,
                          speech()).session_ticket

    assert service.finish(USER, ticket).remembered is True
    assert [text for _, text in service.memory.remembered[0].practised] == ["fly"]
    assert error_of(lambda: service.finish(USER, ticket))[1] == "companion_session_invalid"


def test_memory_is_skipped_without_learner_speech_or_consent_and_never_breaks_the_turn():
    silent = with_memory(make_service(), FakeMemory())
    assert silent.finish(USER, silent.start(USER, CompanionEntry.HOME, None).session_ticket).remembered is False

    declined = with_memory(make_service(outputs=(turn_output(), turn_output(next="close")), texts=["Bye"]),
                           FakeMemory(status="off"))
    declined.turn(USER, declined.start(USER, CompanionEntry.HOME, None).session_ticket, speech())
    assert declined.memory.remembered == []

    broken = with_memory(make_service(outputs=(turn_output(), turn_output(next="close"), memory_output()),
                                      texts=["Bye"]), FakeMemory(fail=True))
    view = broken.turn(USER, broken.start(USER, CompanionEntry.HOME, None).session_ticket, speech())
    assert view.finished and view.reply


def test_failed_memory_proposal_still_counts_practised_items():
    service = with_memory(make_service(outputs=(turn_output(), turn_output(next="close"), ValueError("bad json")),
                                       texts=["I fly"]), FakeMemory())
    service.turn(USER, service.start(USER, CompanionEntry.HOME, None).session_ticket, speech())
    stored = service.memory.remembered[0]
    assert stored.notes == [] and [text for _, text in stored.practised] == [FLY.text]


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=OWNER)
    service = with_memory(make_service(outputs=(turn_output(), memory_output())), FakeMemory())
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_companion_service] = lambda: service
    app.dependency_overrides[get_speaking_rate_limiter] = lambda: SlidingWindowLimiter(
        {"companion_start": (5, 60), "companion_turn": (5, 60)})
    try:
        yield SimpleNamespace(client=TestClient(app), service=service, headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_finish_route_requires_auth_and_a_valid_ticket(api):
    url = "/api/v1/v3/learner/me/companion"
    started = api.client.post(f"{url}/sessions", headers=api.headers, json={"entry": "home"}).json()
    assert started["memory_status"] == "on"
    assert api.client.post(f"{url}/finish", data={"session_ticket": started["session_ticket"]}).status_code == 401
    bad = api.client.post(f"{url}/finish", headers=api.headers, data={"session_ticket": "forged"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "companion_session_invalid"
    done = api.client.post(f"{url}/finish", headers=api.headers, data={"session_ticket": started["session_ticket"]})
    assert done.status_code == 200 and done.json() == {"remembered": False, "follow_ups": []}  # no learner speech yet


def test_a_recurring_error_without_the_learners_words_and_extra_summaries_are_dropped():
    proposals = memory_output(
        {"kind": "recurring_error", "text": "No quote", "example_quote": None, "same_as": None},
        {"kind": "session_summary", "text": "One", "example_quote": None, "same_as": None},
        {"kind": "session_summary", "text": "Two", "example_quote": None, "same_as": None},
    )
    service = with_memory(make_service(outputs=(turn_output(), turn_output(next="close"), proposals),
                                       texts=["Bye"]), FakeMemory())
    service.turn(USER, service.start(USER, CompanionEntry.HOME, None).session_ticket, speech())
    assert [note.text for note in service.memory.remembered[0].notes] == ["One"]

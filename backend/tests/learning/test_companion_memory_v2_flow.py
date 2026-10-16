"""ADR-021 G3: the end-of-session memory call can reinforce stored notes; the opening turn says
which notes the companion read."""
from uuid import uuid4

from app.modules.learner.contracts import CompanionMemoryNote, MemoryKind
from app.modules.learning.domain.companion import CompanionEntry
from tests.learning.test_companion import ITEM_ID, OWNER, USER, make_service, speech, turn_output
from tests.learning.test_companion_memory_flow import FakeMemory, memory_output, with_memory

INTEREST = CompanionMemoryNote(id=uuid4(), user_id=OWNER, language_code="en", kind=MemoryKind.INTEREST,
                               text="Thích bóng đá", usage_count=2)
ERROR = CompanionMemoryNote(id=uuid4(), user_id=OWNER, language_code="en", kind=MemoryKind.RECURRING_ERROR,
                            text="Quên -s", example_quote="He like")
PRACTISED = CompanionMemoryNote(id=uuid4(), user_id=OWNER, language_code="en", kind=MemoryKind.PRACTISED_ITEM,
                                text="fly", usage_count=3, concept_id=uuid4())


def proposal(kind, text, same_as=None, quote=None):
    return {"kind": kind, "text": text, "example_quote": quote, "same_as": same_as}


def closing_session(outputs, notes=(INTEREST, ERROR, PRACTISED)):
    service = with_memory(make_service(outputs=(turn_output(), turn_output(next="close"), *outputs),
                                       texts=["I like football and I play it every day"]),
                          FakeMemory(notes=list(notes)))
    service.turn(USER, service.start(USER, CompanionEntry.VIDEO, ITEM_ID).session_ticket, speech())
    return service


def test_the_memory_call_sees_stored_notes_by_reference_without_practised_words():
    service = closing_session([memory_output()])
    prompt = service.model.prompts[-1]
    assert "- n1 | interest | Thích bóng đá" in prompt and "- n2 | recurring_error | Quên -s" in prompt
    assert "| practised_item |" not in prompt


def test_a_reference_to_a_stored_note_reinforces_it_instead_of_adding_one():
    service = closing_session([memory_output(
        proposal("interest", "Thích bóng đá (lại)", same_as="n1"),
        proposal("interest", "Thích chạy bộ"),
    )])
    stored = service.memory.remembered[0]
    assert stored.reinforced == [INTEREST.id]
    assert [note.text for note in stored.notes] == ["Thích chạy bộ"]


def test_a_wrong_kind_unknown_or_summary_reference_is_ignored():
    service = closing_session([memory_output(
        proposal("preference", "x", same_as="n1"),      # n1 is an interest
        proposal("interest", "y", same_as="n9"),        # not offered
        proposal("session_summary", "z", same_as="n2"),
    )])
    stored = service.memory.remembered[0]
    assert stored.reinforced == [] and stored.notes == []


def test_the_opening_turn_lists_the_notes_the_companion_read():
    service = with_memory(make_service(), FakeMemory(notes=[INTEREST, ERROR, PRACTISED]))
    view = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert [(item.kind, item.text) for item in view.memory_used] == [
        ("interest", "Thích bóng đá"), ("recurring_error", "Quên -s"), ("practised_item", "fly")]

    off = with_memory(make_service(), FakeMemory(status="off", notes=[INTEREST]))
    assert off.start(USER, CompanionEntry.VIDEO, ITEM_ID).memory_used == []

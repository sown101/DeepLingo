"""The typed text channel obeys the same consent rules as live voice; no providers."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import CompanionEntry
from tests.learning.test_companion import ITEM_ID, USER, make_service, turn_output


def test_revoked_consent_blocks_before_model_calls():
    service = make_service()
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    with pytest.raises(SpeakingPracticeError) as error:
        service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert error.value.code == "voice_consent_required"
    assert not service.model.prompts


def test_consent_revoked_after_start_blocks_the_next_typed_turn():
    service = make_service()
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    prompts = len(service.model.prompts)
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    with pytest.raises(SpeakingPracticeError) as error:
        service.turn(USER, opened.session_ticket, text="I like flying")
    assert error.value.code == "voice_consent_required"
    assert len(service.model.prompts) == prompts  # no model call after the revocation


def test_revoking_before_finish_returns_nothing_for_the_conversation():
    service = make_service(outputs=[turn_output(), turn_output()])
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, text="I enjoy flying")
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    closed = service.finish(USER, answered.session_ticket)
    assert closed.analysis is None and closed.weak_words == [] and closed.follow_ups == []


@pytest.mark.parametrize("has_voice_consent", [False, True])
def test_text_only_never_uses_speech_or_memory(has_voice_consent):
    from app.modules.learning.application.agent.context import ContextBuilder

    service = make_service(outputs=[turn_output(), turn_output()])
    service.consent = Mock()
    service.consent.has_consent.return_value = has_voice_consent
    service.memory = Mock()
    service.context_builder = ContextBuilder(None, memory=service.memory)
    service.learning_log = Mock()

    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID, text_only=True)
    assert opened.audio is None and opened.audio_status == "unavailable"
    assert service.load(USER, opened.session_ticket).text_only

    answered = service.turn(USER, opened.session_ticket, text="I enjoy flying", speak=False)
    assert answered.learner_transcript == "I enjoy flying"
    assert list(service.speak_parts(answered)) == []
    closed = service.finish(USER, answered.session_ticket)
    assert closed.analysis is None and closed.weak_words == []
    assert not service.synthesizer.calls
    assert not service.consent.mock_calls
    assert not service.memory.mock_calls
    assert not service.learning_log.mock_calls


def test_a_typed_session_logs_its_turns_but_never_a_speaking_session():
    service = make_service(outputs=[turn_output(), turn_output()])
    service.learning_log = Mock()
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, text="I enjoy flying every summer")

    closed = service.finish(USER, answered.session_ticket)
    assert closed.analysis is None and closed.weak_words == []
    kinds = [call.args[0].kind for call in service.learning_log.record.call_args_list]
    assert kinds == ["speaking_turn"]

def test_finishing_twice_with_the_same_ticket_replays_an_empty_closure():
    service = make_service(outputs=[turn_output(), turn_output()])
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, text="I enjoy flying")
    service.finish(USER, answered.session_ticket)
    replay = service.finish(USER, answered.session_ticket)
    assert replay.analysis is None and replay.weak_words == [] and replay.follow_ups == []

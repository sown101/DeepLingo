"""The fallback obeys the same consent and evidence rules as live voice; no providers."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import CompanionEntry
from tests.learning.test_companion import FLY, ITEM_ID, USER, make_service, speech, turn_output
from tests.learning.test_conversation_pronunciation import FakeAssessor


def test_revoked_consent_blocks_before_transcription_or_model_calls():
    service = make_service()
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    with pytest.raises(SpeakingPracticeError) as error:
        service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert error.value.code == "voice_consent_required"
    assert not service.model.prompts


def test_consent_revoked_after_start_blocks_the_next_audio_turn():
    service = make_service(texts=["I like flying"])
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    with pytest.raises(SpeakingPracticeError) as error:
        service.turn(USER, opened.session_ticket, speech())
    assert error.value.code == "voice_consent_required"
    assert service.transcriber.texts == ["I like flying"]


def test_finish_submits_owned_word_use_with_prior_support_and_pronunciation():
    service = make_service(outputs=[turn_output(), turn_output()], texts=["I enjoy flying every summer"])
    service.session_events = Mock()
    service.session_events.submit.side_effect = lambda data: {"session_id": str(data.id), "status": "queued"}
    service.pronunciation = FakeAssessor()
    service.target_catalog = SimpleNamespace(saved_items=lambda *args, **kwargs: [FLY])
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, speech())
    assert not service.session_events.submit.called
    closed = service.finish(USER, answered.session_ticket)
    data = service.session_events.submit.call_args.args[0]
    assert data.user_id == USER.id and data.library_item_id == ITEM_ID
    assert data.turns[0].text == "I enjoy flying every summer"
    assert data.targets[0].text == "fly"
    assert data.targets[0].concept_id in data.turns[0].assisted_ids
    assert closed.analysis["status"] == "queued"
    assert closed.weak_words == ["travel"]
    with pytest.raises(SpeakingPracticeError):
        service.finish(USER, answered.session_ticket)
    assert service.session_events.submit.call_count == 1


def test_revoking_before_finish_drops_learning_and_pronunciation_results():
    service = make_service(outputs=[turn_output(), turn_output()], texts=["I enjoy flying"])
    service.session_events = Mock()
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, speech())
    service.consent = SimpleNamespace(has_consent=lambda _: False)
    closed = service.finish(USER, answered.session_ticket)
    assert closed.analysis is None and closed.weak_words == []
    assert not service.session_events.submit.called


def test_pronunciation_outage_does_not_prevent_the_conversation_or_grant_learning_credit():
    service = make_service(outputs=[turn_output(), turn_output()], texts=["I enjoy flying"])
    service.pronunciation = FakeAssessor(outcome=RuntimeError("provider unavailable"))
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, speech())
    assert answered.learner_transcript == "I enjoy flying"
    closed = service.finish(USER, answered.session_ticket)
    assert closed.weak_words == []
    assert closed.analysis["status"] == "unavailable"


def test_only_saved_words_are_submitted_and_later_support_does_not_change_earlier_turns():
    service = make_service(outputs=[turn_output(hint_item_ids=[], hint_model_sentence=None,
        hint_frame=None, reply="Tell me about your trip."), turn_output()], texts=["I enjoy flying"])
    service.session_events = Mock()
    service.session_events.submit.return_value = {"session_id": "unused", "status": "queued"}
    service.target_catalog = SimpleNamespace(saved_items=lambda *args, **kwargs: [FLY])
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    answered = service.turn(USER, opened.session_ticket, speech())
    service.finish(USER, answered.session_ticket)
    data = service.session_events.submit.call_args.args[0]
    assert data.turns[0].assisted_ids == []
    assert len(data.targets) == 1 and str(data.targets[0].concept_id) == FLY.concept_id

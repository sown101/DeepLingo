from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.speech_transcription import SpeechTranscript
from app.modules.learning.domain.companion import CompanionEntry
from tests.learning.test_companion import USER, make_service
from tests.learning.test_speaking_services_and_api import OWNER, jam_service, speech
from tests.learning.test_voice_consent_and_focus import choose, make_chooser


def started_jam():
    service = jam_service(texts=['Synthetic speech for a consent regression.'])
    service.consent = Mock()
    service.consent.has_consent.return_value = True
    session = service.start(SimpleNamespace(id=OWNER), 'nature-season')
    return service, session


@pytest.mark.parametrize('read_fails', [False, True])
def test_jam_chunk_does_not_reach_speech_provider_after_revocation_or_consent_outage(read_fails):
    service, session = started_jam()
    service.consent.has_consent.return_value = False
    if read_fails:
        service.consent.has_consent.side_effect = RuntimeError('consent store unavailable')
    with pytest.raises(SpeakingPracticeError) as error:
        service.live(SimpleNamespace(id=OWNER), session.ticket, 0, speech())
    assert error.value.code == 'voice_consent_required'
    assert service.transcriber.calls == 0


def test_jam_chunk_discards_a_result_when_consent_is_revoked_during_transcription():
    service, session = started_jam()
    def revoke(*args, **kwargs):
        service.consent.has_consent.return_value = False
        return SpeechTranscript(text='Synthetic speech.', model='fake')
    service.transcriber.transcribe = Mock(side_effect=revoke)
    with pytest.raises(SpeakingPracticeError) as error:
        service.live(SimpleNamespace(id=OWNER), session.ticket, 0, speech())
    assert error.value.code == 'voice_consent_required'
    service.transcriber.transcribe.assert_called_once()


def test_jam_report_cannot_start_coaching_or_assessment_after_revocation_during_transcription():
    service, session = started_jam()
    def revoke(*args, **kwargs):
        service.consent.has_consent.return_value = False
        return SpeechTranscript(text='Synthetic speech.', model='fake')
    service.transcriber.transcribe = Mock(side_effect=revoke)
    service.coach, service.assessor, service.activity = Mock(), Mock(), Mock()
    with pytest.raises(SpeakingPracticeError) as error:
        service.report(SimpleNamespace(id=OWNER), session.ticket, speech())
    assert error.value.code == 'voice_consent_required'
    service.coach.generate_structured.assert_not_called()
    service.assessor.assess.assert_not_called()
    service.activity.record.assert_not_called()


@pytest.mark.parametrize('boundary', ['_review', '_pronunciation'])
def test_jam_report_discards_late_results_without_recording_activity_after_revocation(boundary):
    service, session = started_jam()
    service.activity = Mock()
    service._review = Mock(return_value=None)
    service._pronunciation = Mock(return_value=None)
    def revoke(*args, **kwargs):
        service.consent.has_consent.return_value = False
        return None
    getattr(service, boundary).side_effect = revoke
    with pytest.raises(SpeakingPracticeError) as error:
        service.report(SimpleNamespace(id=OWNER), session.ticket, speech())
    assert error.value.code == 'voice_consent_required'
    if boundary == '_review':
        service._pronunciation.assert_not_called()
    service.activity.record.assert_not_called()


@pytest.mark.parametrize('other_words_due', [False, True])
def test_explicit_empty_due_notebook_stays_the_selected_topic(other_words_due):
    selected, other = uuid4(), uuid4()
    chooser, notebooks = make_chooser(due=[other] if other_words_due else [],
                                      notebooks={'Chosen': [selected], 'Other': [other]})
    result = choose(chooser, notebooks['Chosen'])
    assert result is not None and result.topic_id == notebooks['Chosen']
    assert result.title == 'Chosen' and result.items == []
    chooser.catalog.select.assert_not_called()


def test_free_conversation_with_an_explicit_empty_focus_does_not_fall_back_to_unrelated_words():
    service = make_service()
    topic_id = uuid4()
    service.focus = Mock()
    service.focus.choose.return_value = SimpleNamespace(title='Chosen', topic_id=topic_id, items=[])
    prepared = service.prepare(USER, CompanionEntry.HOME, None, topic_id=topic_id)
    assert prepared.ticket.topic == 'Chosen'
    assert prepared.ticket.items == ()
    assert not prepared.focused

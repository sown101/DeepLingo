from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.speaking import (
    get_jam_practice_service,
    get_shadowing_practice_service,
    get_speaking_rate_limiter,
)
from app.platform.rate_limit import SlidingWindowLimiter
from app.modules.identity.contracts import CurrentUser
from app.main import app
from app.modules.learning.application.jam import JamPracticeService
from app.modules.learning.application.learned_items import LearnedItem, LearnedItemCatalog
from app.modules.learning.application.shadowing import ShadowingPracticeService
from app.modules.learning.application.speaking_ports import (
    NoSpeechDetected,
    SpeakingPracticeError,
    SpeechProviderFailure,
)
from app.modules.learning.application.speech_transcription import SpeechTranscript
from app.modules.learning.domain.speaking import (
    PronunciationErrorType,
    PronunciationResult,
    PronunciationScores,
    PronunciationWord,
)
from app.modules.learning.domain.speech_audio import SpeechAudio
from app.modules.learning.infrastructure.speech.jam_tickets import MAX_TOKEN_CHARS, SignedJamTicketCodec
from tests.learning.speaking_fixtures import pcm_silence, pcm_tone, speech_like_wav, wav_bytes

OWNER, OTHER = uuid4(), uuid4()


def result(score=82.0, text="Before the leaves fall."):
    return PronunciationResult(
        recognized_text=text,
        scores=PronunciationScores(pronunciation=score, accuracy=75, fluency=95, completeness=79, prosody=None),
        words=(PronunciationWord("before", 97, PronunciationErrorType.NONE, 80, 510),
               PronunciationWord("leaves", 40, PronunciationErrorType.MISPRONUNCIATION, 520, 820)),
    )


class FakeAssessor:
    provider_name = "fake"

    def __init__(self, outcome=None, languages=("en",)):
        self.outcome = outcome if outcome is not None else result()
        self.languages = languages
        self.calls = []

    def supports(self, language_code):
        return language_code in self.languages

    def assess(self, audio, *, reference_text, language_code):
        self.calls.append((reference_text, language_code))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


# --- Shadowing service -------------------------------------------------------------

@pytest.fixture
def shadowing():
    item, video_id, track_id, segment_id = uuid4(), uuid4(), uuid4(), uuid4()
    library, videos, transcripts, segments = Mock(), Mock(), Mock(), Mock()
    library.get_for_user.side_effect = lambda library_item_id, user_id: (
        SimpleNamespace(video_id=video_id) if (library_item_id, user_id) == (item, OWNER) else None)
    videos.get_by_id.return_value = SimpleNamespace(id=video_id, processing_status="transcript_ready",
                                                    original_language_code="en")
    transcripts.get_by_id.return_value = SimpleNamespace(id=track_id, video_id=video_id, is_original=True,
                                                         language_code="en")
    segments.get_by_id.side_effect = lambda value: (
        SimpleNamespace(id=segment_id, transcript_id=track_id, start_ms=1000, end_ms=4000,
                        text="  Before the leaves   fall. ") if value == segment_id else None)
    assessor = FakeAssessor()
    service = ShadowingPracticeService(library=library, videos=videos, transcripts=transcripts,
                                       segments=segments, assessor=assessor)
    return SimpleNamespace(service=service, item=item, segment_id=segment_id, assessor=assessor,
                           videos=videos, transcripts=transcripts, video_id=video_id)


def speech(ms=2000):
    return SpeechAudio(pcm_tone(ms))


def kind_of(callable_):
    with pytest.raises(SpeakingPracticeError) as raised:
        callable_()
    return raised.value.kind, raised.value.code


def test_shadowing_uses_server_reference_and_returns_safe_projection(shadowing):
    view = shadowing.service.assess(CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech())
    assert shadowing.assessor.calls == [("Before the leaves fall.", "en")]
    assert view.band.value == "good" and view.reference_duration_ms == 3000
    assert view.spoken_duration_ms == 740
    assert set(view.model_dump()) == {
        "library_item_id", "segment_id", "language_code", "reference_text", "recognized_text", "band",
        "scores", "words", "attempt_duration_ms", "reference_duration_ms", "spoken_duration_ms"}


def test_shadowing_rejects_wrong_owner_and_foreign_segments(shadowing):
    other = CurrentUser(id=OTHER)
    assert kind_of(lambda: shadowing.service.assess(other, shadowing.item, shadowing.segment_id, speech())) == (
        "not_found", "library_item_not_found")
    assert kind_of(lambda: shadowing.service.assess(CurrentUser(id=OWNER), shadowing.item, uuid4(), speech())) == (
        "not_found", "segment_not_found")
    shadowing.transcripts.get_by_id.return_value = SimpleNamespace(
        video_id=uuid4(), is_original=True, language_code="en")
    assert kind_of(lambda: shadowing.service.assess(
        CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech()))[1] == "segment_not_found"
    shadowing.transcripts.get_by_id.return_value = SimpleNamespace(
        video_id=shadowing.video_id, is_original=False, language_code="en")
    assert kind_of(lambda: shadowing.service.assess(
        CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech()))[1] == "segment_not_found"
    assert shadowing.assessor.calls == []


def test_shadowing_checks_readiness_language_and_audio_before_provider(shadowing):
    user = CurrentUser(id=OWNER)
    shadowing.videos.get_by_id.return_value = SimpleNamespace(
        id=shadowing.video_id, processing_status="pending", original_language_code="en")
    assert kind_of(lambda: shadowing.service.assess(user, shadowing.item, shadowing.segment_id, speech()))[1] == \
        "video_not_ready"
    shadowing.videos.get_by_id.return_value = SimpleNamespace(
        id=shadowing.video_id, processing_status="transcript_ready", original_language_code="en")
    assert kind_of(lambda: shadowing.service.assess(
        user, shadowing.item, shadowing.segment_id, SpeechAudio(pcm_silence(2000))))[1] == "no_speech_detected"
    assert kind_of(lambda: shadowing.service.assess(user, shadowing.item, shadowing.segment_id, speech(16_000)))[1] \
        == "audio_too_long"
    shadowing.assessor.languages = ()
    assert kind_of(lambda: shadowing.service.assess(user, shadowing.item, shadowing.segment_id, speech())) == (
        "unsupported", "speaking_language_unsupported")
    assert shadowing.assessor.calls == []


@pytest.mark.parametrize("outcome,expected", [
    (NoSpeechDetected(), ("invalid_input", "no_speech_detected")),
    (SpeechProviderFailure("busy"), ("unavailable", "speech_service_busy")),
    (SpeechProviderFailure("configuration"), ("unavailable", "speech_service_unavailable")),
])
def test_shadowing_provider_outcomes_are_never_learner_failure(shadowing, outcome, expected):
    shadowing.assessor.outcome = outcome
    assert kind_of(lambda: shadowing.service.assess(
        CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech())) == expected


def test_shadowing_records_only_the_attempt_in_the_practice_log_after_assessment(shadowing):
    # M1 S4: the fact of the attempt, never its score, audio or transcript.
    shadowing.service.practice_log = Mock()
    shadowing.service.assess(CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech())
    kwargs = shadowing.service.practice_log.record_shadowing.call_args.kwargs
    assert kwargs["user_id"] == OWNER and kwargs["library_item_id"] == shadowing.item
    assert kwargs["segment_id"] == shadowing.segment_id and set(kwargs) == {
        "user_id", "library_item_id", "transcript_id", "segment_id"}
    shadowing.service.practice_log.reset_mock()
    shadowing.assessor.outcome = SpeechProviderFailure("busy")
    kind_of(lambda: shadowing.service.assess(CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech()))
    shadowing.service.practice_log.record_shadowing.assert_not_called()


def test_shadowing_without_configured_provider_is_unavailable(shadowing):
    shadowing.service.assessor = None
    assert kind_of(lambda: shadowing.service.assess(
        CurrentUser(id=OWNER), shadowing.item, shadowing.segment_id, speech()))[1] == "speech_service_unavailable"


# --- JAM service ---------------------------------------------------------------------

ITEMS = [
    LearnedItem("11111111-1111-1111-1111-111111111111", "prefer", "vocabulary", "thích hơn", "practiced",
                ("prefer", "preferred")),
    LearnedItem("22222222-2222-2222-2222-222222222222", "usually", "vocabulary", "thường", "from_video",
                ("usually",)),
]


class FakeCatalog:
    def __init__(self, items=ITEMS):
        self.items = items

    def for_learner(self, user_id, **kwargs):
        return list(self.items)


class FakeCoach:
    provider_name = "fake"
    model_name = "fake-coach"

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.prompts = []

    def generate_structured(self, prompt, response_model, **kwargs):
        self.prompts.append(prompt)
        value = self.outputs.pop(0)
        if isinstance(value, Exception):
            raise value
        return response_model.model_validate(value)


class FakeTranscriber:
    def __init__(self, texts):
        self.texts = list(texts)
        self.calls = 0

    def transcribe(self, audio, *, language_code):
        self.calls += 1
        value = self.texts.pop(0)
        if isinstance(value, Exception):
            raise value
        return SpeechTranscript(text=value, model="fake")


PLAN = {
    "topic_prompt": "What is your favourite season?",
    "idea_starters": ["Name it.", "Describe the weather."],
    "hints": [
        {"item_id": ITEMS[0].concept_id, "tip": "Dùng khi so sánh các mùa.",
         "example": "I prefer autumn to summer.", "triggers": ["better", "prefer", "than summer", " season "]},
        {"item_id": "99999999-9999-9999-9999-999999999999", "tip": "invented", "example": "x", "triggers": []},
        {"item_id": ITEMS[1].concept_id, "tip": "Thói quen.", "example": "I go out a lot.", "triggers": ["weekend"]},
    ],
    "extra_phrases": [{"text": "golden leaves", "meaning": "lá vàng"}],
}


def jam_service(*, coach_outputs=(PLAN,), texts=(), assessor=None, preferences=None):
    if preferences is None:
        preferences = Mock()
        preferences.get_profile_for_user.return_value = SimpleNamespace(language_code="en",
                                                                         support_language_code="vi")
    return JamPracticeService(
        preferences=preferences, catalog=FakeCatalog(), coach=FakeCoach(coach_outputs),
        transcriber=FakeTranscriber(texts), assessor=assessor, tickets=SignedJamTicketCodec(b"k" * 32),
    )


def test_jam_start_accepts_only_known_items_and_cleans_model_output():
    service = jam_service()
    session = service.start(CurrentUser(id=OWNER), "nature-season")

    assert session.hint_source == "coach" and session.topic.title == "Mùa bạn thích nhất"
    assert [hint.id for hint in session.hints] == [ITEMS[0].concept_id, ITEMS[1].concept_id]
    assert session.hints[0].example == "I prefer autumn to summer."
    assert session.hints[1].example is None  # Example lacked the learned item.
    ticket = service.tickets.read(session.ticket)
    assert ticket.user_id == OWNER
    assert ticket.hints[0].triggers == ("better", "than summer", "season")
    assert "invented" not in session.model_dump_json()


def test_jam_start_drops_lowest_priority_hints_until_the_ticket_fits():
    # Long non-ASCII occurrence forms are escaped in the JWT payload and can overflow it.
    long_items = [
        LearnedItem(f"{index:08d}-0000-0000-0000-000000000000", f"mục {index}", "vocabulary", None, "from_video",
                    tuple(f"{'những lời nói rất dài của người học ' * 6}{index}-{form}" for form in range(4)))
        for index in range(6)
    ]
    service = jam_service(coach_outputs=(RuntimeError("provider down"),))
    service.catalog = FakeCatalog(long_items)

    session = service.start(CurrentUser(id=OWNER), "nature-season")

    ticket = service.tickets.read(session.ticket)
    assert len(session.ticket) <= MAX_TOKEN_CHARS
    assert 0 < len(session.hints) < len(long_items)
    assert [hint.id for hint in session.hints] == [hint.hint_id for hint in ticket.hints]
    assert [hint.id for hint in session.hints] == [item.concept_id for item in long_items[:len(session.hints)]]


def test_jam_start_falls_back_to_trusted_items_when_coach_fails():
    session = jam_service(coach_outputs=(RuntimeError("provider down"),)).start(CurrentUser(id=OWNER), None)
    assert session.hint_source == "basic"
    assert [hint.text for hint in session.hints] == ["prefer", "usually"]
    assert all(hint.tip is None for hint in session.hints)


def test_jam_start_requires_profile_known_topic_and_configured_speech():
    preferences = Mock()
    preferences.get_profile_for_user.return_value = None
    assert kind_of(lambda: jam_service(preferences=preferences).start(CurrentUser(id=OWNER), None))[1] == \
        "language_profile_required"
    assert kind_of(lambda: jam_service().start(CurrentUser(id=OWNER), "missing"))[1] == "jam_topic_not_found"
    service = jam_service()
    service.tickets = None
    assert kind_of(lambda: service.start(CurrentUser(id=OWNER), None))[0] == "unavailable"


def test_jam_live_is_bound_to_the_ticket_owner_and_skips_silence():
    service = jam_service(texts=["My favourite season is autumn, I usually walk"])
    session = service.start(CurrentUser(id=OWNER), "nature-season")
    assert kind_of(lambda: service.live(CurrentUser(id=OTHER), session.ticket, 0, speech()))[1] == \
        "jam_ticket_invalid"
    silent = service.live(CurrentUser(id=OWNER), session.ticket, 1, SpeechAudio(pcm_silence(3000)))
    assert silent.text == "" and service.transcriber.calls == 0
    live = service.live(CurrentUser(id=OWNER), session.ticket, 2, speech())
    assert live.used_hint_ids == [ITEMS[1].concept_id]
    assert live.suggested_hint_ids == [ITEMS[0].concept_id]
    assert kind_of(lambda: service.live(CurrentUser(id=OWNER), session.ticket, 31, speech()))[1] == \
        "jam_sequence_invalid"
    assert kind_of(lambda: service.live(CurrentUser(id=OWNER), "not-a-ticket", 0, speech()))[1] == \
        "jam_ticket_invalid"


def test_jam_report_keeps_only_grounded_feedback():
    review = {
        "summary": "Bạn nói rất tự nhiên.",
        "strengths": ["Ý rõ ràng", " "],
        "corrections": [
            {"quote": "they turns", "better": "they turn", "explanation": "Chủ ngữ số nhiều.", "kind": "grammar"},
            {"quote": "words never said", "better": "x", "explanation": "bịa", "kind": "grammar"},
            {"quote": "autumn", "better": "Autumn", "explanation": "giống hệt", "kind": "vocabulary"},
        ],
        "missed_opportunities": [
            {"item_id": ITEMS[0].concept_id, "example": "I prefer autumn."},
            {"item_id": ITEMS[1].concept_id, "example": "Already used."},
            {"item_id": "99999999-9999-9999-9999-999999999999", "example": "Invented."},
        ],
        "on_topic": True,
    }
    assessor = FakeAssessor(result(score=91))
    service = jam_service(coach_outputs=(PLAN, review), texts=["In autumn they turns red and I usually walk um"],
                          assessor=assessor)
    session = service.start(CurrentUser(id=OWNER), "nature-season")
    report = service.report(CurrentUser(id=OWNER), session.ticket, speech(8000))

    assert report.feedback_status == "ready"
    assert [item.quote for item in report.corrections] == ["they turns"]
    assert [(item.hint_id, item.text) for item in report.missed_opportunities] == [(ITEMS[0].concept_id, "prefer")]
    assert report.used_hint_ids == [ITEMS[1].concept_id]
    assert report.strengths == ["Ý rõ ràng"]
    assert report.metrics.filler_count == 1 and report.metrics.word_count == 10
    assert report.pronunciation.band.value == "excellent"
    assert assessor.calls[0] == ("In autumn they turns red and I usually walk um", "en")
    assert "they turns red" in service.coach.prompts[-1]


def test_jam_report_survives_coach_and_pronunciation_failures():
    service = jam_service(coach_outputs=(PLAN, RuntimeError("down")), texts=["I like autumn"],
                          assessor=FakeAssessor(SpeechProviderFailure("transport")))
    session = service.start(CurrentUser(id=OWNER), "nature-season")
    report = service.report(CurrentUser(id=OWNER), session.ticket, speech(5000))
    assert report.feedback_status == "unavailable" and report.summary is None
    assert report.transcript == "I like autumn" and report.pronunciation is None


def test_jam_report_rejects_silence_and_provider_outage():
    service = jam_service(texts=[SpeechProviderFailure("transport")])
    session = service.start(CurrentUser(id=OWNER), None)
    assert kind_of(lambda: service.report(CurrentUser(id=OWNER), session.ticket,
                                          SpeechAudio(pcm_silence(5000))))[1] == "no_speech_detected"
    assert kind_of(lambda: service.report(CurrentUser(id=OWNER), session.ticket, speech(5000)))[0] == "unavailable"


# --- Learned items projection --------------------------------------------------------

def test_learned_items_use_only_ready_same_language_library_videos_and_rank_practiced_first():
    from app.modules.content.domain.knowledge import Concept, ConceptType
    from app.modules.learner.domain.models import ConceptMastery

    ready, other_language, not_ready = uuid4(), uuid4(), uuid4()
    first_concept, second_concept = uuid4(), uuid4()
    library = Mock()
    library.list_for_user.return_value = [SimpleNamespace(video_id=value) for value in (ready, other_language, not_ready)]
    videos = Mock()
    videos.get_many_by_ids.side_effect = lambda ids: {value: SimpleNamespace(
        id=value, original_language_code="ja" if value == other_language else "en",
        learning_status="processing" if value == not_ready else "ready") for value in ids}
    meaning = {"concept_id": str(second_concept), "concept_sense_key": "sense", "source_language_code": "en",
               "target_language_code": "vi", "contextual_meaning": "thường xuyên"}
    learning_objects = Mock()
    learning_objects.list_for_videos.side_effect = lambda values: [
        SimpleNamespace(video_id=ready, concept_id=first_concept, evidence_text="prefers", raw_ai_diagnostics=None),
        SimpleNamespace(video_id=ready, concept_id=second_concept, evidence_text="usually",
                        raw_ai_diagnostics={"enrichments": {"vi": meaning}}),
    ] if values == [ready] else pytest.fail("only ready same-language videos are read")
    concepts = Mock()
    concepts.list_by_ids.return_value = [
        Concept(id=first_concept, language_code="en", type=ConceptType.VOCABULARY, canonical_text="prefer",
                normalized_text="prefer", sense_key="sense"),
        Concept(id=second_concept, language_code="en", type=ConceptType.VOCABULARY, canonical_text="usually",
                normalized_text="usually", sense_key="sense"),
    ]
    mastery = Mock()
    mastery.list_for_user_concepts.return_value = [ConceptMastery(
        user_id=OWNER, concept_id=second_concept, recognition=0.5, comprehension=0.5, listening=0.5, recall=0.5,
        production=0.5, speaking=0, overall=0.5, confidence=0.5, sample_count=2,
        last_assessed_at=datetime.now(UTC))]

    items = LearnedItemCatalog(library=library, videos=videos, learning_objects=learning_objects,
                               concepts=concepts, mastery=mastery).for_learner(
        OWNER, language_code="en", support_language_code="vi")

    assert [(item.text, item.source, item.meaning) for item in items] == [
        ("usually", "practiced", "thường xuyên"), ("prefer", "from_video", None)]
    assert items[1].forms == ("prefer", "prefers")


# --- HTTP surface ----------------------------------------------------------------------

class FakeShadowing:
    def __init__(self):
        self.calls = []

    def assess(self, user, library_item_id, segment_id, audio):
        self.calls.append((user.id, library_item_id, segment_id, audio.duration_ms))
        if segment_id.int == 0:
            raise SpeakingPracticeError("not_found", "segment_not_found", "Sentence not found.")
        from app.modules.learning.application.speaking_views import ShadowingAssessmentView, SpeakingScoresView
        return ShadowingAssessmentView(
            library_item_id=library_item_id, segment_id=segment_id, language_code="en", reference_text="Hi",
            recognized_text="Hi", band="good", words=[], attempt_duration_ms=audio.duration_ms,
            reference_duration_ms=1000, scores=SpeakingScoresView(pronunciation=80, accuracy=80, fluency=80,
                                                                  completeness=80))


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: CurrentUser(id=OWNER)
    shadowing_service = FakeShadowing()
    limiter = SlidingWindowLimiter({"shadowing": (2, 60), "jam_start": (1, 60), "jam_live": (5, 60),
                                    "jam_report": (1, 60)})
    jam = jam_service()
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_shadowing_practice_service] = lambda: shadowing_service
    app.dependency_overrides[get_jam_practice_service] = lambda: jam
    app.dependency_overrides[get_speaking_rate_limiter] = lambda: limiter
    try:
        yield SimpleNamespace(client=TestClient(app), shadowing=shadowing_service, jam=jam,
                              headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def shadowing_url(item):
    return f"/api/v1/v3/learner/me/library/videos/{item}/shadowing/assessments"


def test_shadowing_endpoint_requires_auth_and_valid_wav(api):
    item = uuid4()
    files = {"audio": ("a.wav", speech_like_wav(1500), "audio/wav")}
    assert api.client.post(shadowing_url(item), data={"segment_id": str(uuid4())}, files=files).status_code == 401
    bad = api.client.post(shadowing_url(item), headers=api.headers, data={"segment_id": str(uuid4())},
                          files={"audio": ("a.wav", wav_bytes(pcm_tone(1000), rate=44_100), "audio/wav")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "audio_format_unsupported"
    too_large = api.client.post(shadowing_url(item), headers=api.headers, data={"segment_id": str(uuid4())},
                                files={"audio": ("a.wav", b"0" * 2_600_001, "audio/wav")})
    assert too_large.status_code == 413
    assert api.shadowing.calls == []


def test_shadowing_endpoint_maps_results_errors_and_rate_limits(api):
    item, segment = uuid4(), uuid4()
    files = {"audio": ("a.wav", speech_like_wav(1500), "audio/wav")}
    ok = api.client.post(shadowing_url(item), headers=api.headers, data={"segment_id": str(segment)}, files=files)
    assert ok.status_code == 200 and ok.json()["scores"]["pronunciation"] == 80
    assert api.shadowing.calls == [(OWNER, item, segment, 1500)]
    missing = api.client.post(shadowing_url(item), headers=api.headers,
                              data={"segment_id": "00000000-0000-0000-0000-000000000000"},
                              files={"audio": ("a.wav", speech_like_wav(1500), "audio/wav")})
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "segment_not_found"
    limited = api.client.post(shadowing_url(item), headers=api.headers, data={"segment_id": str(segment)},
                              files={"audio": ("a.wav", speech_like_wav(1500), "audio/wav")})
    assert limited.status_code == 429 and limited.json()["detail"]["code"] == "speaking_rate_limited"


def test_jam_endpoints_round_trip_ticket_and_reject_client_authority(api):
    topics = api.client.get("/api/v1/v3/learner/me/speaking/jam/topics", headers=api.headers)
    assert topics.status_code == 200 and len(topics.json()["topics"]) >= 20
    forged = api.client.post("/api/v1/v3/learner/me/speaking/jam/sessions", headers=api.headers,
                             json={"topic_id": "nature-season", "hints": ["x"]})
    assert forged.status_code == 422
    started = api.client.post("/api/v1/v3/learner/me/speaking/jam/sessions", headers=api.headers,
                              json={"topic_id": "nature-season"})
    assert started.status_code == 200
    ticket = started.json()["ticket"]
    api.jam.transcriber.texts = ["I usually walk in autumn"]
    live = api.client.post("/api/v1/v3/learner/me/speaking/jam/live", headers=api.headers,
                           data={"ticket": ticket, "sequence": "0"},
                           files={"audio": ("c.wav", speech_like_wav(3000), "audio/wav")})
    assert live.status_code == 200 and live.json()["used_hint_ids"] == [ITEMS[1].concept_id]
    tampered = api.client.post("/api/v1/v3/learner/me/speaking/jam/live", headers=api.headers,
                               data={"ticket": ticket[:-3] + "abc", "sequence": "1"},
                               files={"audio": ("c.wav", speech_like_wav(3000), "audio/wav")})
    assert tampered.status_code == 422 and tampered.json()["detail"]["code"] == "jam_ticket_invalid"
    second_start = api.client.post("/api/v1/v3/learner/me/speaking/jam/sessions", headers=api.headers, json={})
    assert second_start.status_code == 429


def test_rate_limiter_window_expires():
    now = [0.0]
    limiter = SlidingWindowLimiter({"a": (1, 10)}, clock=lambda: now[0])
    assert limiter.allow("u", "a") and not limiter.allow("u", "a") and limiter.allow("v", "a")
    now[0] = 10.5
    assert limiter.allow("u", "a")

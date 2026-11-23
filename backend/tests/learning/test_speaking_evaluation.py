"""Evaluation of a speaking session by criteria (owner 2026-11-23, option C). No provider is called."""
import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.modules.learning.application.agent.conversation import dump_state, load_state
from app.modules.learning.application.speaking_evaluation import (
    CRITERIA,
    JudgedCriterion,
    Judgement,
    SessionSnapshot,
    SpeakingEvaluationService,
    measured,
)
from app.modules.learning.domain.companion import CompanionEntry
from app.modules.learning.application.agent.realtime_port import TranscriptPiece, TurnComplete
from tests.learning.test_companion import ITEM_ID, USER, make_service, speech, turn_output
from tests.learning.test_conversation_pronunciation import FakeAssessor
from tests.learning.test_realtime_companion import FakeChannel, FakeVoice, auth, run, service as voice_service, start

NOW = datetime(2026, 11, 23, 10, tzinfo=UTC)


class FakeStore:
    def __init__(self):
        self.rows = {}

    def create(self, session_id, user_id, *, language_code, channel):
        self.rows.setdefault(session_id, {"user_id": user_id, "language_code": language_code, "channel": channel,
                                          "status": "pending", "criteria": None, "summary": None,
                                          "next_step": None, "occurred_at": NOW.isoformat()})

    def complete(self, session_id, *, criteria, summary, next_step, model):
        self.rows[session_id].update(status="completed", criteria=criteria, summary=summary, next_step=next_step,
                                     model=model)

    def fail(self, session_id, code):
        self.rows[session_id].update(status="failed", error_code=code)

    def get(self, session_id, user_id):
        row = self.rows.get(session_id)
        return row if row and row["user_id"] == user_id else None


class FakeJudge:
    model_name = "fake-judge"
    provider_name = "fake"

    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def generate_structured(self, prompt, response_model, *, system_prompt=None, temperature=0.2, max_tokens=2000):
        self.calls.append((json.loads(prompt), system_prompt, response_model))
        if self.fail:
            raise RuntimeError("provider down")
        part = JudgedCriterion(score=3, comment="Bạn trả lời đúng ý.")
        return Judgement(grammar=part, vocabulary=part.model_copy(update={"score": 4}), interaction=part,
                         summary="Buổi nói ổn.", next_step="Luyện thì quá khứ.")


class Immediate:
    """Runs the background work at once, so a test sees its result."""

    def submit(self, fn, *args):
        fn(*args)


def snapshot(**overrides):
    values = dict(session_id=uuid4(), user_id=uuid4(), channel="voice", language_code="en",
                  support_language_code="vi", level="A2",
                  transcript=[("companion", "Do you like flying?"), ("learner", "Yes I like fly to Hanoi.")],
                  learner_turns=4, spoken_ms=20_000, help_received=1, corrections=1, error_codes=["verb_form"],
                  pronunciation=[82.0, 78.0], fluency=[70.0, 60.0])
    values.update(overrides)
    return SessionSnapshot(**values)


def evaluation(model=None, store=None):
    return SpeakingEvaluationService(store=store or FakeStore(), model=model or FakeJudge(), executor=Immediate(),
                                     clock=lambda: NOW)


# --- What the server measures ---------------------------------------------------------------------

def test_pronunciation_and_fluency_are_banded_azure_averages_and_independence_counts_the_help():
    scores = measured(snapshot(pronunciation=[92.0, 88.0], fluency=[55.0, 45.0], help_received=2, learner_turns=4))
    assert scores["pronunciation"] == {"score": 5, "value": 90.0}
    assert scores["fluency"] == {"score": 2, "value": 50.0}
    assert scores["independence"] == {"score": 2, "value": 0.5}
    assert measured(snapshot(help_received=0))["independence"]["score"] == 5


def test_one_scored_turn_or_none_is_too_little_to_measure_pronunciation_or_fluency():
    scores = measured(snapshot(pronunciation=[90.0], fluency=[]))
    assert scores["pronunciation"] is None and scores["fluency"] is None


# --- The service -------------------------------------------------------------------------------------

def test_a_long_enough_session_is_judged_and_stored_with_all_six_criteria():
    judge, store = FakeJudge(), FakeStore()
    data = snapshot()
    reference = evaluation(judge, store).submit(data)
    assert reference == {"session_id": str(data.session_id), "status": "pending"}
    row = store.rows[data.session_id]
    assert row["status"] == "completed" and set(row["criteria"]) == set(CRITERIA)
    assert row["criteria"]["grammar"] == {"score": 3, "comment": "Bạn trả lời đúng ý."}
    assert row["criteria"]["vocabulary"]["score"] == 4 and row["criteria"]["pronunciation"]["score"] == 4
    assert row["summary"] == "Buổi nói ổn." and row["next_step"] == "Luyện thì quá khứ."
    sent, system, _ = judge.calls[0]
    assert sent["level"] == "A2" and sent["support_language"] == "vi" and sent["error_kinds"] == ["verb_form"]
    assert sent["conversation"][-1] == {"role": "learner", "text": "Yes I like fly to Hanoi."}
    assert sent["measured_scores"] == {"pronunciation": 4, "fluency": 3, "independence": 3}
    assert "Never state a CEFR" in system
    assert "Hanoi" not in json.dumps(row, default=str)  # the learner's words are not stored


def test_a_short_session_is_not_evaluated_and_nothing_is_stored():
    judge, store = FakeJudge(), FakeStore()
    data = snapshot(learner_turns=3, spoken_ms=59_000)
    assert evaluation(judge, store).submit(data)["status"] == "too_short"
    assert store.rows == {} and judge.calls == []
    # Either threshold is enough: a minute of speech in fewer turns is evaluated.
    assert evaluation(judge, store).submit(snapshot(learner_turns=2, spoken_ms=60_000))["status"] == "pending"


def test_a_model_failure_marks_the_evaluation_failed_and_no_model_means_unavailable():
    store = FakeStore()
    data = snapshot()
    evaluation(FakeJudge(fail=True), store).submit(data)
    assert store.rows[data.session_id]["status"] == "failed"
    service = SpeakingEvaluationService(store=FakeStore(), model=None, executor=Immediate())
    assert service.submit(snapshot())["status"] == "unavailable" and service.store.rows == {}


def test_the_result_belongs_to_its_learner_and_a_lost_pending_one_reads_as_failed():
    store = FakeStore()
    data = snapshot()
    service = evaluation(FakeJudge(), store)
    service.submit(data)
    result = service.result(data.user_id, data.session_id)
    assert result["status"] == "completed" and result["criteria"]["interaction"]["score"] == 3
    assert service.result(uuid4(), data.session_id) is None
    store.create(lost := uuid4(), data.user_id, language_code="en", channel="text")
    service.clock = lambda: NOW + timedelta(minutes=6)
    assert service.result(data.user_id, lost) == {"session_id": str(lost), "status": "failed", "criteria": None,
                                                  "summary": None, "next_step": None}


# --- Channels ----------------------------------------------------------------------------------------

def test_the_voice_channel_sends_the_evaluation_reference_when_the_session_ends():
    voice = FakeVoice()
    relay = voice_service(voice=voice)
    relay.evaluations = Mock()
    relay.evaluations.submit.side_effect = lambda data: {"session_id": str(data.session_id), "status": "pending"}
    relay.setup.end_conversation = lambda *args: []
    channel = FakeChannel([auth(), start()])

    async def scenario():
        task = asyncio.create_task(relay.run(channel))
        await asyncio.sleep(0.05)
        for said in ("I like flying.", "I went to Hanoi.", "It was fun.", "Yes, again."):
            for event in (TranscriptPiece("learner", said), TranscriptPiece("companion", "Nice! Tell me more."),
                          TurnComplete()):
                await voice.connection.events_queue.put(event)
            await asyncio.sleep(0.02)
        await channel.inbound.put(("text", '{"type": "end"}'))
        await task

    run(scenario())
    data = relay.evaluations.submit.call_args.args[0]
    assert data.channel == "voice" and data.learner_turns == 4 and data.support_language_code == "vi"
    assert ("learner", "I went to Hanoi.") in data.transcript
    assert channel.json[-1]["type"] == "ended"
    assert channel.json[-1]["evaluation"] == {"session_id": str(data.session_id), "status": "pending"}


def test_the_text_channel_keeps_the_counts_between_turns_and_evaluates_at_finish():
    service = make_service(outputs=[turn_output(), turn_output(correction={
        "quote": "I enjoy fly", "suggestion": "I enjoy flying", "note_support": "Dùng V-ing.", "kind": "verb_form"}),
        turn_output()], texts=["I enjoy fly", "Every summer"])
    service.pronunciation = FakeAssessor()
    service.evaluations = Mock()
    service.evaluations.submit.side_effect = lambda data: {"session_id": str(data.session_id), "status": "pending"}
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    first = service.turn(USER, opened.session_ticket, speech())
    second = service.turn(USER, first.session_ticket, speech())
    closed = service.finish(USER, second.session_ticket)
    data = service.evaluations.submit.call_args.args[0]
    assert data.channel == "text" and data.learner_turns == 2 and data.corrections == 1
    assert data.pronunciation == [FakeAssessor().outcome.scores.pronunciation] * 2
    assert closed.evaluation == {"session_id": str(data.session_id), "status": "pending"}


def test_a_text_state_saved_before_evaluations_still_loads():
    service = make_service()
    opened = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    session = service._load(USER, service._reference(USER, opened.session_ticket))
    state = dump_state(session)
    for key in ("learner_turns", "corrections", "hints", "suggestions", "errors"):
        del state["counts"][key]
    del state["evidence"]["pron"]
    loaded = load_state(state, USER, session.id)
    assert loaded.learner_turns == 0 and loaded.pron_scores == [] and loaded.error_codes == []


# --- Route -------------------------------------------------------------------------------------------

def test_the_route_reads_only_the_learners_own_evaluation_and_is_not_cached():
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.speaking import get_speaking_evaluation_service
    from app.main import app
    from app.modules.identity.contracts import CurrentUser

    owner = CurrentUser(id=uuid4())
    store, data = FakeStore(), snapshot()
    data = snapshot(user_id=owner.id)
    service = evaluation(FakeJudge(), store)
    service.submit(data)
    verifier = Mock()
    verifier.verify.side_effect = lambda token: owner
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_speaking_evaluation_service] = lambda: service
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer owner.test.jwt"}
        url = "/api/v1/v3/learner/me/speaking-evaluations/"
        assert client.get(url + str(data.session_id)).status_code == 401
        response = client.get(url + str(data.session_id), headers=headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["status"] == "completed"
        assert client.get(url + str(uuid4()), headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()

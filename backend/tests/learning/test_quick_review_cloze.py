"""Stored cloze sources, delivery and independent recall scheduling, without providers."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learning import get_quick_review_service
from app.bootstrap.wiring.learning import _RecognitionSchedule
from app.kernel.activity_types import ActivityType
from app.main import app
from app.modules.content.domain.example_sentences import ExampleSourceKind
from app.modules.learning.application.execution import ExecutionDeliveryService, takes_no_answer
from app.modules.learning.application.quick_review import DueReviewCard, QuickReviewError
from app.modules.learning.domain.quick_review import QuickReviewQuestionUnavailable, build_quick_review_cloze
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.review.domain.models import ReviewMode
from tests.learning.test_quick_review import USER, batch, concept, notebook_service


def question(**overrides):
    args = dict(concept_id=uuid4(), language_code="en", sentence="We PUT OFF the trip.",
                target_form="put off", correct_meaning="To delay.", example_source_kind="corpus",
                example_sentence_id=uuid4())
    return build_quick_review_cloze(**(args | overrides))


def test_cloze_uses_the_written_occurrence_and_delivers_no_answer_key():
    concept_id, example_id = uuid4(), uuid4()
    built = question(concept_id=concept_id, example_sentence_id=example_id)
    assert built.expected_response_payload == {"answer": "PUT OFF"}
    session = LearningSession(id=uuid4(), user_id=USER.id, language_code="en", type="practice")
    activity = SessionActivity(
        id=uuid4(), session_id=session.id, concept_id=concept_id, example_sentence_id=example_id,
        activity_type=ActivityType.CLOZE, position=1, status="active",
        prompt_payload=built.prompt_payload, expected_response_payload=built.expected_response_payload,
    )
    assert not takes_no_answer(activity)
    delivered = ExecutionDeliveryService(context=Mock()).get_listed_execution(USER, activity, session)
    assert delivered.activity.execution.cloze_text == "Gợi ý: To delay.\n\nWe ______ the trip."
    assert set(delivered.activity.execution.model_dump()) == {"cloze_text"}


@pytest.mark.parametrize("overrides", [
    {"sentence": None}, {"sentence": "We put off, then put off again."},
    {"sentence": "We start tomorrow.", "target_form": "art"},
    {"sentence": "put off"}, {"sentence": "We ______ the trip."},
    {"language_code": "zh", "sentence": "我喜欢 xuéxí。", "target_form": "xuéxí"},
    {"example_sentence_id": None},
    {"sentence": "We have café today.", "target_form": "cafe"},
])
def test_unsafe_or_missing_cloze_source_is_not_a_question(overrides):
    with pytest.raises(QuickReviewQuestionUnavailable):
        question(**overrides)


def test_chinese_cloze_has_a_hanzi_key():
    built = question(language_code="zh", sentence="我喜欢学习中文。", target_form="学习", correct_meaning="Học tập")
    assert built.expected_response_payload == {"answer": "学习"}
    assert built.prompt_payload["cloze_text"] == "Gợi ý: Học tập\n\n我喜欢______中文。"


def cloze_service(words, *, due=()):
    service, sessions = notebook_service(words=words)
    service.recall_schedule = Mock()
    service.recall_schedule.due_cards.return_value = list(due)
    service.recall_schedule.scheduled_concept_ids.return_value = set()
    return service, sessions


def test_recall_due_before_new_words_without_reading_choice_schedule_or_distractors():
    newer, due = concept("run", "To move quickly."), concept("put off", "To delay.")
    card = DueReviewCard(uuid4(), due.id, 4)
    service, sessions = cloze_service([newer, due], due=[card])

    preview = service.preview(USER, question_type="cloze")
    service.start(USER, question_type="cloze")

    assert (preview.due_count, preview.new_count) == (1, 1)
    items = batch(sessions)["items"]
    assert [item["concept_id"] for item in items] == [str(due.id), str(newer.id)]
    assert items[0]["review_state_id"] == str(card.review_state_id)
    assert items[0]["source_review_state_version"] == 4
    assert all(item["prompt_payload"]["activity_kind"] == "cloze" for item in items)
    service.schedule.due_cards.assert_not_called()
    service.glosses.sample_sense_glosses.assert_not_called()


def test_future_recall_card_is_not_reissued_as_new():
    word = concept("run", "To move quickly.")
    service, sessions = cloze_service([word])
    service.recall_schedule.scheduled_concept_ids.return_value = {word.id}
    with pytest.raises(QuickReviewError, match="Nothing to review"):
        service.start(USER, question_type="cloze")
    assert batch(sessions)["items"] == []


def test_changing_question_type_abandons_the_old_batch_and_same_type_resumes():
    word = concept("put off", "To delay.")
    service, sessions = cloze_service([word])
    old = SimpleNamespace(id=uuid4(), status="active")
    sessions.open_quick_review_session.return_value = old
    service.activities.list_for_session.return_value = [SimpleNamespace(
        id=uuid4(), concept_id=word.id, prompt_payload={"activity_kind": "mcq"})]
    started = service.start(USER, question_type="cloze")
    sessions.abandon_quick_review_session.assert_called_once_with(session_id=old.id, user_id=USER.id)

    sessions.open_quick_review_session.return_value = SimpleNamespace(id=started.session_id, status="active")
    sessions.start_or_resume_quick_review_session.reset_mock()
    resumed = service.start(USER, question_type="cloze")
    assert resumed.session_id == started.session_id and resumed.created is False
    sessions.start_or_resume_quick_review_session.assert_not_called()


def test_concurrent_other_question_type_is_not_delivered():
    word = concept("put off", "To delay.")
    service, sessions = cloze_service([word])
    service.activities.list_for_session.return_value = [SimpleNamespace(
        id=uuid4(), concept_id=word.id, prompt_payload={"activity_kind": "mcq"})]
    sessions.start_or_resume_quick_review_session.side_effect = lambda **kwargs: (
        SimpleNamespace(id=uuid4(), status="active"), False)
    with pytest.raises(QuickReviewError) as exc:
        service.start(USER, question_type="cloze")
    assert exc.value.code == "quick_review_scope_changed"


def test_recall_schedule_queries_only_its_mode():
    states = Mock()
    states.list_due_for_user.return_value = []
    states.list_for_user_concepts.return_value = []
    schedule = _RecognitionSchedule(states, review_mode=ReviewMode.MEANING_TO_CONCEPT)
    schedule.due_cards(USER.id, now=None, limit=10)
    schedule.scheduled_concept_ids(USER.id, [uuid4()])
    assert states.list_due_for_user.call_args.kwargs["review_mode"] == ReviewMode.MEANING_TO_CONCEPT
    assert states.list_for_user_concepts.call_args.kwargs["review_mode"] == ReviewMode.MEANING_TO_CONCEPT


@pytest.mark.parametrize("method, path", [("GET", "quick-review"), ("POST", "quick-review/sessions")])
def test_existing_endpoints_accept_cloze_selector_and_reject_other_types(monkeypatch, method, path):
    word = concept("put off", "To delay.")
    service, sessions = cloze_service([word])
    verifier = Mock()
    verifier.verify.return_value = USER
    monkeypatch.setitem(app.dependency_overrides, get_jwt_verifier, lambda: verifier)
    monkeypatch.setitem(app.dependency_overrides, get_quick_review_service, lambda: service)
    client = TestClient(app)
    headers = {"Authorization": "Bearer cloze.test.jwt"}
    group_id = uuid4()
    url = f"/api/v1/v3/learner/me/{path}?group_id={group_id}"
    try:
        response = client.request(method, url + "&question_type=cloze", headers=headers)
        assert response.status_code == 200
        if method == "GET":
            assert response.json()["new_count"] == 1
        else:
            assert batch(sessions)["items"][0]["prompt_payload"]["activity_kind"] == "cloze"
        assert service.notebooks.concept_ids_for.call_args.args == (USER.id, group_id)
        reads = service.recall_schedule.due_cards.call_count
        invalid = client.request(method, url + "&question_type=dictation", headers=headers)
        assert invalid.status_code == 422
        assert service.recall_schedule.due_cards.call_count == reads
    finally:
        client.close()


# --- A saved word with no sentence to fill in ---------------------------------------------------

def missing_form_example(word):
    return SimpleNamespace(id=uuid4(), concept_id=word.id, language_code="en", text="Nothing here has that form.",
                           target_form=word.canonical_text, source_kind=ExampleSourceKind.DICTIONARY)


def writing_service(words):
    """A service whose writer stores one usable sentence for the word it is asked about."""
    service, sessions = cloze_service(words)
    stored = {word.id: [missing_form_example(word)] for word in words}
    service.examples.list_for_concept.side_effect = lambda concept_id: stored[concept_id]

    def write(user, concept_id):
        word = next(item for item in words if item.id == concept_id)
        stored[concept_id] = [*stored[concept_id], SimpleNamespace(
            id=uuid4(), concept_id=concept_id, language_code="en", text=f"I want to {word.canonical_text} today.",
            target_form=word.canonical_text, source_kind=ExampleSourceKind.GENERATED)]

    service.cloze_examples = Mock()
    service.cloze_examples.write.side_effect = write
    return service, sessions


def test_start_writes_a_sentence_for_a_word_without_one_and_asks_it():
    word = concept("book", "To reserve.")
    service, sessions = writing_service([word])

    service.start(USER, question_type="cloze")

    service.cloze_examples.write.assert_called_once_with(USER, word.id)
    item = batch(sessions)["items"][0]
    assert item["expected_response_payload"] == {"answer": "book"}
    assert "______" in item["prompt_payload"]["cloze_text"]


def test_preview_never_writes():
    word = concept("book", "To reserve.")
    service, _ = writing_service([word])

    preview = service.preview(USER, question_type="cloze")

    service.cloze_examples.write.assert_not_called()
    assert preview.new_count == 0


def test_choice_questions_never_write():
    word = concept("book", "To reserve.")
    service, _ = writing_service([word])
    service.glosses.sample_sense_glosses.return_value = [("a", "Meaning a."), ("b", "Meaning b."), ("c", "Meaning c.")]

    service.start(USER)

    service.cloze_examples.write.assert_not_called()


def test_one_start_writes_for_at_most_three_words():
    words = [concept(f"word{index}", f"Meaning {index}.") for index in range(6)]
    service, _ = writing_service(words)
    service.cloze_examples.write.side_effect = RuntimeError("provider down")

    with pytest.raises(QuickReviewError) as raised:
        service.start(USER, question_type="cloze")

    assert raised.value.code == "quick_review_empty"
    assert service.cloze_examples.write.call_count == 3

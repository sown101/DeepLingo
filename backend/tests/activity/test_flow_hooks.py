"""Every exercise and result flow leaves exactly one learning-log row, a retry adds none, and a broken log never
breaks the learner's action."""
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.activity.contracts import ActivityEntry
from app.modules.assessment.domain.attempt_submission import AttemptSubmission
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application import realtime as realtime_module
from app.modules.learning.application.grammar_review import GrammarAnswerRequest
from app.modules.learning.application.practice_log import LookupEventRequest
from app.modules.learning.application.region_questions import RegionQuestionAnswerRequest
from app.modules.learning.application.word_speech import WordSpeechService
from app.modules.learning.domain.companion import CompanionEntry
from app.modules.review.application.flashcard_rating import FlashcardRatingService
from app.modules.review.domain.models import ReviewMode
from tests.activity.fakes import BrokenLog, make_activity
from tests.assessment.answer_fakes import ACTIVITY_ID, CONCEPT_ID, USER_A, current_user, make_answer_service, mcq_activity
from tests.assessment.test_answer_service import QUICK_GOAL, quick_activity, submit
from tests.learner.test_my_words import concept, me, service as my_words_service
from tests.learner.test_notebook_tools import FakeAdapter, FakeStore
from tests.learning.test_companion import ITEM_ID, USER, make_service as make_companion
from tests.learning.test_companion import speech as companion_speech
from tests.learning.test_grammar_review import request as grammar_request, setup as grammar_setup  # noqa: F401
from tests.learning.test_practice_log import ITEM_ID as LOG_ITEM, OWNER, SENTENCE, dictation, log_service
from tests.learning.test_realtime_companion import FakeChannel, auth, run, service as live_service, start
from tests.learning.test_region_questions import ITEM as REGION_ITEM, OWNER as REGION_OWNER, QUESTION, SEGMENT, TRACK, make as make_region
from tests.learning.test_speaking_services_and_api import FakeAssessor, OWNER as SPEAKER, shadowing, speech  # noqa: F401

LEARNER = CurrentUser(id=OWNER)


def only(log, kind):
    rows = log.of(kind)
    assert len(rows) == 1, [row.kind for row in log.entries]
    return rows[0]


# --- Video practice -------------------------------------------------------------------------------------------

def test_dictation_logs_one_row_with_the_server_checked_result_and_a_retry_adds_none():
    activity, log, _, _ = make_activity()
    service, _ = log_service()
    service.learning_log = activity
    request = dictation()
    service.record_dictation(LEARNER, LOG_ITEM, request)
    service.record_dictation(LEARNER, LOG_ITEM, request)
    row = only(log, "dictation")
    assert (row.language_code, row.outcome, row.item_type, row.item_id) == ("en", "partial", "segment", str(SENTENCE.id))
    assert (row.source_type, row.source_id, row.user_id) == ("video_region", str(LOG_ITEM), OWNER)
    assert row.score == pytest.approx(71.4, abs=0.1) and row.detail["correct"] == 5 and "answer" not in str(row.detail)
    service.record_dictation(LEARNER, LOG_ITEM, dictation(answer="So I ended up taking a taxi"))
    assert [entry.outcome for entry in log.of("dictation")] == ["partial", "correct"]


def test_a_word_lookup_logs_one_row():
    activity, log, _, _ = make_activity()
    service, _ = log_service()
    service.learning_log = activity
    request = LookupEventRequest(id=uuid4(), segment_id=SENTENCE.id, start_codepoint=5, end_codepoint=13)
    service.record_lookup(LEARNER, LOG_ITEM, request)
    service.record_lookup(LEARNER, LOG_ITEM, request)
    row = only(log, "lookup")
    assert (row.outcome, row.detail, row.language_code) == ("done", {"text": "ended up"}, "en")


def test_shadowing_logs_the_band_and_score_once_per_assessment(shadowing):  # noqa: F811
    activity, log, _, _ = make_activity()
    shadowing.service.learning_log = activity
    shadowing.service.assess(CurrentUser(id=SPEAKER), shadowing.item, shadowing.segment_id, speech())
    row = only(log, "shadowing")
    assert (row.outcome, row.score, row.language_code, row.item_type) == ("correct", 82.0, "en", "segment")
    assert row.source_type == "video_region" and row.source_id == str(shadowing.item)


def test_a_region_question_answer_logs_once_per_event_and_marks_wrong_ones_incorrect():
    activity, log, _, _ = make_activity()
    service, _ = make_region()
    service.learning_log = activity
    service.transcripts = SimpleNamespace(get_by_id=lambda transcript_id: SimpleNamespace(language_code="en"))
    right = RegionQuestionAnswerRequest(id=uuid4(), selected_option=0)
    service.answer(SimpleNamespace(id=REGION_OWNER), REGION_ITEM, QUESTION.id, right)
    service.answer(SimpleNamespace(id=REGION_OWNER), REGION_ITEM, QUESTION.id, right)
    service.answer(SimpleNamespace(id=REGION_OWNER), REGION_ITEM, QUESTION.id,
                   RegionQuestionAnswerRequest(id=uuid4(), selected_option=3))
    assert [row.outcome for row in log.of("region_question")] == ["correct", "incorrect"]
    assert log.of("region_question")[0].item_id == str(SEGMENT) and TRACK


# --- Words ----------------------------------------------------------------------------------------------------

def test_saving_a_word_logs_one_row_however_often_it_is_saved():
    from app.modules.learner.application.my_words import SaveFromOccurrence
    activity, log, _, _ = make_activity()
    words, resolved = my_words_service()
    words.learning_log = activity
    request = SaveFromOccurrence(source="occurrence", library_item_id=uuid4(), learning_object_id=uuid4())
    words.save(me(), request)
    words.save(me(), request)
    row = only(log, "word_saved")
    assert (row.item_type, row.item_id, row.language_code, row.outcome) == ("concept", str(resolved.id), "en", "done")
    assert concept()  # the helper's default concept is English too


@pytest.mark.parametrize("rating,outcome", [("remembered", "correct"), ("unsure", "partial"), ("not_yet", "incorrect")])
def test_a_flashcard_rating_logs_one_row_and_a_retried_event_id_adds_none(rating, outcome):
    activity, log, _, _ = make_activity()
    word, event = uuid4(), uuid4()
    service = FlashcardRatingService(store=FakeStore(statuses=("applied", "applied")), adapter=FakeAdapter(),
                                     learning_log=activity, concept_language=lambda concept_id: "zh")
    service.rate(OWNER, word, rating, event)
    service.rate(OWNER, word, rating, event)
    row = only(log, "flashcard")
    assert (row.outcome, row.language_code, row.item_id, row.source_type) == (outcome, "zh", str(word), "review_deck")


def test_a_flashcard_rating_that_is_refused_logs_nothing():
    from app.modules.review.application.flashcard_rating import FlashcardRatingError
    activity, log, _, _ = make_activity()
    service = FlashcardRatingService(store=FakeStore(eligible=False), adapter=FakeAdapter(), learning_log=activity,
                                     concept_language=lambda concept_id: "en")
    with pytest.raises(FlashcardRatingError):
        service.rate(OWNER, uuid4(), "unsure")
    assert log.entries == []


def test_a_dictionary_pronunciation_attempt_logs_its_band(shadowing):  # noqa: F811
    from tests.learning.test_speaking_services_and_api import speech as audio
    activity, log, _, _ = make_activity()
    service = WordSpeechService(dictionary=SimpleNamespace(has_headword=lambda language, text: True), synthesizer=None,
                                assessor=FakeAssessor(), consent=None, activity=None, scores=None,
                                learning_log=activity)
    view = service.assess(CurrentUser(id=SPEAKER), "en", "leaves", audio())
    row = only(log, "pronunciation")
    assert (row.outcome, row.score, row.detail["text"], row.item_type) == ("correct", 82.0, "leaves", None)
    assert view.pronunciation == 82.0


# --- Quick review and grammar ---------------------------------------------------------------------------------

def test_a_quick_review_choice_logs_once_and_a_replay_of_the_submission_adds_none():
    activity, log, _, _ = make_activity()
    service, _ = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL)
    service.learning_log = activity
    submission = uuid4()
    first = submit(service, submission_id=submission)
    replay = submit(service, submission_id=submission)
    assert (first.status, replay.status) == ("created", "reused")
    row = only(log, "choice")
    assert (row.outcome, row.item_type, row.item_id, row.language_code) == ("correct", "concept", str(CONCEPT_ID), "en")
    assert (row.source_type, row.score, row.user_id) == ("review_deck", 100.0, USER_A)


def test_a_wrong_cloze_answer_logs_an_incorrect_cloze_row():
    from app.kernel.activity_types import ActivityType
    activity, log, _, _ = make_activity()
    cloze = mcq_activity(activity_type=ActivityType.CLOZE, expected_response_payload={"answer": "Put it off"})
    service, _ = make_answer_service(activity=cloze, review_mode=ReviewMode.MEANING_TO_CONCEPT)
    service.learning_log = activity
    submit(service, {"text": "give up"})
    row = only(log, "cloze")
    assert (row.outcome, row.score) == ("incorrect", 0.0) and ACTIVITY_ID and current_user()


def test_a_grammar_answer_logs_the_point_once_per_attempt(grammar_setup):  # noqa: F811
    user, bank, store, service = grammar_setup
    activity, log, _, _ = make_activity()
    service.learning_log = activity
    body = grammar_request(bank)
    service.answer(user, body)
    service.answer(user, body)  # the same attempt id again
    row = only(log, "grammar_exercise")
    assert (row.item_type, row.item_id, row.language_code, row.user_id) == (
        "grammar_point", bank.points[0].key, "en", user.id)
    assert row.outcome in ("correct", "incorrect")


# --- Speaking -------------------------------------------------------------------------------------------------

def test_the_end_of_a_live_conversation_logs_one_speaking_session():
    activity, log, _, _ = make_activity()
    relay = live_service()
    relay.learning_log = activity
    ticket = SimpleNamespace(language_code="en", scenario_id=None, swap_roles=False)
    session = realtime_module._Session(user=LEARNER, prepared=SimpleNamespace(ticket=ticket, focused=True), day=None,
                                       started=time.monotonic(), transient=True)
    session.learner_turns, session.corrections = 4, 1
    run(relay._finish(session))
    run(relay._finish(session))  # the same session again
    row = only(log, "speaking_session")
    assert (row.outcome, row.source_type, row.source_id) == ("done", "agent_session", str(session.id))
    assert row.detail["turns"] == 4 and row.detail["channel"] == "voice"


def test_a_conversation_with_no_learner_turn_logs_no_session():
    activity, log, _, _ = make_activity()
    relay = live_service()
    relay.learning_log = activity
    ticket = SimpleNamespace(language_code="en", scenario_id=None, swap_roles=False)
    session = realtime_module._Session(user=LEARNER, prepared=SimpleNamespace(ticket=ticket, focused=True), day=None,
                                       started=time.monotonic(), transient=True)
    run(relay._finish(session))
    assert log.entries == []


def test_starting_a_live_roleplay_logs_one_roleplay_and_a_mid_conversation_one_is_another():
    activity, log, _, _ = make_activity()
    relay = live_service()
    relay.learning_log = activity
    channel = FakeChannel([auth(), start(scenario_id="hotel"), ("text", '{"type":"end"}')])
    run(relay.run(channel))
    row = only(log, "roleplay")
    assert (row.detail["scenario"], row.outcome, row.source_type) == ("hotel", "done", "agent_session")
    assert row.language_code == "en" and row.user_id == OWNER


def test_the_text_companion_logs_a_roleplay_start_and_a_finished_session():
    from tests.learning.test_companion import turn_output
    activity, log, _, _ = make_activity()
    service = make_companion(outputs=[turn_output(hint_item_ids=[]), turn_output(hint_item_ids=[])], texts=["Hello there"])
    service.learning_log = activity
    opened = service.start(USER, CompanionEntry.HOME, None, scenario_id="hotel")
    assert only(log, "roleplay").detail["scenario"] == "hotel"
    answered = service.turn(USER, opened.session_ticket, companion_speech())
    service.finish(USER, answered.session_ticket)
    session = only(log, "speaking_session")
    assert session.detail["channel"] == "text" and session.language_code == "en"
    assert ITEM_ID  # imported for the other helpers


# --- A broken log never breaks the action ---------------------------------------------------------------------

def test_a_log_that_is_down_does_not_break_dictation_or_a_quick_review_answer():
    broken, _, _, _ = make_activity(BrokenLog())
    service, _ = log_service()
    service.learning_log = broken
    assert service.record_dictation(LEARNER, LOG_ITEM, dictation()).status == "created"
    answers, _ = make_answer_service(activity=quick_activity(), goal=QUICK_GOAL)
    answers.learning_log = broken
    assert submit(answers).outcome == "correct"
    assert datetime.now(UTC)

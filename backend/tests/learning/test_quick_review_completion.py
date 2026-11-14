"""M1 S7d: Quick review completion: support-language meanings, both question forms, wrong options,
looked-up words, "Bỏ mục này", context and the stored translations."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learning import get_quick_review_service
from app.main import app
from app.modules.content.application.word_concepts import LookedUpWordRecorder
from app.modules.content.contracts import LibraryOccurrence
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.quick_review import (
    QuickReviewError,
    QuickReviewSkipView,
    SupportMeaning,
)
from app.modules.learning.domain.quick_review import QuickReviewQuestionUnavailable, pick_meaning_distractors
from tests.learning.test_quick_review import USER, batch, concept, example, make_service

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase/migrations/20261020090000_quick_review_completion_m1s7d.sql"
VI_POOL = [SupportMeaning("give up", "từ bỏ", "verb"), SupportMeaning("eat", "ăn", "verb"),
           SupportMeaning("run", "chạy", "verb"), SupportMeaning("house", "ngôi nhà", "noun")]


def with_sense(row):
    entry, sense = uuid4(), f"sense:{row.canonical_text}"
    row.metadata = {**row.metadata, "dictionary_entry_id": str(entry), "dictionary_sense_id": sense}
    return row, (entry, sense)


def vi_service(*, saved=(), concepts=(), translated=None, examples=None, occurrences=None, due=(),
               looked_up=(), skipped=()):
    service, sessions = make_service(saved=saved, concepts=concepts, examples=examples, due=due, profile=("en", "vi"))
    meanings = Mock()
    meanings.for_senses.side_effect = lambda senses, **_: {key: value for key, value in (translated or {}).items()
                                                           if key in senses}
    meanings.sample.return_value = list(VI_POOL)
    service.meanings = meanings
    reader = Mock()
    reader.sentences_for.side_effect = lambda user_id, ids, **_: {
        key: value for key, value in (occurrences or {}).items() if key in ids}
    service.occurrences = reader
    service.looked_up = SimpleNamespace(concept_ids_for_user=lambda user_id: list(looked_up))
    service.skips = Mock(**{"concept_ids.return_value": set(skipped)})
    return service, sessions


# --- Meanings in the support language -------------------------------------------------------

def test_the_answer_is_the_stored_vietnamese_sense_and_english_is_never_mixed_in():
    word, sense = with_sense(concept("put off", "To postpone."))
    no_vi, _ = with_sense(concept("nap", "A short sleep."))
    service, sessions = vi_service(saved=[word, no_vi], concepts=[word, no_vi],
                                   translated={sense: SupportMeaning("put off", "hoãn lại", "verb")},
                                   examples={word.id: [example(word)]})
    service.start(USER)
    [item] = batch(sessions)["items"]  # "nap" has no Vietnamese meaning yet: left out, not in English
    options = item["prompt_payload"]["options"]
    assert options[item["expected_response_payload"]["correct_option"]] == "hoãn lại"
    assert set(options[:3]) <= {"hoãn lại", *(row.meaning for row in VI_POOL)}
    assert "noun" not in str(options) and "ngôi nhà" not in options  # same part of speech first


def test_the_video_sentence_answer_is_the_meaning_prepared_for_that_occurrence():
    word, _ = with_sense(concept("put off", "To postpone."))
    item_id, occurrence_id, segment_id = uuid4(), uuid4(), uuid4()
    occurrence = LibraryOccurrence(learning_object_id=occurrence_id, transcript_segment_id=segment_id,
                                    sentence="We put off the trip.", target_form="put off", library_item_id=item_id,
                                    start_ms=42_000, meaning="hoãn chuyến đi", part_of_speech="verb")
    service, sessions = vi_service(saved=[word], concepts=[word], occurrences={word.id: occurrence}, examples={})
    service.start(USER)
    [item] = batch(sessions)["items"]
    payload = item["prompt_payload"]
    assert payload["options"][item["expected_response_payload"]["correct_option"]] == "hoãn chuyến đi"
    assert payload["context"] == {"kind": "video", "library_item_id": str(item_id), "start_ms": 42_000}
    assert "hoãn chuyến đi" not in str(payload["context"])  # the context never carries the answer


def test_words_without_a_meaning_never_hide_an_older_word_that_has_one():
    words = [with_sense(concept(f"word{i}", f"Meaning {i}."))[0] for i in range(45)]
    last, sense = with_sense(concept("put off", "To postpone."))
    service, sessions = vi_service(saved=[*words, last], concepts=[*words, last],
                                   translated={sense: SupportMeaning("put off", "hoãn lại", "verb")})
    preview = service.preview(USER)
    assert (preview.due_count, preview.new_count) == (0, 1)
    service.start(USER)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(last.id)]


# --- Wrong options --------------------------------------------------------------------------

def test_wrong_options_are_never_close_to_the_answer_or_to_each_other():
    pool = [("a", "hoãn lại một chút", "verb"), ("b", "Hoãn lại", "verb"), ("c", "hoãn lại cuộc họp", "verb"),
            ("d", "chạy nhanh", "verb"), ("e", "nhanh chạy", "verb"), ("f", "ăn sáng", "verb"),
            ("put off", "để sau", "verb")]
    chosen = pick_meaning_distractors(correct="hoãn lại", headword="put off", pool=pool, order_seed="s",
                                      part_of_speech="verb")
    assert len(chosen) == 2 and set(chosen) <= {"chạy nhanh", "nhanh chạy", "ăn sáng"}
    assert not {"chạy nhanh", "nhanh chạy"} <= set(chosen)  # the same words in another order: only one
    with pytest.raises(QuickReviewQuestionUnavailable):
        pick_meaning_distractors(correct="hoãn lại", headword="put off", pool=pool[:3], order_seed="s")


def test_the_same_part_of_speech_comes_first():
    pool = [("x", "ngôi nhà", "noun"), ("y", "con mèo", "noun"), ("z", "chạy", "verb"), ("w", "ăn", "verb")]
    assert set(pick_meaning_distractors(correct="hoãn lại", headword="put off", pool=pool, order_seed="s",
                                        part_of_speech="verb")) == {"chạy", "ăn"}


# --- Looked-up words and "Bỏ mục này" --------------------------------------------------------

def test_lookup_only_words_and_skipped_words_are_left_out():
    saved, s1 = with_sense(concept("put off", "To postpone."))
    looked, s2 = with_sense(concept("give in", "To surrender."))
    skipped, s3 = with_sense(concept("go on", "To continue."))
    translated = {s1: SupportMeaning("put off", "hoãn lại", "verb"), s2: SupportMeaning("give in", "chịu thua", "verb"),
                  s3: SupportMeaning("go on", "tiếp tục", "verb")}
    service, sessions = vi_service(saved=[saved, skipped], concepts=[saved, looked, skipped], translated=translated,
                                   looked_up=[looked.id, saved.id], skipped=[skipped.id])
    service.start(USER)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(saved.id)]


def test_skipping_closes_the_question_and_another_learners_question_is_not_found():
    service, sessions = make_service()
    session_id, activity_id, concept_id = uuid4(), uuid4(), uuid4()
    sessions.skip_quick_review_item.return_value = {"concept_id": str(concept_id), "question_closed": True}
    assert service.skip(USER, session_id, activity_id) == QuickReviewSkipView(concept_id=concept_id,
                                                                              question_closed=True)
    assert sessions.skip_quick_review_item.call_args.kwargs == {
        "user_id": USER.id, "session_id": session_id, "activity_id": activity_id}
    sessions.skip_quick_review_item.side_effect = LookupError("not found")
    with pytest.raises(QuickReviewError) as error:
        service.skip(USER, session_id, activity_id)
    assert (error.value.status_code, error.value.code) == (404, "quick_review_item_not_found")


def quick_review_session(**changes):
    from app.modules.learning.domain.session import LearningSession
    goal = {"origin": "quick_review", "session_policy_version": "quick_review_v1"}
    return LearningSession(**{"id": uuid4(), "user_id": USER.id, "language_code": "en", "type": "practice",
                              "status": "active", "goal": goal, **changes})


def serving_service(session, activities, *, applied=()):
    """Quick review `next` over stored questions: the one snapshot read and an execution double."""
    from app.modules.learning.application.quick_review import QuickReviewSnapshot
    service, sessions = make_service()
    sessions.quick_review_next_snapshot.side_effect = lambda *, user_id, session_id: QuickReviewSnapshot(
        session=session if (session_id, user_id) == (session.id, session.user_id) else None,
        activities=list(activities), applied_activity_ids=set(applied))
    service.execution = Mock()
    service.execution.get_listed_execution.side_effect = (
        lambda user, activity, session, chain=None: served_question(activity.id))
    return service, sessions


def served_question(activity_id):
    from app.modules.learning.application.views import ActivityExecutionResult
    return ActivityExecutionResult.model_construct(status="ready", metadata={"activity_id": str(activity_id)})


def test_a_skipped_question_counts_as_done_without_an_answer():
    session = quick_review_session()
    service, sessions = serving_service(session, [SimpleNamespace(id=uuid4(), status="skipped")])
    done = service.next(USER, session.id)
    assert done.status == "completed" and done.completed_count == 1
    service.execution.get_listed_execution.assert_not_called()
    sessions.update_status_for_user.assert_called_once_with(session_id=session.id, user_id=USER.id,
                                                            status="completed")


def test_an_abandoned_notebook_batch_cannot_be_continued_or_completed():
    session = quick_review_session(status="abandoned")
    service, sessions = serving_service(session, [SimpleNamespace(id=uuid4(), status="active")])
    with pytest.raises(QuickReviewError) as error:
        service.next(USER, session.id)
    assert (error.value.status_code, error.value.code) == (409, "quick_review_scope_changed")
    service.execution.get_listed_execution.assert_not_called()
    sessions.update_status_for_user.assert_not_called()


def test_next_serves_the_first_open_question_reading_answers_once_for_the_batch():
    session = quick_review_session()
    answered, open_one, later = (SimpleNamespace(id=uuid4(), status="active") for _ in range(3))
    service, _ = serving_service(session, [answered, open_one, later], applied={answered.id})
    served = service.next(USER, session.id)
    assert served.status == "active" and served.completed_count == 1
    service.execution.get_listed_execution.assert_called_once_with(USER, open_one, session, chain=None)
    service.sessions.quick_review_next_snapshot.assert_called_once_with(user_id=USER.id, session_id=session.id)


def test_a_question_skipped_while_next_runs_is_passed_over():
    from app.kernel.activity_types import ActivityType
    from app.modules.learning.application.execution import ActivityClosedError
    session = quick_review_session()
    first, second = SimpleNamespace(id=uuid4(), status="active"), SimpleNamespace(id=uuid4(), status="active")
    service, _ = serving_service(session, [first, second])

    def execution(user, activity, session, chain=None):
        if activity.id == first.id:
            raise ActivityClosedError(ActivityType.MCQ)
        return served_question(activity.id)

    service.execution.get_listed_execution.side_effect = execution
    served = service.next(USER, session.id)
    assert served.status == "active" and served.completed_count == 1
    assert served.current_activity.metadata == {"activity_id": str(second.id)}


def test_a_stored_question_that_fails_its_checks_is_not_regenerated():
    from app.modules.learning.application.execution import ActivityExecutionError
    session = quick_review_session()
    service, _ = serving_service(session, [SimpleNamespace(id=uuid4(), status="active")])
    service.execution.get_listed_execution.side_effect = ActivityExecutionError("persisted_source_chain_mismatch")
    assert service.next(USER, session.id).status == "materialization_failed"


@pytest.mark.parametrize("session_changes", [
    {"user_id": uuid4()},  # another learner's batch
    {"goal": {"origin": "video_learning", "session_policy_version": "quick_review_v1"}},
    {"goal": {"origin": "quick_review", "session_policy_version": "quick_review_v0"}},
    {"type": "review"},
])
def test_next_answers_not_found_for_anything_but_the_learners_own_batch(session_changes):
    session = quick_review_session(**session_changes)
    service, _ = serving_service(session, [SimpleNamespace(id=uuid4(), status="active")])
    with pytest.raises(QuickReviewError) as error:
        service.next(USER, session.id)
    assert (error.value.status_code, error.value.code) == (404, "quick_review_not_found")
    service.execution.get_listed_execution.assert_not_called()


def test_the_quick_review_next_route_and_the_practice_route_keep_their_sessions_apart():
    from app.bootstrap.wiring.learning import get_video_learning_service
    from tests.assessment.answer_fakes import AuthVerifier
    from tests.learning.test_video_learning_session import make_video_service
    session = quick_review_session()
    service, _ = serving_service(session, [SimpleNamespace(id=uuid4(), status="skipped")])
    practice, practice_sessions = make_video_service()
    practice_sessions.get_for_user.return_value = session
    old = dict(app.dependency_overrides)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(user_id=USER.id)
    app.dependency_overrides[get_quick_review_service] = lambda: service
    app.dependency_overrides[get_video_learning_service] = lambda: practice
    try:
        client, headers = TestClient(app), {"Authorization": "Bearer a.b.c"}
        done = client.get(f"/api/v1/v3/learner/me/quick-review/sessions/{session.id}/next", headers=headers)
        assert done.status_code == 200 and done.json()["status"] == "completed"
        # The practice /next no longer serves Quick review batches.
        other = client.get(f"/api/v1/v3/learner/me/video-learning-sessions/{session.id}/next", headers=headers)
        assert other.status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)


# --- Recording lookups ------------------------------------------------------------------------

def test_only_a_lookup_resolved_to_one_sense_is_recorded():
    concept_id = uuid4()
    words, store = Mock(), Mock()
    words.from_lookup.return_value = SimpleNamespace(id=concept_id)
    recorder = LookedUpWordRecorder(words=words, looked_up=store)
    for provenance, sense in (("ai_unverified", "s1"), ("dictionary_only", None), ("translated_from_sense", None)):
        recorder.from_workspace(USER, uuid4(), segment_id=uuid4(), start_codepoint=0, end_codepoint=3,
                                sense_id=sense, provenance=provenance)
    store.record.assert_not_called()
    recorder.from_workspace(USER, uuid4(), segment_id=uuid4(), start_codepoint=0, end_codepoint=3,
                            sense_id="s1", provenance="translated_from_sense")
    store.record.assert_called_once_with(user_id=USER.id, concept_id=concept_id, source="workspace")
    words.from_lookup.side_effect = RuntimeError("database unavailable")
    recorder.from_workspace(USER, uuid4(), segment_id=uuid4(), start_codepoint=0, end_codepoint=3,
                            sense_id="s1", provenance="translated_from_sense")  # logged, never raised


def test_the_companion_records_only_an_unambiguous_lookup():
    from app.modules.learning.application.agent.ports import DictionarySense, DictionaryWord
    from app.modules.learning.application.agent.session import AgentSession
    from app.modules.learning.application.agent.tools import ToolRegistry
    lookups, log = Mock(), Mock()
    tools = ToolRegistry(lookups=lookups, learning_log=log)
    ticket = SimpleNamespace(user_id=USER.id, language_code="en", items=[], scenario_id=None, region_lines=())
    session = AgentSession(user=USER, prepared=SimpleNamespace(ticket=ticket))
    one = DictionaryWord(headword="nap", senses=(DictionarySense("A short sleep.", "noun", "s:nap"),), entry_id=uuid4())
    two = DictionaryWord(headword="run", senses=(DictionarySense("To move.", "verb", "s:r1"),
                                                 DictionarySense("To manage.", "verb", "s:r2")), entry_id=uuid4())
    tools.record_lookup(session, "run", [two])
    tools.record_lookup(session, "nap", [one, one])
    lookups.record.assert_not_called()
    tools.record_lookup(session, "nap", [one])
    lookups.record.assert_called_once_with(USER.id, language_code="en", entry_id=one.entry_id, sense_id="s:nap")
    # Every lookup is a learning fact the agent can read back later (one log row per word and conversation).
    assert [call.args[0].kind for call in log.record.call_args_list] == ["lookup", "lookup", "lookup"]


def test_a_lookup_stores_its_vietnamese_sense_once():
    from tests.content.test_word_lookup import GIVE, GIVE_UP, GAVE, lookup, service as lookup_service
    built, segment = lookup_service("I never gave up.", GIVE_UP, GAVE, GIVE,
                                    outputs=({"sense_id": "enwikt:giveup1", "meaning": " bỏ  cuộc ", "note": None},))
    built.translations = Mock()
    lookup(built, segment, 13, 15)
    [rows] = built.translations.save.call_args.args
    assert rows == [{"dictionary_entry_id": GIVE_UP.id, "sense_id": "enwikt:giveup1", "support_language_code": "vi",
                     "language_code": "en", "headword": "give up", "part_of_speech": "verb", "meaning": "bỏ cuộc",
                     "origin": "lookup", "prompt_version": "word_lookup_sense_v2"}]
    built.translations.save.side_effect = RuntimeError("database unavailable")
    built2, segment2 = lookup_service("I never gave up.", GIVE_UP, GAVE, GIVE,
                                      outputs=({"sense_id": "enwikt:giveup1", "meaning": "bỏ cuộc", "note": None},))
    built2.translations = built.translations
    assert lookup(built2, segment2, 13, 15).meaning == "bỏ cuộc"  # a failed store never fails the lookup


# --- API ---------------------------------------------------------------------------------------

@pytest.fixture
def api():
    verifier = Mock()
    owner = uuid4()
    verifier.verify.side_effect = lambda token: CurrentUser(id=owner)
    service = Mock()
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_quick_review_service] = lambda: service
    try:
        yield SimpleNamespace(client=TestClient(app), service=service, owner=owner,
                              headers={"Authorization": "Bearer owner.test.jwt"})
    finally:
        app.dependency_overrides.clear()


def test_the_skip_routes_take_only_selectors(api):
    session_id, activity_id, concept_id = uuid4(), uuid4(), uuid4()
    url = f"/api/v1/v3/learner/me/quick-review/sessions/{session_id}/activities/{activity_id}/skip"
    assert api.client.post(url).status_code == 401
    api.service.skip.return_value = QuickReviewSkipView(concept_id=concept_id, question_closed=True)
    response = api.client.post(url, headers=api.headers)
    assert response.status_code == 200 and response.json() == {"concept_id": str(concept_id), "question_closed": True}
    assert api.service.skip.call_args.args[1:] == (session_id, activity_id)
    api.service.skip.side_effect = QuickReviewError("Question not found.", status_code=404,
                                                    code="quick_review_item_not_found")
    assert api.client.post(url, headers=api.headers).status_code == 404
    api.service.skipped.return_value = {"concept_ids": [str(concept_id)]}
    assert api.client.get("/api/v1/v3/learner/me/quick-review/skips", headers=api.headers).json() == {
        "concept_ids": [str(concept_id)], "words": []}
    restore = api.client.delete(f"/api/v1/v3/learner/me/quick-review/skips/{concept_id}", headers=api.headers)
    assert restore.status_code == 204 and api.service.restore.call_args.args[1] == concept_id
    assert api.service.restore.call_args.args[0].id == api.owner


# --- SQL -----------------------------------------------------------------------------------------

def test_the_migration_keeps_rules_server_side():
    sql = MIGRATION.read_text(encoding="utf-8")
    batch_rpc = sql[sql.index("create or replace function v3.start_or_resume_quick_review_session("):
                    sql.index("-- 5. Skip one question")]
    assert "(v_meaning_form and (v_example is not null or v_object is not null))" in batch_rpc
    assert "coalesce(v_prov->>'question_form', '') not in ('meaning', 'meaning_in_sentence')" in batch_rpc
    assert "from v3.learner_quick_review_skips s where s.user_id = p_user_id" in batch_rpc
    assert "l.user_id = p_user_id and l.concept_id = v_concept and l.expires_at > now()" in batch_rpc
    skip = sql[sql.index("create or replace function v3.skip_quick_review_item("):sql.index("-- 6a.")]
    assert "user_id = p_user_id and goal->>'origin' = 'quick_review'" in skip
    assert "update v3.session_activities set status = 'skipped'" in skip and "review_states" not in skip
    assert "using ((select auth.uid()) = user_id and expires_at > now());" in sql
    assert "on conflict do nothing" in sql  # translations: first writer wins
    for name in ("record_looked_up_concept(uuid, uuid, text)", "skip_quick_review_item(uuid, uuid, uuid)"):
        assert f"revoke all on function v3.{name} from public, anon, authenticated;" in sql
    assert "grant select on v3.dictionary_sense_translations" not in sql


def test_start_reads_the_open_batch_the_rpc_would_resume():
    """Start resumes before building (owner-approved 2026-10-20), so its read keeps the RPC's predicate."""
    from unittest.mock import call
    from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
    sql = MIGRATION.read_text(encoding="utf-8")
    batch_rpc = sql[sql.index("create or replace function v3.start_or_resume_quick_review_session("):
                    sql.index("-- 5. Skip one question")]
    assert ("where user_id = p_user_id and language_code = p_language_code and type = 'practice'"
            " and status in ('planned', 'active') and goal->>'origin' = 'quick_review'"
            " order by created_at limit 1;") in " ".join(batch_rpc.split())
    query, client = Mock(), Mock()
    for method in ("select", "eq", "in_", "order", "limit"):
        getattr(query, method).return_value = query
    query.execute.return_value = SimpleNamespace(data=[])
    client.schema.return_value.table.return_value = query
    assert LearningSessionRepository(client).open_quick_review_session(user_id=USER.id, language_code="en") is None
    client.schema.return_value.table.assert_called_once_with("learning_sessions")
    assert query.eq.call_args_list == [call("user_id", str(USER.id)), call("language_code", "en"),
                                       call("type", "practice"), call("goal->>origin", "quick_review")]
    query.in_.assert_called_once_with("status", ["planned", "active"])
    query.order.assert_called_once_with("created_at")
    query.limit.assert_called_once_with(1)


# --- Codex review after S7d -------------------------------------------------------------------

def test_skipped_due_cards_never_take_every_due_slot():
    from app.modules.learning.application.quick_review import MAX_DUE_CANDIDATES, DueReviewCard
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(MAX_DUE_CANDIDATES + 1)]
    cards = [DueReviewCard(uuid4(), word.id, 1) for word in words]
    service, _ = make_service(due=cards, concepts=words)
    service.skips = Mock(**{"concept_ids.return_value": {word.id for word in words[:-1]}})
    service.schedule.due_cards.side_effect = lambda user_id, *, now, limit: cards[:limit]
    assert service.preview(USER).due_count == 1
    assert service.schedule.due_cards.call_args.kwargs["limit"] == MAX_DUE_CANDIDATES * 2


def test_skipped_words_are_listed_with_their_text_even_if_never_saved():
    looked = concept("give in", "To surrender.")
    service, _ = make_service(concepts=[looked])
    service.skips = Mock(**{"concept_ids.return_value": {looked.id}})
    view = service.skipped(USER)
    assert view.concept_ids == [looked.id]
    assert [(word.concept_id, word.text) for word in view.words] == [(looked.id, "give in")]

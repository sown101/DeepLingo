"""M1 S5 Quick review: deterministic questions and the server-built batch."""
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learning import _RecognitionSchedule, get_quick_review_service
from app.main import app
from app.modules.content.contracts import ExampleSourceKind
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.quick_review import DueReviewCard, QuickReviewError, QuickReviewService
from app.modules.learning.domain.quick_review import (
    DONT_KNOW,
    QuickReviewQuestionUnavailable,
    build_quick_review_question,
    pick_meaning_distractors,
)
from app.modules.review.domain.models import ReviewMode

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase/migrations/20261019180000_quick_review_m1s5.sql"
USER = CurrentUser(id=uuid4())
POOL = [("give up", "To stop trying."), ("run", "To move quickly on foot."), ("eat", "To consume food."),
        ("put off", "To postpone."), ("sleep", "To rest with the eyes closed.")]


def concept(text, gloss, *, language="en"):
    return SimpleNamespace(id=uuid4(), language_code=language, canonical_text=text, normalized_text=text,
                           metadata={"sense_gloss": gloss} if gloss else {})


def example(concept_row, *, kind=ExampleSourceKind.CORPUS):
    return SimpleNamespace(id=uuid4(), concept_id=concept_row.id, language_code=concept_row.language_code,
                           text=f"I had to {concept_row.canonical_text} the meeting.", target_form=concept_row.canonical_text,
                           source_kind=kind)


# --- Questions ---------------------------------------------------------------------------

def test_distractors_never_use_the_same_headword_or_the_answer_and_keep_a_stable_order():
    first = pick_meaning_distractors(correct="To delay.", headword="put off",
                                     pool=[*POOL, ("x", "to delay")], order_seed="a")
    again = pick_meaning_distractors(correct="To delay.", headword="put off", pool=list(reversed(POOL)), order_seed="a")
    assert first == again and len(first) == 2
    assert "To postpone." not in first and all(option.casefold() != "to delay" for option in first)
    with pytest.raises(QuickReviewQuestionUnavailable):
        pick_meaning_distractors(correct="To delay.", headword="put off", pool=[("put off", "x")], order_seed="a")


def test_a_question_has_three_meanings_and_dont_know_last_and_hides_the_key_from_the_options_order():
    row = concept("put off", "To delay.")
    built = build_quick_review_question(
        concept_id=row.id, example_sentence_id=uuid4(), language_code="en", sentence="We put off the trip.",
        target_form="put off", correct_meaning="To delay.", distractors=["To stop trying.", "To run."],
        example_source_kind="corpus", seed=7)
    options = built.prompt_payload["options"]
    assert len(options) == 4 and options[-1] == DONT_KNOW and "To delay." in options[:3]
    # The key is the option index, as the grading contract compares indexes; never "Không nhớ".
    assert options[built.expected_response_payload["correct_option"]] == "To delay."
    assert built.expected_response_payload["correct_option"] in (0, 1, 2)
    assert "correct_option" not in str(built.prompt_payload)
    provenance = built.prompt_payload["_materialization"]["provenance"]
    assert provenance["source_concept_id"] == str(row.id) and provenance["language_code"] == "en"


# --- Service -------------------------------------------------------------------------------

# These tests cover selection and ordering with English meanings (the dictionaries' own language);
# support-language meanings (M1 S7d) are covered in test_quick_review_completion.py.
def make_service(*, due=(), saved=(), known=(), scheduled=(), concepts=(), examples=None, profile=("en", "en"),
                 rpc=None):
    schedule = Mock()
    schedule.due_cards.return_value = list(due)
    schedule.scheduled_concept_ids.return_value = set(scheduled)
    saved_store, known_store, concept_store, example_store, glosses = Mock(), Mock(), Mock(), Mock(), Mock()
    saved_ids = list(dict.fromkeys([item.id for item in saved] + [item.concept_id for item in due]))
    saved_store.list_for_user.return_value = [{"concept_id": str(item_id)} for item_id in saved_ids]
    known_store.concept_ids_for.return_value = set(known)
    by_id = {row.id: row for row in concepts}
    concept_store.list_by_ids.side_effect = lambda ids: [by_id[i] for i in ids if i in by_id]
    examples = examples if examples is not None else {row.id: [example(row)] for row in concepts}
    example_store.list_for_concept.side_effect = lambda concept_id: examples.get(concept_id, [])
    glosses.sample_sense_glosses.return_value = list(POOL)
    sessions, activities = Mock(), Mock()
    sessions.open_quick_review_session.return_value = None
    sessions.start_or_resume_quick_review_session.side_effect = rpc or (
        lambda **kwargs: (SimpleNamespace(id=uuid4(), status="active"), True))
    activities.list_for_session.return_value = [SimpleNamespace(id=uuid4())]
    profiles = Mock()
    profiles.get_profile_for_user.return_value = SimpleNamespace(language_code=profile[0], support_language_code=profile[1])
    service = QuickReviewService(profiles=profiles, schedule=schedule, saved=saved_store, known=known_store,
                                 concepts=concept_store, examples=example_store, glosses=glosses, sessions=sessions,
                                 activities=activities, clock=lambda: datetime(2026, 10, 19, tzinfo=UTC))
    return service, sessions


def batch(sessions):
    return sessions.start_or_resume_quick_review_session.call_args.kwargs


def notebook_service(*, words, due=(), members=None):
    service, sessions = make_service(saved=words, due=due, concepts=words)
    service.notebooks = Mock()
    service.notebooks.concept_ids_for.return_value = set(members if members is not None else [word.id for word in words])

    def store(**kwargs):
        service.activities.list_for_session.return_value = [
            SimpleNamespace(id=uuid4(), concept_id=UUID(item["concept_id"]), prompt_payload=item["prompt_payload"])
            for item in kwargs["items"]
        ]
        if not kwargs["items"]:
            raise RuntimeError("quick_review_conflict: invalid_batch")
        return SimpleNamespace(id=uuid4(), status="active"), True

    sessions.start_or_resume_quick_review_session.side_effect = store
    return service, sessions


def test_notebook_filters_both_due_and_new_words_without_changing_their_order():
    outside, newer, due, older = [concept(text, f"Meaning of {text}.") for text in ("outside", "newer", "due", "older")]
    cards = [DueReviewCard(uuid4(), word.id, 1) for word in (outside, due)]
    service, sessions = notebook_service(words=[outside, newer, due, older], due=cards,
                                          members=[newer.id, due.id, older.id])
    group_id = uuid4()
    service.start(USER, group_id=group_id)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(due.id), str(newer.id), str(older.id)]
    assert all(item["prompt_payload"]["_quick_review_group_id"] == str(group_id) for item in batch(sessions)["items"])
    service.notebooks.concept_ids_for.assert_called_once_with(USER.id, group_id, language_code="en")
    assert set(service.schedule.due_cards.call_args.kwargs["concept_ids"]) == {newer.id, due.id, older.id}
    service.sessions.abandon_quick_review_session.assert_not_called()


def test_notebook_preview_uses_the_same_filter_and_never_writes():
    inside, outside = concept("inside", "Inside."), concept("outside", "Outside.")
    service, sessions = notebook_service(words=[outside, inside], due=[DueReviewCard(uuid4(), inside.id, 1)],
                                          members=[inside.id])
    preview = service.preview(USER, group_id=uuid4())
    assert (preview.due_count, preview.new_count) == (1, 0)
    sessions.start_or_resume_quick_review_session.assert_not_called()
    sessions.abandon_quick_review_session.assert_not_called()


@pytest.mark.parametrize("missing", [True, False])
def test_missing_or_empty_notebooks_never_fall_back_to_all_words(missing):
    service, sessions = notebook_service(words=[concept("outside", "Outside.")], members=[])
    if missing:
        service.notebooks.concept_ids_for.return_value = None
    with pytest.raises(QuickReviewError) as raised:
        service.start(USER, group_id=uuid4())
    assert (raised.value.status_code, raised.value.code) == (
        (404, "quick_review_notebook_not_found") if missing else (409, "quick_review_empty"))
    sessions.abandon_quick_review_session.assert_not_called()


def test_same_notebook_resumes_but_switching_scope_abandons_the_old_batch():
    word = concept("inside", "Inside.")
    service, sessions = notebook_service(words=[word])
    group_id = uuid4()
    started = service.start(USER, group_id=group_id)
    sessions.open_quick_review_session.return_value = SimpleNamespace(id=started.session_id, status="active")
    sessions.start_or_resume_quick_review_session.reset_mock()
    service.saved.reset_mock()
    assert service.start(USER, group_id=group_id).session_id == started.session_id
    sessions.start_or_resume_quick_review_session.assert_not_called()
    service.saved.list_for_user.assert_not_called()
    service.start(USER)
    sessions.abandon_quick_review_session.assert_called_once_with(session_id=started.session_id, user_id=USER.id)
    assert "_quick_review_group_id" not in batch(sessions)["items"][0]["prompt_payload"]


def test_different_notebooks_with_the_same_word_do_not_resume_each_others_batches():
    word = concept("inside", "Inside.")
    service, sessions = notebook_service(words=[word])
    first, second = uuid4(), uuid4()
    started = service.start(USER, group_id=first)
    sessions.open_quick_review_session.return_value = SimpleNamespace(id=started.session_id, status="active")
    changed = service.start(USER, group_id=second)
    assert changed.session_id != started.session_id and changed.created is True
    sessions.abandon_quick_review_session.assert_called_once_with(session_id=started.session_id, user_id=USER.id)
    assert batch(sessions)["items"][0]["prompt_payload"]["_quick_review_group_id"] == str(second)


def test_a_word_removed_from_the_same_notebook_is_not_resumed():
    first, second = concept("first", "First."), concept("second", "Second.")
    service, sessions = notebook_service(words=[first, second])
    group_id = uuid4()
    started = service.start(USER, group_id=group_id)
    sessions.open_quick_review_session.return_value = SimpleNamespace(id=started.session_id, status="active")
    service.notebooks.concept_ids_for.return_value = {second.id}
    service.start(USER, group_id=group_id)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(second.id)]
    sessions.abandon_quick_review_session.assert_called_once_with(session_id=started.session_id, user_id=USER.id)


def test_a_concurrent_rpc_resume_of_another_scope_is_rejected():
    word = concept("inside", "Inside.")
    service, sessions = notebook_service(words=[word])
    sessions.start_or_resume_quick_review_session.side_effect = None
    sessions.start_or_resume_quick_review_session.return_value = (SimpleNamespace(id=uuid4(), status="active"), False)
    service.activities.list_for_session.return_value = [
        SimpleNamespace(id=uuid4(), concept_id=word.id, prompt_payload={"_quick_review_group_id": str(uuid4())})]
    with pytest.raises(QuickReviewError) as raised:
        service.start(USER, group_id=uuid4())
    assert (raised.value.status_code, raised.value.code) == (409, "quick_review_scope_changed")
    sessions.abandon_quick_review_session.assert_not_called()


def test_notebook_adapter_checks_owner_and_language_before_reading_members():
    from app.bootstrap.wiring.learning import _ReviewNotebooks
    groups, items, targets = Mock(), Mock(), Mock()
    reader = _ReviewNotebooks(groups, items, targets)
    group_id, saved_id, concept_id = uuid4(), uuid4(), uuid4()
    groups.get.return_value = None
    assert reader.concept_ids_for(USER.id, group_id, language_code="en") is None
    groups.get.return_value = {"language_code": "zh"}
    assert reader.concept_ids_for(USER.id, group_id, language_code="en") is None
    items.saved_ids.assert_not_called()
    targets.list_for_user.assert_not_called()
    groups.get.return_value = {"language_code": "en"}
    items.saved_ids.return_value = [saved_id]
    targets.list_for_user.return_value = [{"id": str(saved_id), "concept_id": str(concept_id)},
                                         {"id": str(uuid4()), "concept_id": str(uuid4())}]
    assert reader.concept_ids_for(USER.id, group_id, language_code="en") == {concept_id}
    groups.get.assert_called_with(USER.id, group_id)


def test_existing_api_passes_only_the_optional_notebook_selector():
    service, _ = notebook_service(words=[concept("inside", "Inside.")])
    group_id = uuid4()
    verifier = Mock()
    verifier.verify.return_value = USER
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_quick_review_service] = lambda: service
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer owner.test.jwt"}
        started = client.post(f"/api/v1/v3/learner/me/quick-review/sessions?group_id={group_id}", headers=headers)
        assert started.status_code == 200
        assert service.notebooks.concept_ids_for.call_args.args == (USER.id, group_id)
        preview = client.get(f"/api/v1/v3/learner/me/quick-review?group_id={group_id}", headers=headers)
        assert preview.status_code == 200 and preview.json()["new_count"] == 1
        invalid = client.post("/api/v1/v3/learner/me/quick-review/sessions?group_id=bad", headers=headers)
        assert invalid.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_abandoning_a_batch_only_updates_this_learners_open_quick_review():
    from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
    client = Mock()
    query = client.schema.return_value.table.return_value
    for method in ("update", "eq", "in_"):
        getattr(query, method).return_value = query
    query.execute.return_value.data = []
    session_id = uuid4()
    LearningSessionRepository(client).abandon_quick_review_session(session_id=session_id, user_id=USER.id)
    query.update.assert_called_once_with({"status": "abandoned"})
    assert query.eq.call_args_list == [
        (("id", str(session_id)),), (("user_id", str(USER.id)),),
        (("type", "practice"),), (("goal->>origin", "quick_review"),)]
    query.in_.assert_called_once_with("status", ["planned", "active"])


def test_due_cards_come_first_with_their_version_then_saved_words_without_a_card():
    due_word, new_word = concept("put off", "To delay."), concept("give up", "To stop trying.")
    card = DueReviewCard(review_state_id=uuid4(), concept_id=due_word.id, version=4)
    service, sessions = make_service(due=[card], saved=[new_word], concepts=[due_word, new_word])
    started = service.start(USER)
    items = batch(sessions)["items"]
    assert [item["concept_id"] for item in items] == [str(due_word.id), str(new_word.id)]
    assert items[0]["review_state_id"] == str(card.review_state_id) and items[0]["source_review_state_version"] == 4
    assert "review_state_id" not in items[1]
    assert batch(sessions)["policy_version"] == "quick_review_v1" and batch(sessions)["support_language_code"] == "en"
    assert started.activity_count == 1


def test_known_scheduled_other_language_and_unglossed_words_are_left_out_and_sentence_less_words_get_no_sentence():
    keep = concept("put off", "To delay.")
    known, scheduled = concept("eat", "To consume food."), concept("run", "To move quickly on foot.")
    chinese, unglossed, no_example = concept("放弃", "To give up.", language="zh"), concept("hmm", None), concept("nap", "Sleep.")
    rows = [keep, known, scheduled, chinese, unglossed, no_example]
    examples = {row.id: [example(row)] for row in rows if row is not no_example}
    service, sessions = make_service(saved=rows, known=[known.id], scheduled=[scheduled.id], concepts=rows,
                                     examples=examples)
    service.start(USER)
    items = batch(sessions)["items"]
    assert [item["concept_id"] for item in items] == [str(keep.id), str(no_example.id)]
    # M1 S7d: a word without any sentence is asked as "choose the meaning".
    provenance = items[1]["prompt_payload"]["_materialization"]["provenance"]
    assert provenance["question_form"] == "meaning" and "example_sentence_id" not in items[1]
    assert items[1]["prompt_payload"]["question"] == "What does “nap” mean?"


def test_the_batch_is_bounded_and_prefers_human_written_sentences():
    rows = [concept(f"word{i}", f"Meaning {i}.") for i in range(30)]
    first = rows[0]
    examples = {row.id: [example(row)] for row in rows}
    human = example(first, kind=ExampleSourceKind.DICTIONARY)
    examples[first.id] = [example(first, kind=ExampleSourceKind.GENERATED), human]
    service, sessions = make_service(saved=rows, concepts=rows, examples=examples)
    service.start(USER, size=50)
    items = batch(sessions)["items"]
    assert len(items) == 20 and items[0]["example_sentence_id"] == str(human.id)


def test_nothing_to_review_is_409_but_an_open_batch_is_resumed():
    service, _ = make_service(rpc=Mock(side_effect=RuntimeError("quick_review_conflict: invalid_batch")))
    with pytest.raises(QuickReviewError) as empty:
        service.start(USER)
    assert (empty.value.status_code, empty.value.code) == (409, "quick_review_empty")
    resumed, sessions = make_service()
    assert resumed.start(USER).created is True
    assert batch(sessions)["items"] == []


def store_calls(service) -> int:
    """One store call is one PostgREST round trip in production."""
    stores = (service.profiles, service.schedule, service.saved, service.known, service.concepts, service.examples,
              service.glosses, service.sessions, service.activities)
    return sum(1 for store in stores for call in store.mock_calls if "." not in call[0])


def test_an_open_batch_is_resumed_without_building_a_new_one():
    """Measured on dev (2026-10-20): a resume made 14-16 round trips building a batch the RPC then ignored.
    Now: the profile, the open batch (the RPC's own predicate) and its questions."""
    word = concept("put off", "To delay.")
    service, sessions = make_service(due=[DueReviewCard(uuid4(), word.id, 1)], saved=[word], concepts=[word])
    open_batch = SimpleNamespace(id=uuid4(), status="active")
    sessions.open_quick_review_session.return_value = open_batch
    started = service.start(USER)
    assert (started.session_id, started.created, started.activity_count) == (open_batch.id, False, 1)
    sessions.open_quick_review_session.assert_called_once_with(user_id=USER.id, language_code="en")
    sessions.start_or_resume_quick_review_session.assert_not_called()
    service.activities.list_for_session.assert_called_once_with(open_batch.id)
    assert store_calls(service) == 3


def test_without_an_open_batch_one_read_comes_before_the_build():
    word = concept("put off", "To delay.")
    service, sessions = make_service(due=[DueReviewCard(uuid4(), word.id, 1)], concepts=[word])
    assert service.start(USER).created is True
    assert [name for name, *_ in sessions.mock_calls] == [
        "open_quick_review_session", "start_or_resume_quick_review_session"]
    # profile, open batch, eligibility (saved, known), due cards, Concepts, gloss pool, example, RPC, questions
    assert store_calls(service) == 10


def test_a_learner_without_a_language_profile_is_told_so():
    service, _ = make_service(profile=("", ""))
    with pytest.raises(QuickReviewError) as raised:
        service.start(USER)
    assert raised.value.code == "language_profile_required"


def test_the_preview_counts_buildable_questions_without_storing_a_batch():
    due_word, new_word = concept("put off", "To delay."), concept("give up", "To stop trying.")
    service, sessions = make_service(due=[DueReviewCard(uuid4(), due_word.id, 1)], saved=[new_word],
                                     concepts=[due_word, new_word])
    preview = service.preview(USER)
    assert (preview.due_count, preview.new_count) == (1, 1)
    sessions.start_or_resume_quick_review_session.assert_not_called()


def test_the_schedule_adapter_asks_only_for_recognition_cards():
    """The mode is filtered in the query, so other modes' due cards never use up the limit."""
    states = Mock()
    keep = SimpleNamespace(id=uuid4(), concept_id=uuid4(), version=2, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    states.list_due_for_user.return_value = [keep]
    cards = _RecognitionSchedule(states).due_cards(USER.id, now=datetime.now(UTC), limit=10)
    assert [(card.concept_id, card.version) for card in cards] == [(keep.concept_id, 2)]
    assert states.list_due_for_user.call_args.kwargs["review_mode"] == ReviewMode.CONCEPT_TO_MEANING
    assert states.list_due_for_user.call_args.kwargs["limit"] == 10


# --- API and migration ---------------------------------------------------------------------

def test_the_api_starts_a_batch_without_client_content():
    service, _ = make_service(saved=[row := concept("put off", "To delay.")], concepts=[row])
    verifier = Mock()
    verifier.verify.side_effect = lambda token: USER
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_quick_review_service] = lambda: service
    try:
        client = TestClient(app)
        assert client.post("/api/v1/v3/learner/me/quick-review/sessions").status_code == 401
        started = client.post("/api/v1/v3/learner/me/quick-review/sessions", headers={"Authorization": "Bearer owner.test.jwt"})
        assert started.status_code == 200 and started.json()["activity_count"] == 1
        preview = client.get("/api/v1/v3/learner/me/quick-review", headers={"Authorization": "Bearer owner.test.jwt"})
        assert preview.json() == {"language_code": "en", "due_count": 0, "new_count": 1}
    finally:
        app.dependency_overrides.clear()


def test_the_migration_rechecks_the_batch_and_widens_only_the_new_card_origin():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "p_policy_version <> 'quick_review_v1'" in sql and "jsonb_array_length(p_items) > 20" in sql
    assert "v_state.version <> (v_item->>'source_review_state_version')::integer" in sql
    assert "or v_state.due_at > now()" in sql
    assert "from v3.learner_known_concepts" in sql and "from v3.saved_concepts" in sql
    assert "jsonb_array_length(v_item->'prompt_payload'->'options') <> 4" in sql
    assert "->>'correct_option')::numeric not in (0, 1, 2)" in sql and "->>3 <> 'Không nhớ'" in sql
    assert "('video_learning', 'known_check', 'example_practice', 'quick_review')" in sql
    assert "and sa.review_origin = false" in sql
    assert "learning_sessions_one_active_quick_review_idx" in sql
    assert "revoke all on function v3.start_or_resume_quick_review_session" in sql
    assert "mastery" not in sql.split("-- 2.")[0].replace("never writes mastery", "")


def test_the_correction_makes_a_new_card_item_review_origin_false_not_null():
    # Found on the development database: a new-card item has no review_state_id, so the
    # comparison was NULL and the NOT NULL review_origin insert refused every batch with a new word.
    fix = (ROOT / "supabase/migrations/20261019190000_quick_review_m1s5_new_card_fix.sql").read_text(encoding="utf-8")
    assert "coalesce(jsonb_typeof(v_item->'review_state_id') = 'string', false)," in fix
    assert fix.count("create or replace function") == 1
    assert "revoke all on function v3.start_or_resume_quick_review_session" in fix
    original = MIGRATION.read_text(encoding="utf-8")
    body = lambda sql: sql[sql.index("create or replace function v3.start_or_resume_quick_review_session("):]
    corrected = body(fix).replace("coalesce(jsonb_typeof(v_item->'review_state_id') = 'string', false),",
                                  "jsonb_typeof(v_item->'review_state_id') = 'string',").replace("$fn$", "$$")
    assert body(original).startswith(corrected.split("\n\nrevoke")[0])

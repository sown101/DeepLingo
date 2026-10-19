"""M1 S7b: learning fixes before the pilot (Quick review sources and counts, retention)."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from app.bootstrap.wiring.learning import _OwnedOccurrences
from app.modules.learning.application.quick_review import CANDIDATE_PAGE, DueReviewCard, OccurrenceSentence
from app.modules.learning.domain.quick_review import VIDEO_OCCURRENCE_SOURCE
from app.modules.learning.worker import tasks as learning_tasks
from app.platform.persistence import unexpired
from tests.learning.test_quick_review import USER, batch, concept, make_service


# --- Quick review: a real video sentence, counts that match, older saved words -----------------

def with_occurrences(service, found):
    reader = Mock()
    reader.sentences_for.side_effect = lambda user_id, concept_ids: {
        concept_id: found[concept_id] for concept_id in concept_ids if concept_id in found}
    service.occurrences = reader
    return reader


def test_a_saved_word_is_asked_in_the_video_sentence_where_the_learner_met_it():
    word = concept("put off", "To delay.")
    service, sessions = make_service(saved=[word], concepts=[word], examples={})
    occurrence = OccurrenceSentence(learning_object_id=uuid4(), transcript_segment_id=uuid4(), sentence="So we put off the trip again.",
                                    target_form="put off")
    with_occurrences(service, {word.id: occurrence})
    service.start(USER)
    item = batch(sessions)["items"][0]
    assert item["learning_object_id"] == str(occurrence.learning_object_id) and "example_sentence_id" not in item
    provenance = item["prompt_payload"]["_materialization"]["provenance"]
    assert provenance["source_learning_object_id"] == str(occurrence.learning_object_id)
    assert provenance["source_transcript_segment_id"] == str(occurrence.transcript_segment_id)
    assert "source_example_sentence_id" not in provenance
    assert provenance["example_source_kind"] == VIDEO_OCCURRENCE_SOURCE
    assert "So we put off the trip again." in item["prompt_payload"]["question"]


def test_without_a_video_sentence_the_example_sentence_is_used():
    word = concept("give up", "To stop trying.")
    service, sessions = make_service(saved=[word], concepts=[word])
    with_occurrences(service, {})
    service.start(USER)
    item = batch(sessions)["items"][0]
    assert "example_sentence_id" in item and "learning_object_id" not in item


def test_the_preview_counts_only_words_that_have_a_sentence():
    with_sentence, without = concept("put off", "To delay."), concept("give up", "To stop trying.")
    due_word = concept("run", "To move quickly.")
    service, sessions = make_service(due=[DueReviewCard(uuid4(), due_word.id, 3)], saved=[with_sentence, without],
                                     concepts=[due_word, with_sentence, without], examples={})
    with_occurrences(service, {
        due_word.id: OccurrenceSentence(uuid4(), uuid4(), "Run, it is late!", "Run"),
        with_sentence.id: OccurrenceSentence(uuid4(), uuid4(), "We put off the trip.", "put off"),
    })
    preview = service.preview(USER)
    assert (preview.due_count, preview.new_count) == (1, 1)  # "give up" has no sentence: not counted
    sessions.start_or_resume_quick_review_session.assert_not_called()
    service.start(USER)
    assert len(batch(sessions)["items"]) == preview.due_count + preview.new_count


def test_older_saved_words_are_reached_when_the_newest_already_have_cards():
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(CANDIDATE_PAGE + 1)]
    service, sessions = make_service(saved=words, concepts=words)
    newest_page = {word.id for word in words[:CANDIDATE_PAGE]}
    service.schedule.scheduled_concept_ids.side_effect = lambda user_id, ids: {i for i in ids if i in newest_page}
    preview = service.preview(USER)
    assert preview.new_count == 1
    pages = [call.args[1] for call in service.schedule.scheduled_concept_ids.call_args_list]
    assert [len(page) for page in pages] == [CANDIDATE_PAGE, 1]
    service.start(USER)
    assert batch(sessions)["items"][0]["concept_id"] == str(words[-1].id)


# --- The occurrence adapter --------------------------------------------------------------------

def test_occurrences_come_only_from_the_learners_videos_current_transcript_and_exact_span():
    mine, theirs = uuid4(), uuid4()
    track, old_track = uuid4(), uuid4()
    word, other = uuid4(), uuid4()
    segment = SimpleNamespace(id=uuid4(), transcript_id=track, text="We put off the trip.")
    old_segment = SimpleNamespace(id=uuid4(), transcript_id=old_track, text="We put off the trip.")
    moved = SimpleNamespace(id=uuid4(), transcript_id=track, text="We delayed the trip.")

    def lo(concept_id, video_id, seg, start_ms):
        return SimpleNamespace(id=uuid4(), concept_id=concept_id, video_id=video_id, transcript_segment_id=seg.id,
                               start_codepoint=3, end_codepoint=10, evidence_text="put off", start_ms=start_ms)

    rows = [lo(word, mine, old_segment, 0), lo(word, mine, moved, 1), lo(word, mine, segment, 2),
            lo(other, theirs, segment, 0)]
    library, videos, transcripts, objects, segments = Mock(), Mock(), Mock(), Mock(), Mock()
    library.list_for_user.return_value = [SimpleNamespace(video_id=mine)]
    objects.list_for_videos.side_effect = lambda ids: [row for row in rows if row.video_id in ids]
    videos.get_by_id.return_value = SimpleNamespace(original_language_code="en")
    transcripts.list_for_video.return_value = [SimpleNamespace(id=track, is_original=True, language_code="en"),
                                               SimpleNamespace(id=old_track, is_original=False, language_code="en")]
    by_id = {row.id: row for row in (segment, old_segment, moved)}
    segments.get_by_id.side_effect = by_id.get
    adapter = _OwnedOccurrences(library=library, videos=videos, transcripts=transcripts, objects=objects,
                                segments=segments)
    found = adapter.sentences_for(uuid4(), [word, other])
    assert set(found) == {word}  # the other word only occurs in someone else's video
    assert found[word].learning_object_id == rows[2].id  # old transcript and a moved span are skipped
    assert found[word].sentence == "We put off the trip." and found[word].target_form == "put off"
    assert adapter.sentences_for(uuid4(), []) == {}


# --- Retention ----------------------------------------------------------------------------------

def test_the_purge_runs_in_bounded_batches_until_nothing_is_left(monkeypatch):
    client = Mock()
    results = [{"practice_events": learning_tasks.PURGE_BATCH, "companion_memory": 3},
               {"practice_events": 10, "companion_memory": 0}]
    client.schema.return_value.rpc.return_value.execute.side_effect = [SimpleNamespace(data=row) for row in results]
    monkeypatch.setattr(learning_tasks, "supabase_service", client)
    assert learning_tasks.purge_expired_learner_data() == {
        "practice_events": learning_tasks.PURGE_BATCH + 10, "companion_memory": 3}
    assert client.schema.return_value.rpc.call_args.args == (
        "purge_expired_learner_data", {"p_limit": learning_tasks.PURGE_BATCH})


def test_the_purge_is_scheduled_hourly():
    from app.bootstrap.worker import celery_app
    schedule = celery_app.conf.beat_schedule["purge-expired-learner-data"]
    assert schedule == {"task": "deeplingo.purge_expired_learner_data", "schedule": 3600.0}
    assert "app.modules.learning.worker.tasks" in celery_app.conf.imports


def test_exports_leave_out_expired_rows():
    now = datetime.now(UTC)
    rows = [{"id": 1, "expires_at": (now + timedelta(days=1)).isoformat()},
            {"id": 2, "expires_at": (now - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")},
            {"id": 3}]
    assert [row["id"] for row in unexpired(rows)] == [1, 3]


def test_words_without_a_sentence_never_hide_an_older_word_that_has_one():
    # 45 newest saved words have no sentence at all; the 46th has an example sentence.
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(46)]
    from tests.learning.test_quick_review import example
    service, sessions = make_service(saved=words, concepts=words, examples={words[-1].id: [example(words[-1])]})
    with_occurrences(service, {})
    preview = service.preview(USER)
    assert (preview.due_count, preview.new_count) == (0, 1)
    service.start(USER)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(words[-1].id)]


def test_the_search_stops_once_the_batch_is_full():
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(CANDIDATE_PAGE * 3)]
    service, sessions = make_service(saved=words, concepts=words)
    with_occurrences(service, {})
    service.start(USER, size=5)
    assert len(batch(sessions)["items"]) == 5
    assert service.schedule.scheduled_concept_ids.call_count == 1  # the first page was enough

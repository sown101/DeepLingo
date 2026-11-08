"""M1 S7b: learning fixes before the pilot (Quick review sources and counts, retention)."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from app.modules.content.application.library_occurrences import LibraryOccurrenceService
from app.modules.content.contracts import LibraryOccurrence
from app.modules.learning.application.quick_review import CANDIDATE_PAGE, DueReviewCard
from app.modules.learning.domain.quick_review import VIDEO_OCCURRENCE_SOURCE
from app.modules.learning.worker import tasks as learning_tasks
from app.platform.persistence import unexpired
from tests.learning.test_quick_review import USER, batch, concept, make_service


# --- Quick review: a real video sentence, counts that match, older saved words -----------------

def with_occurrences(service, found):
    reader = Mock()
    reader.sentences_for.side_effect = lambda user_id, concept_ids, **_: {
        concept_id: found[concept_id] for concept_id in concept_ids if concept_id in found}
    service.occurrences = reader
    return reader


def test_a_saved_word_is_asked_in_the_video_sentence_where_the_learner_met_it():
    word = concept("put off", "To delay.")
    service, sessions = make_service(saved=[word], concepts=[word], examples={})
    occurrence = LibraryOccurrence(learning_object_id=uuid4(), transcript_segment_id=uuid4(), sentence="So we put off the trip again.",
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


def test_the_preview_counts_exactly_what_start_builds():
    with_sentence, without = concept("put off", "To delay."), concept("give up", "To stop trying.")
    due_word = concept("run", "To move quickly.")
    service, sessions = make_service(due=[DueReviewCard(uuid4(), due_word.id, 3)], saved=[with_sentence, without],
                                     concepts=[due_word, with_sentence, without], examples={})
    with_occurrences(service, {
        due_word.id: LibraryOccurrence(uuid4(), uuid4(), "Run, it is late!", "Run"),
        with_sentence.id: LibraryOccurrence(uuid4(), uuid4(), "We put off the trip.", "put off"),
    })
    preview = service.preview(USER)
    assert (preview.due_count, preview.new_count) == (1, 2)  # "give up": asked without a sentence (M1 S7d)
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


# --- The Library occurrence reader (content module) --------------------------------------------------------------------

def test_occurrences_come_only_from_the_learners_videos_current_transcript_and_exact_span():
    mine, theirs = uuid4(), uuid4()
    track, old_track = uuid4(), uuid4()
    word, other = uuid4(), uuid4()
    segment = SimpleNamespace(id=uuid4(), transcript_id=track, text="We put off the trip.", start_ms=4000)
    old_segment = SimpleNamespace(id=uuid4(), transcript_id=old_track, text="We put off the trip.", start_ms=4000)
    moved = SimpleNamespace(id=uuid4(), transcript_id=track, text="We delayed the trip.", start_ms=4000)

    def lo(concept_id, video_id, seg, start_ms):
        return SimpleNamespace(id=uuid4(), concept_id=concept_id, video_id=video_id, transcript_segment_id=seg.id,
                               start_codepoint=3, end_codepoint=10, evidence_text="put off", start_ms=start_ms,
                               raw_ai_diagnostics=None)

    rows = [lo(word, mine, old_segment, 0), lo(word, mine, moved, 1), lo(word, mine, segment, 2),
            lo(other, theirs, segment, 0)]
    library, videos, transcripts, objects, segments = Mock(), Mock(), Mock(), Mock(), Mock()
    library.list_for_user.return_value = [SimpleNamespace(id=uuid4(), video_id=mine)]
    objects.list_for_videos_concepts.side_effect = lambda video_ids, concept_ids: [
        row for row in rows if row.video_id in video_ids and row.concept_id in concept_ids]
    videos.get_many_by_ids.side_effect = lambda ids: {
        video_id: SimpleNamespace(id=video_id, original_language_code="en") for video_id in ids}
    transcripts.list_for_videos.return_value = [
        SimpleNamespace(id=old_track, video_id=mine, is_original=False, language_code="en", source="asr"),
        SimpleNamespace(id=track, video_id=mine, is_original=True, language_code="en", source="caption_track")]
    by_id = {row.id: row for row in (segment, old_segment, moved)}
    segments.list_by_ids.side_effect = lambda ids: [by_id[segment_id] for segment_id in ids if segment_id in by_id]
    reader = LibraryOccurrenceService(library=library, videos=videos, transcripts=transcripts, objects=objects,
                                      segments=segments)
    found = reader.sentences_for(uuid4(), [word, other])
    assert set(found) == {word}  # the other word only occurs in someone else's video
    assert found[word].learning_object_id == rows[2].id  # old transcript and a moved span are skipped
    assert found[word].sentence == "We put off the trip." and found[word].target_form == "put off"
    # One read per store whatever the number of videos or occurrences; sentences are read for each
    # word's next candidate only, so the two stale candidates here cost one more round each.
    for store, method in ((library, "list_for_user"), (objects, "list_for_videos_concepts"),
                          (videos, "get_many_by_ids"), (transcripts, "list_for_videos")):
        assert getattr(store, method).call_count == 1, method
    assert [call.args[0] for call in segments.list_by_ids.call_args_list] == [
        [old_segment.id], [moved.id], [segment.id]]
    assert objects.list_for_videos_concepts.call_args.args == ([mine], [word, other])
    assert reader.sentences_for(uuid4(), []) == {}


def test_a_library_occurrence_carries_only_a_meaning_translated_from_a_dictionary_sense():
    from app.modules.content.domain.prepared_context import sense_translated_meaning
    translated = {"enrichments": {"vi": {"meaning_provenance": "translated_from_sense",
                                         "contextual_meaning": " hoãn  lại ", "dictionary_sense": {"pos": "verb"}}}}
    assert sense_translated_meaning(translated, "vi") == ("hoãn lại", "verb")
    unverified = {"enrichments": {"vi": {"meaning_provenance": "ai_unverified", "contextual_meaning": "hoãn"}}}
    assert sense_translated_meaning(unverified, "vi") == (None, None)
    assert sense_translated_meaning(translated, "fr") == (None, None) == sense_translated_meaning(None, "vi")


# --- Retention ----------------------------------------------------------------------------------

def test_the_purge_runs_in_bounded_batches_until_nothing_is_left(monkeypatch):
    client = Mock()
    # FR-3.11: transcripts older than 12 months go in the same batches; an environment without the
    # transcript migration returns no such key and counts as nothing left.
    results = [{"practice_events": learning_tasks.PURGE_BATCH, "looked_up": 3},
               {"practice_events": 10, "looked_up": 0, "speech_transcripts": learning_tasks.PURGE_BATCH},
               {"practice_events": 0, "looked_up": 0, "speech_transcripts": 7}]
    client.schema.return_value.rpc.return_value.execute.side_effect = [SimpleNamespace(data=row) for row in results]
    monkeypatch.setattr(learning_tasks, "supabase_service", client)
    assert learning_tasks.purge_expired_learner_data() == {
        "practice_events": learning_tasks.PURGE_BATCH + 10, "looked_up": 3,
        "speech_transcripts": learning_tasks.PURGE_BATCH + 7}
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


def test_the_search_stops_once_the_batch_is_full():
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(CANDIDATE_PAGE * 3)]
    service, sessions = make_service(saved=words, concepts=words)
    with_occurrences(service, {})
    service.start(USER, size=5)
    assert len(batch(sessions)["items"]) == 5
    assert service.schedule.scheduled_concept_ids.call_count == 1  # the first page was enough

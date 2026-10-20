"""M1 S7b: Quick review from the built batch to the schedule, with the real services in between.

Batch building (QuickReviewService + the occurrence adapter), serving through Quick review's own next
(ExecutionDeliveryService over ActivityContextService: no generator, no model) and the answer
(assessment and the quick_review_v1 application) are all real; only repositories are faked. The stored activity is
made from the built item exactly as `v3.start_or_resume_quick_review_session` stores it. Run for both
sources: a sentence from the learner's own video, an ExampleSentence, and no sentence ("choose the
meaning", M1 S7d). The learner's support language is Vietnamese: answers and wrong options are
Vietnamese meanings (the occurrence's meaning translated from its dictionary sense, or the stored
translation of the word's sense).
"""
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.modules.content.application.library_occurrences import LibraryOccurrenceService
from app.kernel.activity_types import ActivityType
from app.modules.content.contracts import Concept, ConceptType, ExampleSentence, ExampleSourceKind
from app.modules.content.domain.catalog import TranscriptSegment, Video, VideoTranscript
from app.modules.content.domain.knowledge import LearningObject
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.application.activity_context import ActivityContextService
from app.modules.learning.application.quick_review import DueReviewCard, QuickReviewService, SupportMeaning
from app.modules.learning.domain.quick_review import QUICK_REVIEW_POLICY_VERSION
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.review.domain.models import ReviewMode
from tests.assessment.test_application_transaction import REVIEW_STATE_ID, create_attempt, make_hardened_service
from tests.assessment.test_evidence_application import (
    ACTIVITY_ID,
    CONCEPT_ID,
    LEARNING_OBJECT_ID,
    SESSION_A,
    USER_A,
    USER_B,
    current_user,
)

VIDEO_ID, TRACK_ID, SEGMENT_ID, LIBRARY_ITEM = uuid4(), uuid4(), uuid4(), uuid4()
SENTENCE = "So we put off the trip until June."
ENTRY_ID, SENSE_ID = uuid4(), "enwikt:putoff1"
WORD = Concept(id=CONCEPT_ID, language_code="en", type=ConceptType.PHRASAL_VERB, canonical_text="put off",
               normalized_text="put off", sense_key="to postpone",
               metadata={"sense_gloss": "To postpone.", "dictionary_entry_id": str(ENTRY_ID),
                         "dictionary_sense_id": SENSE_ID})
POOL = [("give up", "To stop trying."), ("run", "To move quickly on foot."), ("eat", "To consume food.")]
VI_POOL = [SupportMeaning("give up", "từ bỏ", "verb"), SupportMeaning("run", "chạy", "verb"),
           SupportMeaning("eat", "ăn", "verb"), SupportMeaning("delay", "trì hoãn", "verb")]
VI_ANSWER = {"video": "hoãn chuyến đi", "example": "hoãn lại", "meaning": "hoãn lại"}
GOAL = {"origin": "quick_review", "session_policy_version": QUICK_REVIEW_POLICY_VERSION,
        "support_language_code": "vi"}
USER = SimpleNamespace(id=USER_A)


def occurrence():
    start = SENTENCE.index("put off")
    return LearningObject(id=LEARNING_OBJECT_ID, concept_id=CONCEPT_ID, video_id=VIDEO_ID,
                          transcript_segment_id=SEGMENT_ID, evidence_text="put off",
                          start_codepoint=start, end_codepoint=start + len("put off"), start_ms=0, end_ms=3000,
                          raw_ai_diagnostics={"enrichments": {"vi": {
                              "meaning_provenance": "translated_from_sense", "contextual_meaning": "hoãn chuyến đi",
                              "dictionary_sense": {"pos": "verb", "sense_id": SENSE_ID}}}})


SEGMENT = TranscriptSegment(id=SEGMENT_ID, transcript_id=TRACK_ID, sequence_number=4, start_ms=0, end_ms=3000,
                            text=SENTENCE)
TRACK = VideoTranscript(id=TRACK_ID, video_id=VIDEO_ID, language_code="en", is_original=True)
VIDEO = Video(id=VIDEO_ID, external_video_id="trip", original_language_code="en", title="Trip",
              processing_status="transcript_ready", learning_status="processing")


def build_batch(source: str) -> dict:
    """The real Quick review service over fake stores; returns the one built item."""
    schedule = Mock()
    schedule.due_cards.return_value = [DueReviewCard(REVIEW_STATE_ID, CONCEPT_ID, 0)]
    schedule.scheduled_concept_ids.return_value = set()
    saved, known, concepts, examples, glosses, sessions, activities = (Mock() for _ in range(7))
    saved.list_for_user.return_value = []
    known.concept_ids_for.return_value = set()
    concepts.list_by_ids.side_effect = lambda ids: [WORD] if CONCEPT_ID in ids else []
    example = ExampleSentence(id=uuid4(), concept_id=CONCEPT_ID, language_code="en", text="Don't put off your work.",
                              text_key="x", target_form="put off", start_codepoint=6, end_codepoint=13,
                              source_kind=ExampleSourceKind.DICTIONARY)
    examples.list_for_concept.return_value = [example] if source == "example" else []
    glosses.sample_sense_glosses.return_value = list(POOL)
    sessions.open_quick_review_session.return_value = None
    sessions.start_or_resume_quick_review_session.side_effect = lambda **kwargs: (
        SimpleNamespace(id=SESSION_A, status="active"), True)
    activities.list_for_session.return_value = [SimpleNamespace(id=ACTIVITY_ID)]
    profiles = Mock()
    profiles.get_profile_for_user.return_value = SimpleNamespace(language_code="en", support_language_code="vi")
    library, objects, segments, videos, transcripts = Mock(), Mock(), Mock(), Mock(), Mock()
    library.list_for_user.return_value = [SimpleNamespace(id=LIBRARY_ITEM, video_id=VIDEO_ID)] if source == "video" else []
    meanings = Mock()
    meanings.for_senses.side_effect = lambda senses, **_: {
        (ENTRY_ID, SENSE_ID): SupportMeaning("put off", "hoãn lại", "verb")} if (ENTRY_ID, SENSE_ID) in senses else {}
    meanings.sample.return_value = list(VI_POOL)
    objects.list_for_videos_concepts.side_effect = lambda video_ids, concept_ids: (
        [occurrence()] if VIDEO_ID in video_ids and CONCEPT_ID in concept_ids else [])
    segments.list_by_ids.side_effect = lambda ids: [SEGMENT] if SEGMENT_ID in ids else []
    videos.get_many_by_ids.side_effect = lambda ids: {VIDEO_ID: VIDEO} if VIDEO_ID in ids else {}
    transcripts.list_for_videos.return_value = [TRACK]
    service = QuickReviewService(
        profiles=profiles, schedule=schedule, saved=saved, known=known, concepts=concepts, examples=examples,
        glosses=glosses, sessions=sessions, activities=activities, clock=lambda: datetime.now(UTC),
        occurrences=LibraryOccurrenceService(library=library, videos=videos, transcripts=transcripts,
                                             objects=objects, segments=segments),
        meanings=meanings,
    )
    assert service.preview(USER).due_count == 1
    service.start(USER)
    [item] = sessions.start_or_resume_quick_review_session.call_args.kwargs["items"]
    return item


def stored(item: dict) -> SessionActivity:
    """What the batch RPC stores for this item (a due card, so a review opportunity)."""
    return SessionActivity(
        id=ACTIVITY_ID, session_id=SESSION_A, concept_id=CONCEPT_ID,
        learning_object_id=item.get("learning_object_id"), example_sentence_id=item.get("example_sentence_id"),
        activity_type=ActivityType.MCQ, position=1, status="active",
        review_origin=True, review_mode=ReviewMode.CONCEPT_TO_MEANING.value, review_state_id=REVIEW_STATE_ID,
        source_review_state_version=item["source_review_state_version"],
        review_provenance_version="quick-review-provenance-v1",
        prompt_payload=item["prompt_payload"], expected_response_payload=item["expected_response_payload"],
    )


def executor(activity: SessionActivity) -> ExecutionDeliveryService:
    """The real execution and trusted-context services over this one stored activity."""
    session = LearningSession(id=SESSION_A, user_id=USER_A, language_code="en", type="practice", status="active",
                              goal=dict(GOAL))
    reader = lambda value: Mock(**{"get_by_id.side_effect": lambda key: value if key == value.id else None})  # noqa: E731
    activity_reader = Mock(**{"get_by_id.side_effect": lambda key: activity if key == activity.id else None})
    session_reader = Mock(**{"get_for_user.side_effect": lambda *, session_id, user_id: (
        session if (session_id, user_id) == (SESSION_A, USER_A) else None)})
    context = ActivityContextService(
        sessions=session_reader, activities=activity_reader, learning_objects=reader(occurrence()),
        concepts=reader(WORD), transcript_segments=reader(SEGMENT), transcripts=reader(TRACK), videos=reader(VIDEO),
        translations=Mock(), romanizations=Mock(),
    )
    return ExecutionDeliveryService(context=context)


def serve(activity: SessionActivity):
    """Quick review's next through the real execution and trusted-context services."""
    return serving(activity).next(USER, SESSION_A)


def serving(activity: SessionActivity, *, before: list[SessionActivity] = (), chain=True) -> QuickReviewService:
    """Quick review's next over one snapshot read, as `v3.quick_review_next_snapshot` returns it: the batch,
    the applied answers (here: every question in `before`) and the open question with its real source rows."""
    from app.modules.learning.application.activity_context import GroundingChain
    from app.modules.learning.application.quick_review import QuickReviewSnapshot
    session = LearningSession(id=SESSION_A, user_id=USER_A, language_code="en", type="practice", status="active",
                              goal=dict(GOAL))
    grounded = activity.learning_object_id is not None and chain
    snapshot = QuickReviewSnapshot(
        session=session, activities=[*before, activity], applied_activity_ids={item.id for item in before},
        open_question=GroundingChain(activity=activity, learning_object=occurrence(), concept=WORD,
                                     transcript_segment=SEGMENT, transcript=TRACK) if grounded else None)
    sessions = Mock()
    sessions.quick_review_next_snapshot.side_effect = lambda *, user_id, session_id: (
        snapshot if (session_id, user_id) == (SESSION_A, USER_A)
        else QuickReviewSnapshot(session=None, activities=[], applied_activity_ids=set()))
    return QuickReviewService(
        profiles=Mock(), schedule=Mock(), saved=Mock(), known=Mock(), concepts=Mock(), examples=Mock(),
        glosses=Mock(), sessions=sessions, activities=Mock(), execution=executor(activity),
    )


def answer(activity: SessionActivity, option: int):
    """The answer through the real assessment and quick_review_v1 application."""
    service, parts = make_hardened_service(activity=activity)
    original = service.sessions.get_for_user
    service.sessions.get_for_user = lambda *, session_id, user_id: (
        original(session_id=session_id, user_id=user_id).model_copy(update={"goal": dict(GOAL)}))
    attempt = create_attempt(service, response={"selected_option": option})
    return service.assess_attempt(current_user(USER_A), attempt.id), parts


@pytest.mark.parametrize("source", ["video", "example", "meaning"])
def test_a_built_question_is_served_answered_and_moves_only_the_schedule(source):
    item = build_batch(source)
    assert ("learning_object_id" in item) == (source == "video")
    assert ("example_sentence_id" in item) == (source == "example")
    activity = stored(item)
    options = item["prompt_payload"]["options"]
    key = item["expected_response_payload"]["correct_option"]
    # Vietnamese answer and Vietnamese wrong options: never mixed with the English dictionary text.
    assert options[key] == VI_ANSWER[source]
    assert not set(options) & {gloss for _, gloss in POOL} and "To postpone." not in options

    served = serve(activity)
    assert served.status == "active", served.status
    execution = served.current_activity.activity.execution
    assert execution.options == options
    assert "correct_option" not in served.model_dump_json()
    if source == "video":
        assert SENTENCE in item["prompt_payload"]["question"]
        assert execution.context.kind == "video" and execution.context.library_item_id == LIBRARY_ITEM
    elif source == "example":
        assert execution.context.kind == "example"
    else:
        assert execution.question == "What does “put off” mean?" and execution.context is None

    result, parts = answer(activity, item["expected_response_payload"]["correct_option"])
    assert result.status == "created" and parts["review_states"].state.version == 1
    assert len(parts["review_events"].events) == 1
    assert parts["mastery"].rows == {} and result.mastery is None and result.skill_states == []


def test_a_video_question_whose_sentence_no_longer_matches_is_not_served():
    activity = stored(build_batch("video"))
    activity.prompt_payload["_materialization"]["provenance"]["source_transcript_segment_id"] = str(uuid4())
    assert serve(activity).status == "materialization_failed"


@pytest.mark.parametrize("source", ["video", "example", "meaning"])
def test_a_skipped_question_is_reported_closed_and_only_to_its_owner(source):
    """A25: a closed question is `activity_closed`, not a malformed payload; others still get not-found."""
    from app.modules.learning.contracts import ActivityExecutionError
    activity = stored(build_batch(source)).model_copy(update={"status": "skipped"})
    service = executor(activity)
    with pytest.raises(ActivityExecutionError, match="^activity_closed$"):
        service.get_execution(current_user(USER_A), ACTIVITY_ID)
    with pytest.raises(ActivityExecutionError, match="does not belong"):
        service.get_execution(current_user(USER_B), ACTIVITY_ID)


def test_a_video_question_skipped_between_the_two_reads_is_reported_closed():
    """A25 (live race on dev, 2026-10-20): the skip commits after the first read of the activity and
    before the trusted context reads it again; the answer is `activity_closed`, not unmaterialized."""
    from app.modules.learning.contracts import ActivityExecutionError
    active = stored(build_batch("video"))
    service = executor(active)
    service.context.activities.get_by_id.side_effect = [active, active.model_copy(update={"status": "skipped"})]
    with pytest.raises(ActivityExecutionError, match="^activity_closed$"):
        service.get_execution(current_user(USER_A), ACTIVITY_ID)


def test_the_execute_route_answers_409_for_a_closed_question():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.learning import get_activity_execution_service
    from tests.assessment.test_attempt_submission import AuthVerifier
    activity = stored(build_batch("meaning")).model_copy(update={"status": "skipped"})
    old = dict(app.dependency_overrides)
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier()
    app.dependency_overrides[get_activity_execution_service] = lambda: executor(activity)
    try:
        response = TestClient(app).get(f"/api/v1/v3/learner/me/session-activities/{ACTIVITY_ID}/execute",
                                       headers={"Authorization": "Bearer a.b.c"})
        assert response.status_code == 409 and response.json() == {"detail": "activity_closed"}
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)


def store_calls(**stores) -> dict[str, int]:
    """One store call is one PostgREST round trip in production."""
    counts: dict[str, int] = {}
    for name, store in stores.items():
        for call in store.mock_calls:
            if "." not in call[0]:
                counts[f"{name}.{call[0]}"] = counts.get(f"{name}.{call[0]}", 0) + 1
    return counts


def context_stores(context: ActivityContextService) -> dict:
    return {"activity": context.activities, "session": context.sessions, "occurrence": context.learning_objects,
            "concept": context.concepts, "segment": context.transcript_segments, "track": context.transcripts,
            "video": context.videos, "translation": context.translations, "romanization": context.romanizations}


VIDEO_QUESTION_READS = {"activity.get_by_id": 1, "occurrence.get_by_id": 1, "concept.get_by_id": 1,
                        "segment.get_by_id": 1, "track.get_by_id": 1}


@pytest.mark.parametrize("answered_before", [False, True], ids=["fresh batch", "batch with an answer"])
@pytest.mark.parametrize("source", ["video", "example", "meaning"])
def test_next_is_one_read_for_every_kind_of_question(source, answered_before):
    """Measured on dev (2026-10-20): 8-9 round trips for a video question, 3-4 otherwise, ~113 ms each.
    Now one: the snapshot holds the batch, its applied answers and the open question's trusted chain,
    which is checked without being read again."""
    activity = stored(build_batch(source))
    before = [activity.model_copy(update={"id": uuid4(), "position": 0})] if answered_before else []
    service = serving(activity, before=before)
    served = service.next(USER, SESSION_A)
    assert served.status == "active" and served.completed_count == int(answered_before)
    assert served.current_activity.activity.session_activity_id == activity.id
    assert store_calls(batch=service.sessions, questions=service.activities,
                       **context_stores(service.execution.context)) == {"batch.quick_review_next_snapshot": 1}


def test_a_chain_that_does_not_belong_to_the_question_is_not_served():
    """The snapshot's rows are rechecked like rows read one by one: another occurrence is refused."""
    from app.modules.learning.application.activity_context import GroundingChain
    activity = stored(build_batch("video"))
    service = serving(activity)
    snapshot = service.sessions.quick_review_next_snapshot(user_id=USER_A, session_id=SESSION_A)
    service.sessions.quick_review_next_snapshot.side_effect = lambda **_: snapshot.__class__(
        session=snapshot.session, activities=snapshot.activities, applied_activity_ids=set(),
        open_question=GroundingChain(activity=activity, learning_object=occurrence().model_copy(update={"id": uuid4()}),
                                     concept=WORD, transcript_segment=SEGMENT, transcript=TRACK))
    assert service.next(USER, SESSION_A).status == "materialization_failed"


def test_the_snapshot_repository_is_one_rpc_and_rebuilds_the_chain():
    from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
    activity = stored(build_batch("video"))
    session = LearningSession(id=SESSION_A, user_id=USER_A, language_code="en", type="practice", status="active",
                              goal=dict(GOAL))
    row = {"session": session.model_dump(mode="json"), "activities": [activity.model_dump(mode="json")],
           "applied_activity_ids": [], "open_activity_id": str(activity.id),
           "learning_object": occurrence().model_dump(mode="json"), "concept": WORD.model_dump(mode="json"),
           "transcript_segment": SEGMENT.model_dump(mode="json"), "transcript": TRACK.model_dump(mode="json")}
    client = Mock()
    client.rpc.return_value.execute.return_value = SimpleNamespace(data=row)
    snapshot = LearningSessionRepository(client).quick_review_next_snapshot(user_id=USER_A, session_id=SESSION_A)
    client.rpc.assert_called_once_with("quick_review_next_snapshot",
                                       {"p_user_id": str(USER_A), "p_session_id": str(SESSION_A)})
    assert snapshot.session.id == SESSION_A and [item.id for item in snapshot.activities] == [activity.id]
    assert snapshot.open_question.learning_object.id == LEARNING_OBJECT_ID
    assert snapshot.open_question.transcript.id == TRACK.id
    client.rpc.return_value.execute.return_value = SimpleNamespace(data={"session": None})
    assert LearningSessionRepository(client).quick_review_next_snapshot(
        user_id=USER_B, session_id=SESSION_A).session is None


SNAPSHOT_MIGRATION = Path(__file__).resolve().parents[2] / "supabase/migrations/20261020170000_quick_review_next_snapshot.sql"


def test_the_snapshot_rpc_reads_only_the_learners_own_batch_and_writes_nothing():
    sql = " ".join(SNAPSHOT_MIGRATION.read_text(encoding="utf-8").split()).casefold()
    assert "where id = p_session_id and user_id = p_user_id" in sql
    assert "stable security invoker set search_path = ''" in sql
    for write in ("insert into", "update v3.", "delete from"):
        assert write not in sql
    assert "a.status not in ('skipped', 'completed')" in sql
    assert "ap.user_id = p_user_id" in sql and "t.user_id = p_user_id" in sql
    assert "from public, anon, authenticated" in sql and "to service_role" in sql


def test_an_executed_video_question_reads_its_session_once():
    service = executor(stored(build_batch("video")))
    assert service.get_execution(current_user(USER_A), ACTIVITY_ID).status == "ready"
    assert store_calls(**context_stores(service.context)) == {
        **VIDEO_QUESTION_READS, "activity.get_by_id": 2, "session.get_for_user": 1}


@pytest.mark.parametrize("source", ["video", "meaning"])
def test_a_listed_question_is_served_only_from_its_owners_session(source):
    from app.modules.learning.contracts import ActivityExecutionError
    activity = stored(build_batch(source))
    service = executor(activity)
    session = LearningSession(id=SESSION_A, user_id=USER_A, language_code="en", type="practice", status="active",
                              goal=dict(GOAL))
    with pytest.raises(ActivityExecutionError, match="does not belong"):
        service.get_listed_execution(current_user(USER_B), activity, session)
    with pytest.raises(ActivityExecutionError, match="does not belong"):
        service.get_listed_execution(current_user(USER_A), activity, session.model_copy(update={"id": uuid4()}))

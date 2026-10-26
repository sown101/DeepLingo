"""ADR-020 section 7: practise a saved word from an example sentence ("choose the meaning")."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.kernel.activity_types import ActivityType
from app.modules.assessment.application.deterministic import (
    DeterministicAssessmentError,
    DeterministicAssessmentService,
)
from app.modules.assessment.domain.evidence_policy import evaluate_activity_attempt, resolve_activity_policy
from app.modules.content.contracts import Concept, ConceptType, DictionaryEntry, ExampleSentence, ExampleSourceKind
from app.modules.learning.application.example_practice import ExamplePracticeError, ExamplePracticeService
from app.modules.learning.application.execution import ActivityExecutionError, ExecutionDeliveryService
from app.modules.learning.application.video_learning import VideoLearningSessionError
from app.modules.learning.domain.example_practice import (
    EXAMPLE_PRACTICE_POLICY_VERSION,
    ExamplePracticeUnavailable,
    build_meaning_choice,
    pick_distractors,
)
from app.modules.learning.domain.session import LearningSession, SessionActivity
from tests.learning.test_video_learning_session import make_video_service

USER, OTHER = uuid4(), uuid4()
ENTRY = uuid4()
GLOSS = "To stop trying."


def make_concept(gloss=GLOSS, language="en"):
    return Concept(
        id=uuid4(), language_code=language, type=ConceptType.EXPRESSION, canonical_text="give up",
        normalized_text="give up", sense_key="to stop trying",
        metadata={"sense_gloss": gloss, "dictionary_entry_id": str(ENTRY), "dictionary_sense_id": "enwikt:giveup1"}
        if gloss else {},
    )


def make_example(concept, kind=ExampleSourceKind.DICTIONARY, text="She will give up smoking.", span=(9, 16)):
    return ExampleSentence(
        id=uuid4(), concept_id=concept.id, language_code=concept.language_code, text=text, text_key=text.lower(),
        target_form="give up", start_codepoint=span[0], end_codepoint=span[1], source_kind=kind,
        prompt_version="x" if kind == ExampleSourceKind.GENERATED else None,
        model_name="m" if kind == ExampleSourceKind.GENERATED else None,
    )


ENTRY_ROW = DictionaryEntry(
    id=ENTRY, language_code="en", headword="give up", normalized_headword="give up",
    definitions=[{"sense_id": "enwikt:giveup1", "text": GLOSS},
                 {"sense_id": "enwikt:giveup2", "text": "To surrender."},
                 {"sense_id": "enwikt:giveup3", "text": "To hand over.", "form_of": ["x"]}],
)


def make_service(concept, examples, *, saved=True, known=False, glosses=(("airport", "A place for planes."),
                                                                          ("quiz", "A short test."))):
    sessions = Mock()
    session = LearningSession(id=uuid4(), user_id=USER, language_code="en", type="practice", status="active",
                              goal={"origin": "example_practice"})
    sessions.start_or_resume_example_practice_session.return_value = (session, True)
    activity = SessionActivity(id=uuid4(), session_id=session.id, concept_id=concept.id,
                               activity_type=ActivityType.MCQ, position=1)
    other = Concept(id=uuid4(), language_code="en", type=ConceptType.VOCABULARY, canonical_text="meal",
                    normalized_text="meal", sense_key="k", metadata={"sense_gloss": "Food eaten at a set time."})

    def marks(flag):
        return SimpleNamespace(concept_ids_for=lambda user_id, ids: set(ids) if flag and user_id == USER else set())

    service = ExamplePracticeService(
        saved=SimpleNamespace(concept_ids_for=marks(saved).concept_ids_for,
                              list_for_user=lambda user_id: [{"concept_id": str(other.id)}]),
        known=marks(known),
        concepts=SimpleNamespace(get_by_id=lambda cid: concept if cid == concept.id else None,
                                 list_by_ids=lambda ids: [other] if other.id in ids else []),
        examples=SimpleNamespace(list_for_concept=lambda cid: list(examples)),
        dictionary=SimpleNamespace(get_by_id=lambda eid: ENTRY_ROW if eid == ENTRY else None),
        glosses=SimpleNamespace(sample_sense_glosses=lambda **_: list(glosses)),
        preferences=SimpleNamespace(get_by_language_for_user=lambda **_: SimpleNamespace(support_language_code="vi")),
        sessions=sessions, activities=SimpleNamespace(list_for_session=lambda sid: [activity]),
    )
    return service, sessions, activity


def user(user_id=USER):
    return SimpleNamespace(id=user_id)


# --- Option building ------------------------------------------------------------------------

def test_options_are_the_answer_plus_three_different_meanings():
    choice = build_meaning_choice(
        example_sentence_id=uuid4(), concept_id=uuid4(), language_code="en", sentence="She will give up smoking.",
        target_form="give up", correct_meaning=GLOSS, distractors=["to stop trying", "A", "B", "C"],
        example_source_kind="dictionary", seed=7,
    )
    options = choice.prompt_payload["options"]
    assert sorted(options) == sorted([GLOSS, "A", "B", "C"])
    # A24: the key is the index the learner submits, never the meaning text.
    assert choice.expected_response_payload == {"correct_option": options.index(GLOSS)}
    assert "She will give up smoking." in choice.prompt_payload["question"]
    assert choice.prompt_payload["_materialization"]["provenance"]["example_source_kind"] == "dictionary"


def test_too_few_distinct_meanings_is_not_offered():
    with pytest.raises(ExamplePracticeUnavailable):
        pick_distractors(GLOSS, ["to stop trying.", "", "x" * 400, "Only one"])


def test_options_are_stable_for_one_seed():
    args = dict(example_sentence_id=uuid4(), concept_id=uuid4(), language_code="en", sentence="s", target_form="t",
                correct_meaning="a", distractors=["b", "c", "d"], example_source_kind="generated", seed=3)
    assert build_meaning_choice(**args).prompt_payload["options"] == build_meaning_choice(**args).prompt_payload["options"]


# --- Starting -------------------------------------------------------------------------------

def test_start_stores_a_meaning_choice_on_the_example_and_never_trusts_the_client():
    concept = make_concept()
    example = make_example(concept)
    service, sessions, activity = make_service(concept, [example])

    started = service.start(user(), concept.id)

    kwargs = sessions.start_or_resume_example_practice_session.call_args.kwargs
    assert kwargs["user_id"] == USER and kwargs["concept_id"] == concept.id
    assert kwargs["example_sentence_id"] == example.id and kwargs["support_language_code"] == "vi"
    assert kwargs["policy_version"] == EXAMPLE_PRACTICE_POLICY_VERSION
    options = kwargs["prompt_payload"]["options"]
    assert len(set(options)) == 4 and GLOSS in options
    assert "To surrender." in options  # the entry's other sense is the first wrong option
    assert "To hand over." not in options  # an inflection pointer is not a meaning
    assert kwargs["expected_response_payload"] == {"correct_option": options.index(GLOSS)}
    assert "“give up”" in kwargs["prompt_payload"]["question"]
    assert started.next_session_activity_id == activity.id and started.activity_count == 1


def test_a_dictionary_example_is_preferred_over_an_ai_example():
    concept = make_concept()
    generated = make_example(concept, ExampleSourceKind.GENERATED, "I give up, it is too hard.", (2, 9))
    dictionary = make_example(concept)
    service, sessions, _ = make_service(concept, [generated, dictionary])

    service.start(user(), concept.id)

    assert sessions.start_or_resume_example_practice_session.call_args.kwargs["example_sentence_id"] == dictionary.id


def test_a_generated_example_can_back_the_activity_because_the_answer_is_the_dictionary_sense():
    concept = make_concept()
    generated = make_example(concept, ExampleSourceKind.GENERATED, "I give up, it is too hard.", (2, 9))
    service, sessions, _ = make_service(concept, [generated])

    service.start(user(), concept.id)

    payload = sessions.start_or_resume_example_practice_session.call_args.kwargs
    options = payload["prompt_payload"]["options"]
    assert options[payload["expected_response_payload"]["correct_option"]] == GLOSS
    assert payload["prompt_payload"]["_materialization"]["provenance"]["example_source_kind"] == "generated"


@pytest.mark.parametrize("scenario,code,status", [
    ("not_saved", "word_not_found", 404),
    ("known", "word_known", 409),
    ("no_example", "example_unavailable", 409),
    ("no_gloss", "example_unavailable", 409),
    ("few_meanings", "practice_needs_more_words", 409),
])
def test_start_fails_closed(scenario, code, status):
    concept = make_concept(gloss=None if scenario == "no_gloss" else GLOSS)
    examples = [] if scenario == "no_example" else [make_example(concept)]
    service, sessions, _ = make_service(
        concept, examples, saved=scenario != "not_saved", known=scenario == "known",
        glosses=() if scenario == "few_meanings" else (("a", "A"), ("b", "B")),
    )
    if scenario == "few_meanings":
        service.dictionary = SimpleNamespace(get_by_id=lambda eid: None)
    with pytest.raises(ExamplePracticeError) as error:
        service.start(user(), concept.id)
    assert (error.value.code, error.value.status_code) == (code, status)
    sessions.start_or_resume_example_practice_session.assert_not_called()


def test_another_learner_gets_the_same_answer_as_a_missing_word():
    concept = make_concept()
    service, _, _ = make_service(concept, [make_example(concept)])
    with pytest.raises(ExamplePracticeError) as other:
        service.start(user(OTHER), concept.id)
    with pytest.raises(ExamplePracticeError) as missing:
        service.start(user(), uuid4())
    assert (other.value.code, other.value.status_code) == (missing.value.code, missing.value.status_code) \
        == ("word_not_found", 404)


# --- Running the session --------------------------------------------------------------------

def stored_activity(concept, example, correct=GLOSS):
    choice = build_meaning_choice(
        example_sentence_id=example.id, concept_id=concept.id, language_code="en", sentence=example.text,
        target_form="give up", correct_meaning=correct, distractors=["B", "C", "D"],
        example_source_kind="dictionary", seed=1,
    )
    return SessionActivity(
        id=uuid4(), session_id=uuid4(), concept_id=concept.id, example_sentence_id=example.id,
        activity_type=ActivityType.MCQ, position=1, status="active",
        prompt_payload=choice.prompt_payload, expected_response_payload=choice.expected_response_payload,
    )


def execution_service(activity):
    generation = Mock()
    generation.authorized_activity.return_value = (activity, Mock())
    return ExecutionDeliveryService(context=generation), generation


def test_execution_serves_the_stored_question_without_the_answer_or_a_learning_object():
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    service, generation = execution_service(activity)

    result = service.get_execution(user(), activity.id)

    assert result.activity.learning_object_id is None
    assert result.activity.execution.options == activity.prompt_payload["options"]
    assert "correct_option" not in result.model_dump_json()
    generation.build_request.assert_not_called()


def test_execution_rejects_a_payload_for_another_example_or_concept():
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    activity.prompt_payload["_materialization"]["provenance"]["source_example_sentence_id"] = str(uuid4())
    service, _ = execution_service(activity)
    with pytest.raises(ActivityExecutionError):
        service.get_execution(user(), activity.id)


def test_a_wrong_owner_cannot_read_the_activity():
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    generation = Mock()
    generation.authorized_activity.side_effect = __import__(
        "app.modules.learning.domain.activity_builders", fromlist=["ActivityGenerationError"]
    ).ActivityGenerationError("SessionActivity does not belong to the authenticated user")
    with pytest.raises(ActivityExecutionError):
        ExecutionDeliveryService(context=generation).get_execution(user(OTHER), activity.id)


def test_the_key_is_the_dictionary_sense_and_grades_the_option_index_the_learner_sends():
    """A24: web and Flutter send `selected_option: <index>` (Attempt validation allows nothing else);
    choosing the dictionary sense is correct and any other option is wrong."""
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    options = activity.prompt_payload["options"]
    policy = resolve_activity_policy(ActivityType.MCQ)
    grades = {index: evaluate_activity_attempt(policy, activity,
                                               SimpleNamespace(response_payload={"selected_option": index})).score
              for index in range(len(options))}
    assert grades == {index: 1.0 if option == GLOSS else 0.0 for index, option in enumerate(options)}


def test_a_started_session_is_graded_right_for_the_sense_the_learner_picks():
    """End to end from the real start to grading: the stored key matches what the learner submits."""
    concept = make_concept()
    service, sessions, _ = make_service(concept, [make_example(concept)])
    service.start(user(), concept.id)
    stored = sessions.start_or_resume_example_practice_session.call_args.kwargs
    activity = SessionActivity(
        id=uuid4(), session_id=uuid4(), concept_id=concept.id, example_sentence_id=uuid4(),
        activity_type=ActivityType.MCQ, position=1, status="active",
        prompt_payload=stored["prompt_payload"], expected_response_payload=stored["expected_response_payload"])
    picked = stored["prompt_payload"]["options"].index(GLOSS)
    policy = resolve_activity_policy(ActivityType.MCQ)
    right = evaluate_activity_attempt(policy, activity, SimpleNamespace(response_payload={"selected_option": picked}))
    wrong = evaluate_activity_attempt(policy, activity,
                                      SimpleNamespace(response_payload={"selected_option": (picked + 1) % 4}))
    assert (right.score, wrong.score) == (1.0, 0.0)


A24_MIGRATION = Path(__file__).resolve().parents[2] / "supabase/migrations/20261020150000_example_practice_index_key_a24.sql"


def test_the_start_rpc_accepts_only_an_index_key_and_never_resumes_a_text_key_session():
    sql = " ".join(A24_MIGRATION.read_text(encoding="utf-8").split())
    assert "if p_policy_version <> 'adr020-example-practice-v2'" in sql
    assert "jsonb_typeof(p_expected_response_payload->'correct_option') <> 'number'" in sql
    assert "(p_expected_response_payload->>'correct_option') !~ '^[0-3]$'" in sql
    # A session of another policy (v1, text key) is abandoned instead of resumed, in both branches.
    assert sql.count("and v_session.goal->>'session_policy_version' = p_policy_version then") == 2
    assert "security invoker set search_path = ''" in sql
    assert "from public, anon, authenticated" in sql and "to service_role" in sql
    assert EXAMPLE_PRACTICE_POLICY_VERSION == "adr020-example-practice-v2"


def test_assessment_grounds_an_example_activity_to_its_concept_only():
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    service = DeterministicAssessmentService(
        attempts=Mock(), assessments=Mock(), sessions=Mock(), activities=Mock(), learning_objects=Mock(),
        concepts=SimpleNamespace(get_by_id=lambda cid: concept if cid == concept.id else None),
    )
    grounding = service._ground_activity(activity)
    assert grounding.concept_id == concept.id and grounding.learning_object_id is None
    service.learning_objects.get_by_id.assert_not_called()

    missing = activity.model_copy(update={"concept_id": uuid4()})
    with pytest.raises(DeterministicAssessmentError):
        service._ground_activity(missing)
    ungrounded = activity.model_copy(update={"example_sentence_id": None})
    with pytest.raises(DeterministicAssessmentError):
        service._ground_activity(ungrounded)


def example_session():
    return LearningSession(
        id=uuid4(), user_id=USER, language_code="en", type="practice", status="active",
        goal={"origin": "example_practice", "session_policy_version": EXAMPLE_PRACTICE_POLICY_VERSION,
              "concept_id": str(uuid4())},
    )


def test_the_session_runs_through_next_and_completes_without_marking_anything_known():
    service, sessions, _ = make_video_service()
    session = example_session()
    sessions.get_for_user.return_value = session
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    service.activities.list_for_session.return_value = [activity]
    service.answered.applied_activity_ids.return_value = set()
    service.execution, _ = execution_service(activity)

    running = service.next_activity(SimpleNamespace(id=USER), session.id)

    assert running.status == "active" and running.current_activity.activity.session_activity_id == activity.id
    service.generation.generate.assert_not_called()  # already materialized at start

    service.answered.applied_activity_ids.side_effect = lambda *, user_id, activity_ids: set(activity_ids)
    done = service.next_activity(SimpleNamespace(id=USER), session.id)
    assert done.status == "completed" and done.known is None
    sessions.mark_concept_known.assert_not_called()
    sessions.update_status_for_user.assert_called_once()


def test_an_example_session_with_a_foreign_policy_is_not_found():
    service, sessions, _ = make_video_service()
    session = example_session()
    session.goal["session_policy_version"] = "made-up"
    sessions.get_for_user.return_value = session
    with pytest.raises(VideoLearningSessionError) as error:
        service.next_activity(SimpleNamespace(id=USER), session.id)
    assert error.value.status_code == 404


# --- A24: questions stored under policy v1 (text key) take no new answer --------------------------

def v1_question(concept):
    """An example question stored before A24's fix: its key is the meaning text, not the index."""
    activity = stored_activity(concept, make_example(concept))
    return activity.model_copy(update={"expected_response_payload": {"correct_option": GLOSS}})


@pytest.mark.parametrize("session_status", ["active", "abandoned"])
def test_a_v1_text_key_question_is_closed_to_new_answers(session_status):
    from app.modules.assessment.application.attempts import ActivityAttemptError, ActivityAttemptService
    from app.modules.assessment.domain.attempt_submission import AttemptSubmission
    from tests.assessment.test_attempt_submission import FakeAttempts
    concept = make_concept()
    activity = v1_question(concept)
    service, generation = execution_service(activity)
    generation.authorized_activity.return_value = (activity, SimpleNamespace(status=session_status))
    with pytest.raises(ActivityExecutionError, match="^activity_closed$"):
        service.get_execution(user(), activity.id)
    attempts = FakeAttempts()
    with pytest.raises(ActivityAttemptError, match="^activity_closed$"):
        ActivityAttemptService(execution_service=service, attempts=attempts).submit_attempt(
            user(), activity.id, AttemptSubmission(submission_id=uuid4(), raw_response={"selected_option": 0}))
    assert attempts.rows == [] and attempts.insert_calls == 0


def test_a_v1_attempt_stored_earlier_still_returns_its_receipt_on_retry():
    """The retry contract holds: the same key and answer return the stored Attempt; nothing is written."""
    from app.modules.assessment.application.attempts import ActivityAttemptService
    from app.modules.assessment.domain.attempt_submission import AttemptSubmission
    from app.modules.assessment.domain.models import Attempt
    from tests.assessment.test_attempt_submission import FakeAttempts
    concept = make_concept()
    activity = v1_question(concept)
    service, _ = execution_service(activity)
    attempts, submission_id = FakeAttempts(), uuid4()
    stored = Attempt(id=uuid4(), activity_id=activity.id, user_id=USER, submission_id=submission_id,
                     attempt_number=1, response_payload={"selected_option": 0})
    attempts.rows.append(stored)
    receipt = ActivityAttemptService(execution_service=service, attempts=attempts).submit_attempt(
        user(), activity.id, AttemptSubmission(submission_id=submission_id, raw_response={"selected_option": 0}))
    assert receipt.attempt.attempt_id == stored.id and attempts.insert_calls == 0


def test_a_pending_v1_attempt_is_never_graded():
    """An Attempt stored on a v1 question before the fix is not assessed: no wrong score, no FSRS move."""
    from app.modules.assessment.application.evidence_application import MasteryUpdateError
    from tests.assessment.test_application_transaction import create_attempt, make_hardened_service
    from tests.assessment.test_evidence_application import ACTIVITY_ID, CONCEPT_ID, SESSION_A, USER_A, current_user
    concept = make_concept()
    activity = v1_question(concept).model_copy(update={"id": ACTIVITY_ID, "session_id": SESSION_A,
                                                      "concept_id": CONCEPT_ID})
    service, parts = make_hardened_service(activity=activity)
    attempt = create_attempt(service, response={"selected_option": activity.prompt_payload["options"].index(GLOSS)})
    with pytest.raises(MasteryUpdateError, match="^activity_closed$"):
        service.assess_attempt(current_user(USER_A), attempt.id)
    assert parts["assessments"].rows == {} and parts["review_events"].events == []
    assert parts["applications"].rows == {}

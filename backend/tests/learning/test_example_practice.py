"""ADR-020 section 7: practise a saved word from an example sentence ("choose the meaning")."""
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
    assert choice.expected_response_payload == {"correct_option": GLOSS}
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
    assert kwargs["expected_response_payload"] == {"correct_option": GLOSS}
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
    assert payload["expected_response_payload"]["correct_option"] == GLOSS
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
    generation.authorized_activity.return_value = activity
    return ExecutionDeliveryService(generation_service=generation), generation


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
        ExecutionDeliveryService(generation_service=generation).get_execution(user(OTHER), activity.id)


def test_the_key_is_the_dictionary_sense_and_grades_by_exact_option():
    concept = make_concept()
    activity = stored_activity(concept, make_example(concept))
    policy = resolve_activity_policy(ActivityType.MCQ)
    right = evaluate_activity_attempt(policy, activity, SimpleNamespace(response_payload={"selected_option": GLOSS}))
    wrong = evaluate_activity_attempt(policy, activity, SimpleNamespace(response_payload={"selected_option": "B"}))
    assert (right.score, wrong.score) == (1.0, 0.0)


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
    service.attempts.list_for_activity_user.return_value = []
    service.execution, _ = execution_service(activity)

    running = service.next_activity(SimpleNamespace(id=USER), session.id)

    assert running.status == "active" and running.current_activity.activity.session_activity_id == activity.id
    service.generation.generate.assert_not_called()  # already materialized at start

    service.attempts.list_for_activity_user.return_value = [SimpleNamespace(id=uuid4())]
    service.assessments.get_first_for_attempt.return_value = SimpleNamespace(id=uuid4())
    service.assessment_applications.get_for_assessment.return_value = SimpleNamespace(id=uuid4())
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

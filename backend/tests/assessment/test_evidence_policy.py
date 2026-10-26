from uuid import UUID, uuid4

import pytest

from app.modules.assessment.domain.policy import DeterministicAssessment
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Attempt
from app.modules.learning.domain.session import SessionActivity
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.domain.evidence_policy import (
    ActivityEvidencePolicyError,
    POLICY_REGISTRY,
    assessment_payload,
    evaluate_activity_attempt,
    normalize_text_response,
    resolve_activity_policy,
)
from app.modules.assessment.application.evidence_application import (
    MasteryEvidenceService,
    MasteryUpdateError,
)
from tests.assessment.test_evidence_application import (
    ACTIVITY_ID,
    CONCEPT_ID,
    LEARNING_OBJECT_ID,
    USER_A,
    FakeAssessments,
    FakeAttempts,
    FakeConcepts,
    FakeLearningObjects,
    FakeSessions,
    TransactionalAssessmentApplications,
    create_attempt,
    current_user,
)


ATTEMPT_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
ASSESSMENT_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


def make_activity(activity_type=ActivityType.MCQ, expected=None):
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=uuid4(),
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=activity_type,
        position=1,
        expected_response_payload=expected if expected is not None else {"correct_option": "B"},
    )


def make_attempt(response=None):
    return Attempt(
        id=ATTEMPT_ID,
        activity_id=ACTIVITY_ID,
        user_id=USER_A,
        response_payload=response if response is not None else {"selected_option": "B"},
    )


def make_policy_service(activity):
    return MasteryEvidenceService(
        attempts=FakeAttempts(),
        assessments=FakeAssessments(),
        sessions=FakeSessions(),
        activities=FixedActivityRepo(activity),
        learning_objects=FakeLearningObjects(),
        concepts=FakeConcepts(),
        assessment_applications=TransactionalAssessmentApplications(),
    )


class FixedActivityRepo:
    def __init__(self, activity):
        self.activity = activity

    def get_by_id(self, activity_id):
        return self.activity if activity_id == self.activity.id else None


def test_every_supported_activity_type_resolves_to_exactly_one_policy():
    removed = {ActivityType.RECALL, ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD}
    assert set(POLICY_REGISTRY) == set(ActivityType) - removed

    for activity_type in POLICY_REGISTRY:
        assert resolve_activity_policy(activity_type).activity_type == activity_type


@pytest.mark.parametrize("activity_type", [ActivityType.RECALL, ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD])
def test_activity_types_without_a_grader_have_no_policy(activity_type):
    with pytest.raises(ActivityEvidencePolicyError):
        resolve_activity_policy(activity_type)


def test_unknown_activity_type_fails_safely():
    with pytest.raises(ActivityEvidencePolicyError):
        resolve_activity_policy("invented")


def test_policy_resolution_does_not_mutate_state():
    first = resolve_activity_policy(ActivityType.MCQ)
    second = resolve_activity_policy(ActivityType.MCQ)

    assert first == second


def test_mcq_correct_option_scores_one():
    policy = resolve_activity_policy(ActivityType.MCQ)

    result = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "B"}))

    assert result.status == "assessed"
    assert result.correct is True
    assert result.score == 1


def test_mcq_incorrect_option_scores_zero():
    policy = resolve_activity_policy(ActivityType.MCQ)
    result = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "A"}))

    assert result.score == 0
    assert policy.evidence_dimensions == [MasteryDimension.RECOGNITION]


def test_mcq_malformed_response_is_no_evidence():
    policy = resolve_activity_policy(ActivityType.MCQ)

    result = evaluate_activity_attempt(policy, make_activity(), make_attempt({}))

    assert result.status == "no_evidence"
    assert result.score is None


def test_mcq_only_produces_recognition_evidence():
    assert resolve_activity_policy(ActivityType.MCQ).evidence_dimensions == [MasteryDimension.RECOGNITION]


def test_cloze_normalized_exact_match_scores_one():
    policy = resolve_activity_policy(ActivityType.CLOZE)
    activity = make_activity(ActivityType.CLOZE, {"answer": "Put it off"})
    attempt = make_attempt({"answer": "  put   IT off  "})

    result = evaluate_activity_attempt(policy, activity, attempt)

    assert result.correct is True
    assert result.score == 1
    assert result.metadata["normalization"] == "NFKC + strip + casefold + whitespace collapse + no spaces beside Han/kana"


@pytest.mark.parametrize("expected, typed, correct", [
    ("大家好， 欢迎收听我们的播客。 在这里", "大家好，欢迎收听我们的播客。在这里", True),  # AI transcript spaces
    ("今天 天气 很好", "今天天气很好", True),
    ("こんにちは 世界", "こんにちは世界", True),
    ("안녕 하세요", "안녕하세요", False),  # Korean spacing is meaningful
    ("put it off", "putitoff", False),
    ("我用 iPhone 拍照", "我用iphone拍照", True),
])
def test_spaces_beside_han_and_kana_are_insignificant(expected, typed, correct):
    policy = resolve_activity_policy(ActivityType.DICTATION)
    result = evaluate_activity_attempt(policy, make_activity(ActivityType.DICTATION, {"text": expected}),
                                       make_attempt({"text": typed}))
    assert result.correct is correct


def test_cloze_incorrect_answer_scores_zero():
    policy = resolve_activity_policy(ActivityType.CLOZE)

    result = evaluate_activity_attempt(policy, make_activity(ActivityType.CLOZE, {"answer": "put it off"}), make_attempt({"answer": "cancel"}))

    assert result.correct is False
    assert result.score == 0


def test_normalization_keeps_punctuation_and_words():
    assert normalize_text_response(" Hello,   WORLD! ") == "hello, world!"


def test_cloze_has_no_unintended_multi_dimension_evidence():
    assert resolve_activity_policy(ActivityType.CLOZE).evidence_dimensions == [MasteryDimension.RECALL]


def test_dictation_correct_transcription_scores_one_on_listening():
    policy = resolve_activity_policy(ActivityType.DICTATION)
    result = evaluate_activity_attempt(
        policy,
        make_activity(ActivityType.DICTATION, {"text": "hello there"}),
        make_attempt({"text": " Hello  There "}),
    )

    assert result.score == 1
    assert policy.evidence_dimensions == [MasteryDimension.LISTENING]


def test_dictation_incorrect_transcription_is_zero_listening_evidence():
    policy = resolve_activity_policy(ActivityType.DICTATION)
    result = evaluate_activity_attempt(policy, make_activity(ActivityType.DICTATION, {"text": "hello"}), make_attempt({"text": "goodbye"}))

    assert result.score == 0
    assert policy.evidence_dimensions == [MasteryDimension.LISTENING]


def test_dictation_missing_trusted_text_is_no_evidence():
    policy = resolve_activity_policy(ActivityType.DICTATION)

    result = evaluate_activity_attempt(policy, make_activity(ActivityType.DICTATION, {}), make_attempt({"text": "hello"}))

    assert result.status == "no_evidence"


@pytest.mark.parametrize("activity_type", [ActivityType.WATCH, ActivityType.SPEAKING, ActivityType.SHADOWING, ActivityType.ROLEPLAY, ActivityType.NOTICE, ActivityType.REVIEW])
def test_unsupported_activities_return_no_evidence(activity_type):
    policy = resolve_activity_policy(activity_type)

    result = evaluate_activity_attempt(policy, make_activity(activity_type, {}), make_attempt({}))

    assert policy.produces_evidence is False
    assert result.status == "no_evidence"


def test_zero_score_and_no_evidence_remain_distinguishable():
    policy = resolve_activity_policy(ActivityType.MCQ)
    incorrect = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "A"}))
    malformed = evaluate_activity_attempt(policy, make_activity(), make_attempt({}))

    assert incorrect.status == "assessed"
    assert incorrect.score == 0
    assert malformed.status == "no_evidence"
    assert malformed.score is None


def test_expected_answer_comes_from_trusted_activity_data():
    policy = resolve_activity_policy(ActivityType.MCQ)
    activity = make_activity(expected={"correct_option": "C"})
    attempt = make_attempt({"selected_option": "B", "correct_option": "B"})

    result = evaluate_activity_attempt(policy, activity, attempt)

    assert result.score == 0


def test_client_cannot_submit_score_evidence_skill_or_modality():
    policy = resolve_activity_policy(ActivityType.MCQ)
    activity = make_activity(expected={"correct_option": "B"})
    attempt = make_attempt(
        {
            "selected_option": "B",
            "score": 0,
            "evidence": [{"dimension": "speaking"}],
            "skill": "speaking",
            "modality": "speech",
        }
    )

    result = evaluate_activity_attempt(policy, activity, attempt)

    assert result.score == 1
    assert policy.evidence_dimensions == [MasteryDimension.RECOGNITION]


def test_assessment_payload_carries_score_correctness_and_the_dimension_score_column():
    policy = resolve_activity_policy(ActivityType.MCQ)
    evaluation = DeterministicAssessment(
        activity_type=ActivityType.MCQ,
        evaluator_type=policy.evaluator_type,
        status="assessed",
        correct=True,
        score=1,
        confidence=1,
        reason="test",
    )

    payload = assessment_payload(
        assessment_id=ASSESSMENT_ID,
        attempt=make_attempt(),
        policy=policy,
        assessment=evaluation,
    )

    assert payload["overall_score"] == 1
    assert payload["meaning_score"] == 1
    assert payload["feedback"]["assessment"]["correct"] is True
    assert "evidence" not in payload["feedback"]


def test_the_score_column_follows_the_policy_dimension():
    policy = resolve_activity_policy(ActivityType.CLOZE)
    evaluation = evaluate_activity_attempt(policy, make_activity(ActivityType.CLOZE, {"answer": "x"}), make_attempt({"answer": "x"}))

    payload = assessment_payload(assessment_id=ASSESSMENT_ID, attempt=make_attempt(), policy=policy, assessment=evaluation)

    assert policy.evidence_dimensions == [MasteryDimension.RECALL]
    assert payload["meaning_score"] == evaluation.score


def test_deterministic_confidence_is_explicit():
    policy = resolve_activity_policy(ActivityType.MCQ)
    evaluation = evaluate_activity_attempt(policy, make_activity(), make_attempt())

    assert evaluation.confidence == 1


def test_score_confidence_and_weight_are_distinct_fields():
    policy = resolve_activity_policy(ActivityType.MCQ)
    evaluation = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "A"}))

    assert evaluation.score == 0
    assert evaluation.confidence == 1
    assert policy.evidence_weight == 1


def test_duplicate_assessment_reused_without_sample_inflation():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=UUID("33333333-3333-3333-3333-333333333333"),
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=ActivityType.MCQ,
        position=1,
        prompt_payload={"activity_kind": "mcq"},
        expected_response_payload={"correct_option": "delay"},
        status="active",
    )
    service = make_policy_service(activity)
    attempt = create_attempt(service)

    first = service.assess_attempt(current_user(USER_A), attempt.id)
    second = service.assess_attempt(current_user(USER_A), attempt.id)

    assert first.status == "created"
    assert second.status == "reused"
    assert len(service.assessment_applications.rows) == 1


def test_watch_creates_no_evidence_and_no_application():
    activity = SessionActivity(
        id=ACTIVITY_ID,
        session_id=UUID("33333333-3333-3333-3333-333333333333"),
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=ActivityType.WATCH,
        position=1,
        prompt_payload={"activity_kind": "watch"},
        expected_response_payload={},
        status="active",
    )
    service = make_policy_service(activity)
    attempt = create_attempt(service, {})

    result = service.assess_attempt(current_user(USER_A), attempt.id)

    assert result.status == "no_evidence"
    assert service.assessment_applications.rows == {}

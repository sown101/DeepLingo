from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.modules.assessment.domain.policy import DeterministicAssessment
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Attempt, Evidence
from app.modules.learning.domain.session import SessionActivity
from app.modules.learner.domain.models import MasteryDimension
from app.modules.assessment.domain.evidence_policy import (
    ActivityEvidencePolicyError,
    POLICY_REGISTRY,
    assessment_payload,
    derive_evidence,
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
    FakeMastery,
    FakeSessions,
    FakeSkillStates,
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
        mastery=FakeMastery(),
        sessions=FakeSessions(),
        activities=FixedActivityRepo(activity),
        learning_objects=FakeLearningObjects(),
        skill_states=FakeSkillStates(),
        concepts=FakeConcepts(),
    )


class FixedActivityRepo:
    def __init__(self, activity):
        self.activity = activity

    def get_by_id(self, activity_id):
        return self.activity if activity_id == self.activity.id else None


def test_every_activity_type_resolves_to_exactly_one_policy():
    assert set(POLICY_REGISTRY) == set(ActivityType)

    for activity_type in ActivityType:
        assert resolve_activity_policy(activity_type).activity_type == activity_type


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


def test_mcq_incorrect_option_scores_zero_with_evidence():
    policy = resolve_activity_policy(ActivityType.MCQ)
    result = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "A"}))
    evidence = derive_evidence(
        policy=policy,
        assessment=result,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=LEARNING_OBJECT_ID,
    )

    assert result.score == 0
    assert evidence[0].score == 0
    assert evidence[0].dimension == MasteryDimension.RECOGNITION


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
    assert result.metadata["normalization"] == "NFKC + strip + casefold + whitespace collapse"


def test_cloze_incorrect_answer_scores_zero():
    policy = resolve_activity_policy(ActivityType.CLOZE)

    result = evaluate_activity_attempt(policy, make_activity(ActivityType.CLOZE, {"answer": "put it off"}), make_attempt({"answer": "cancel"}))

    assert result.correct is False
    assert result.score == 0


def test_normalization_keeps_punctuation_and_words():
    assert normalize_text_response(" Hello,   WORLD! ") == "hello, world!"


def test_cloze_has_no_unintended_multi_dimension_evidence():
    assert resolve_activity_policy(ActivityType.CLOZE).evidence_dimensions == [MasteryDimension.RECALL]


def test_dictation_correct_transcription_produces_listening_evidence():
    policy = resolve_activity_policy(ActivityType.DICTATION)
    result = evaluate_activity_attempt(
        policy,
        make_activity(ActivityType.DICTATION, {"text": "hello there"}),
        make_attempt({"text": " Hello  There "}),
    )
    evidence = derive_evidence(
        policy=policy,
        assessment=result,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=LEARNING_OBJECT_ID,
    )

    assert result.score == 1
    assert [item.dimension for item in evidence] == [MasteryDimension.LISTENING]


def test_dictation_incorrect_transcription_is_zero_listening_evidence():
    policy = resolve_activity_policy(ActivityType.DICTATION)
    result = evaluate_activity_attempt(policy, make_activity(ActivityType.DICTATION, {"text": "hello"}), make_attempt({"text": "goodbye"}))

    assert result.score == 0
    assert policy.evidence_dimensions == [MasteryDimension.LISTENING]


def test_dictation_missing_trusted_text_is_no_evidence():
    policy = resolve_activity_policy(ActivityType.DICTATION)

    result = evaluate_activity_attempt(policy, make_activity(ActivityType.DICTATION, {}), make_attempt({"text": "hello"}))

    assert result.status == "no_evidence"


@pytest.mark.parametrize("activity_type", [ActivityType.WATCH, ActivityType.SPEAKING, ActivityType.SHADOWING, ActivityType.ROLEPLAY, ActivityType.NOTICE, ActivityType.RECALL, ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD, ActivityType.REVIEW])
def test_unsupported_activities_return_no_evidence(activity_type):
    policy = resolve_activity_policy(activity_type)

    result = evaluate_activity_attempt(policy, make_activity(activity_type, {}), make_attempt({}))

    assert policy.produces_evidence is False
    assert result.status == "no_evidence"
    assert derive_evidence(
        policy=policy,
        assessment=result,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=None,
    ) == []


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


def test_assessment_exists_independently_from_evidence_payload():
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
    evidence: list[Evidence] = []

    payload = assessment_payload(
        assessment_id=ASSESSMENT_ID,
        attempt=make_attempt(),
        policy=policy,
        assessment=evaluation,
        evidence=evidence,
    )

    assert payload["overall_score"] == 1
    assert payload["feedback"]["assessment"]["correct"] is True
    assert payload["feedback"]["evidence"] == []


def test_evidence_is_derived_according_to_policy_dimensions():
    policy = resolve_activity_policy(ActivityType.CLOZE)
    evaluation = evaluate_activity_attempt(policy, make_activity(ActivityType.CLOZE, {"answer": "x"}), make_attempt({"answer": "x"}))

    evidence = derive_evidence(
        policy=policy,
        assessment=evaluation,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=LEARNING_OBJECT_ID,
    )

    assert [item.dimension for item in evidence] == policy.evidence_dimensions


def test_confidence_is_explicit_and_not_mastery_confidence():
    policy = resolve_activity_policy(ActivityType.MCQ)
    evaluation = evaluate_activity_attempt(policy, make_activity(), make_attempt())
    evidence = derive_evidence(
        policy=policy,
        assessment=evaluation,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=None,
    )

    assert evaluation.confidence == 1
    assert evidence[0].confidence == 1


def test_score_confidence_and_weight_are_distinct_fields():
    policy = resolve_activity_policy(ActivityType.MCQ)
    evaluation = evaluate_activity_attempt(policy, make_activity(), make_attempt({"selected_option": "A"}))
    evidence = derive_evidence(
        policy=policy,
        assessment=evaluation,
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=None,
    )[0]

    assert evidence.score == 0
    assert evidence.confidence == 1
    assert evidence.weight == 1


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
    assert service.mastery.rows[(USER_A, CONCEPT_ID)].sample_count == 1
    assert service.skill_states.upserts == len(first.skill_contributions)


def test_watch_does_not_change_mastery_or_skill_state():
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
    assert service.mastery.rows == {}
    assert service.skill_states.upserts == 0


def test_policy_and_evaluation_do_not_directly_mutate_learner_state():
    source = Path("app/modules/assessment/domain/evidence_policy.py").read_text()

    assert ".upsert" not in source
    assert ".update(" not in source
    assert ".insert(" not in source
    assert "MasteryUpdater" not in source
    assert "SkillAggregator" not in source


def test_mastery_and_skill_mutation_owners_remain_separate():
    mastery_source = Path("app/modules/assessment/application/evidence_application.py").read_text()
    skill_source = Path("app/modules/learner/domain/skill_mapping.py").read_text()
    targets_source = Path("app/modules/learner/domain/targets.py").read_text()
    policy_source = Path("app/modules/assessment/domain/evidence_policy.py").read_text()

    # Assessment owns the single (non-atomic legacy) write call per learner table;
    # learner owns the pure mapping/target computation and never writes.
    assert mastery_source.count("self.mastery.upsert_for_user") == 1
    assert mastery_source.count("self.skill_states.upsert_state") == 1
    assert "upsert" not in skill_source
    assert "upsert" not in targets_source
    assert "upsert_for_user" not in policy_source
    assert "upsert_state" not in policy_source

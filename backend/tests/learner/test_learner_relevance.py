from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.modules.identity.contracts import AuthenticationError, CurrentUser
from app.modules.content.domain.knowledge import Concept, ConceptType, LearningObject
from app.modules.learner.domain.models import (
    ConceptMastery,
    LearnerSkillState,
    MasteryState,
    SkillType,
    UserLanguagePreference,
)
from app.modules.learner.domain.relevance import (
    LearnerRelevanceResult,
    LearnerRelevanceScorer,
    difficulty_fit_factor,
    infer_target_skills,
    mastery_gap_factor,
)
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
LO_ID = UUID("33333333-3333-3333-3333-333333333333")
CONCEPT_ID = UUID("44444444-4444-4444-4444-444444444444")


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def make_learning_object(
    *,
    learning_value_score=0.8,
    difficulty_score=0.45,
    supported_activity_types=None,
    concept_id=CONCEPT_ID,
):
    activity_types = ["mcq"] if supported_activity_types is None else supported_activity_types
    return LearningObject(
        id=LO_ID,
        concept_id=concept_id,
        video_id=uuid4(),
        transcript_segment_id=uuid4(),
        evidence_text="putting it off",
        start_ms=0,
        end_ms=1000,
        learning_value_score=learning_value_score,
        difficulty_score=difficulty_score,
        supported_activity_types=activity_types,
    )


def make_concept(*, language_code="en", concept_type=ConceptType.VOCABULARY):
    return Concept(
        id=CONCEPT_ID,
        language_code=language_code,
        type=concept_type,
        canonical_text="put something off",
        normalized_text="put something off",
        sense_key="to delay doing something",
    )


def make_preference(language_code="en", user_id=USER_A):
    return UserLanguagePreference(id=uuid4(), user_id=user_id, language_code=language_code, is_primary=True)


def make_mastery(*, overall=0.2, confidence=0.8, state=MasteryState.FAMILIAR, sample_count=3):
    return ConceptMastery(
        user_id=USER_A,
        concept_id=CONCEPT_ID,
        recognition=overall,
        comprehension=overall,
        listening=overall,
        recall=overall,
        production=overall,
        speaking=overall,
        overall=overall,
        confidence=confidence,
        state=state,
        sample_count=sample_count,
    )


def make_skill(skill=SkillType.VOCABULARY, *, score=0.2, language_code="en", user_id=USER_A):
    return LearnerSkillState(
        user_id=user_id,
        language_code=language_code,
        skill=skill,
        score=score,
        confidence=0.8,
        sample_count=4,
    )


def score_direct(*, lo=None, concept=None, mastery=None, skill_states=None, target_skills=None):
    return LearnerRelevanceScorer().score(
        learning_object=lo or make_learning_object(),
        concept=concept or make_concept(),
        language_preference=make_preference(),
        mastery=mastery,
        skill_states=skill_states if skill_states is not None else [make_skill()],
        target_skills=target_skills,
    )


def test_unknown_concept_gets_discovery_relevance_not_weak_label():
    factor = mastery_gap_factor(None)

    assert factor.value == 0.72
    assert "discovery relevance" in factor.reason
    assert "weak" not in factor.reason.casefold()


def test_weak_partial_and_mastered_mastery_have_ordered_relevance():
    weak = mastery_gap_factor(make_mastery(overall=0.1, confidence=0.9, state=MasteryState.FAMILIAR, sample_count=3))
    partial = mastery_gap_factor(make_mastery(overall=0.55, confidence=0.9, state=MasteryState.UNDERSTOOD, sample_count=4))
    mastered = mastery_gap_factor(make_mastery(overall=0.95, confidence=0.9, state=MasteryState.MASTERED, sample_count=8))

    assert weak.value > partial.value > mastered.value


def test_mastery_confidence_is_not_confused_with_mastery_score():
    low_confidence = mastery_gap_factor(make_mastery(overall=0.2, confidence=0.1))
    high_confidence = mastery_gap_factor(make_mastery(overall=0.2, confidence=0.9))

    assert low_confidence.value != high_confidence.value
    assert abs(low_confidence.value - high_confidence.value) <= 0.1


def test_weak_relevant_skill_scores_higher_than_strong_skill():
    weak = score_direct(skill_states=[make_skill(score=0.1)])
    strong = score_direct(skill_states=[make_skill(score=0.9)])

    assert weak.factors["skill_gap"].value > strong.factors["skill_gap"].value
    assert weak.priority_score > strong.priority_score


def test_missing_skill_state_does_not_fabricate_weakness():
    result = score_direct(skill_states=[])

    assert result.factors["skill_gap"].value is None
    assert result.factors["skill_gap"].weighted_score == 0


def test_high_learning_value_contributes_more_than_low_learning_value():
    high = score_direct(lo=make_learning_object(learning_value_score=0.9))
    low = score_direct(lo=make_learning_object(learning_value_score=0.2))

    assert high.factors["learning_value"].value > low.factors["learning_value"].value
    assert high.priority_score > low.priority_score


def test_unknown_learning_value_is_unavailable():
    result = score_direct(lo=make_learning_object(learning_value_score=None))

    assert result.factors["learning_value"].status == "unavailable"
    assert result.factors["learning_value"].value is None


def test_appropriate_difficulty_scores_above_too_difficult():
    appropriate = difficulty_fit_factor(make_learning_object(difficulty_score=0.35), [make_skill(score=0.2)], [SkillType.VOCABULARY])
    too_difficult = difficulty_fit_factor(make_learning_object(difficulty_score=0.95), [make_skill(score=0.2)], [SkillType.VOCABULARY])

    assert appropriate.value > too_difficult.value
    assert "too difficult" in too_difficult.reason


def test_unknown_difficulty_is_unavailable():
    factor = difficulty_fit_factor(make_learning_object(difficulty_score=None), [make_skill()], [SkillType.VOCABULARY])

    assert factor.status == "unavailable"
    assert factor.value is None


def test_high_gap_and_high_learning_value_gives_high_priority():
    result = score_direct(
        lo=make_learning_object(learning_value_score=1, difficulty_score=0.35),
        mastery=make_mastery(overall=0.05, confidence=0.9),
        skill_states=[make_skill(score=0.1)],
    )

    assert result.priority_score >= 0.75


def test_mastered_and_low_value_gives_low_priority():
    result = score_direct(
        lo=make_learning_object(learning_value_score=0.1, difficulty_score=0.2),
        mastery=make_mastery(overall=0.95, confidence=0.9, state=MasteryState.MASTERED, sample_count=8),
        skill_states=[make_skill(score=0.9)],
    )

    assert result.priority_score < 0.35


def test_activity_types_infer_trusted_target_skills():
    lo = make_learning_object(supported_activity_types=["dictation", "shadowing"])

    skills = infer_target_skills(lo, make_concept())

    assert skills == [SkillType.LISTENING, SkillType.SPEAKING, SkillType.PRONUNCIATION]


def test_concept_type_infers_skill_when_activity_types_missing():
    lo = make_learning_object(supported_activity_types=[])

    assert infer_target_skills(lo, make_concept(concept_type=ConceptType.GRAMMAR)) == [SkillType.GRAMMAR]


def test_same_inputs_produce_same_result():
    kwargs = {
        "lo": make_learning_object(),
        "concept": make_concept(),
        "mastery": make_mastery(),
        "skill_states": [make_skill()],
    }

    assert score_direct(**kwargs) == score_direct(**kwargs)


def test_explanation_matches_factor_breakdown():
    result = score_direct(mastery=make_mastery(overall=0.05), skill_states=[make_skill(score=0.9)])
    strongest = max(
        (factor for factor in result.factors.values() if factor.value is not None),
        key=lambda factor: factor.weighted_score,
    )

    assert strongest.name.replace("_", " ") in result.explanation


def test_weighted_contributions_sum_to_final_score():
    result = score_direct(mastery=make_mastery(), skill_states=[make_skill()])
    total = round(sum(factor.weighted_score for factor in result.factors.values()), 3)

    assert result.relevance_score == total
    assert result.priority_score == result.relevance_score


class AuthVerifier:
    def __init__(self, user_id=USER_A, fail=False):
        self.user_id = user_id
        self.fail = fail

    def verify(self, token: str):
        if self.fail or token == "expired":
            raise AuthenticationError("invalid")
        return current_user(self.user_id)


def test_result_model_rejects_out_of_bounds_score():
    with pytest.raises(ValueError):
        LearnerRelevanceResult(
            learning_object_id=LO_ID,
            concept_id=CONCEPT_ID,
            eligible=True,
            eligibility_reason="language_preference_match",
            relevance_score=1.2,
            priority_score=1,
            explanation="broken",
            completeness=1,
        )

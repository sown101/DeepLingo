from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING
from uuid import UUID

from app.modules.assessment.domain.policy import ActivityEvidencePolicy, DeterministicAssessment
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Attempt, Evidence
from app.modules.learner.contracts import MasteryDimension

if TYPE_CHECKING:
    # Type-only: learning sits above assessment in the module DAG (ADR-015).
    from app.modules.learning.contracts import SessionActivity


class ActivityEvidencePolicyError(ValueError):
    pass


POLICY_REGISTRY: dict[ActivityType, ActivityEvidencePolicy] = {
    ActivityType.WATCH: ActivityEvidencePolicy(
        activity_type=ActivityType.WATCH,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="WATCH is exposure only and does not produce mastery evidence.",
    ),
    ActivityType.NOTICE: ActivityEvidencePolicy(
        activity_type=ActivityType.NOTICE,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="NOTICE has no trustworthy deterministic evaluator.",
    ),
    ActivityType.MCQ: ActivityEvidencePolicy(
        activity_type=ActivityType.MCQ,
        expected_response_type="selected_option",
        evaluator_type="deterministic_mcq",
        evidence_dimensions=[MasteryDimension.RECOGNITION],
        evidence_weight=1,
        assessment_confidence=1,
        produces_evidence=True,
    ),
    ActivityType.CLOZE: ActivityEvidencePolicy(
        activity_type=ActivityType.CLOZE,
        expected_response_type="answer",
        evaluator_type="deterministic_cloze",
        evidence_dimensions=[MasteryDimension.RECALL],
        evidence_weight=1,
        assessment_confidence=1,
        produces_evidence=True,
    ),
    ActivityType.DICTATION: ActivityEvidencePolicy(
        activity_type=ActivityType.DICTATION,
        expected_response_type="text",
        evaluator_type="deterministic_dictation",
        evidence_dimensions=[MasteryDimension.LISTENING],
        evidence_weight=1,
        assessment_confidence=1,
        modality_requirements=["dictation_activity"],
        produces_evidence=True,
    ),
    ActivityType.RECALL: ActivityEvidencePolicy(
        activity_type=ActivityType.RECALL,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="RECALL has no trustworthy deterministic evaluator.",
    ),
    ActivityType.TRANSLATION: ActivityEvidencePolicy(
        activity_type=ActivityType.TRANSLATION,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="TRANSLATION has no trustworthy deterministic evaluator.",
    ),
    ActivityType.SENTENCE_BUILD: ActivityEvidencePolicy(
        activity_type=ActivityType.SENTENCE_BUILD,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="SENTENCE_BUILD has no trustworthy deterministic evaluator.",
    ),
    ActivityType.SPEAKING: ActivityEvidencePolicy(
        activity_type=ActivityType.SPEAKING,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="SPEAKING needs a speech evaluator before evidence can be produced.",
    ),
    ActivityType.SHADOWING: ActivityEvidencePolicy(
        activity_type=ActivityType.SHADOWING,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="SHADOWING needs speech/listening scoring before evidence can be produced.",
    ),
    ActivityType.ROLEPLAY: ActivityEvidencePolicy(
        activity_type=ActivityType.ROLEPLAY,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="ROLEPLAY has no trustworthy deterministic evaluator.",
    ),
    ActivityType.REVIEW: ActivityEvidencePolicy(
        activity_type=ActivityType.REVIEW,
        expected_response_type="none",
        produces_evidence=False,
        no_evidence_reason="REVIEW has no single deterministic evidence policy yet.",
    ),
}


ASSESSMENT_SCORE_FIELD_BY_DIMENSION = {
    MasteryDimension.RECOGNITION: "meaning_score",
    MasteryDimension.COMPREHENSION: "meaning_score",
    MasteryDimension.LISTENING: "meaning_score",
    MasteryDimension.RECALL: "meaning_score",
    MasteryDimension.PRODUCTION: "grammar_score",
    MasteryDimension.SPEAKING: "pronunciation_score",
}


def resolve_activity_policy(activity_type: ActivityType | str) -> ActivityEvidencePolicy:
    try:
        normalized = activity_type if isinstance(activity_type, ActivityType) else ActivityType(activity_type)
    except ValueError as exc:
        raise ActivityEvidencePolicyError(f"Unknown activity type: {activity_type}") from exc
    policy = POLICY_REGISTRY.get(normalized)
    if policy is None:
        raise ActivityEvidencePolicyError(f"No evidence policy registered for activity type: {normalized.value}")
    return policy


def evaluate_activity_attempt(policy: ActivityEvidencePolicy, activity: SessionActivity, attempt: Attempt) -> DeterministicAssessment:
    if activity.activity_type != policy.activity_type:
        raise ActivityEvidencePolicyError("Activity type does not match resolved policy")
    if not policy.produces_evidence:
        return DeterministicAssessment(
            activity_type=activity.activity_type,
            evaluator_type=policy.evaluator_type,
            status="no_evidence",
            reason=policy.no_evidence_reason or "Activity policy does not produce evidence.",
        )
    if policy.evaluator_type == "deterministic_mcq":
        return _evaluate_exact_option(policy, activity, attempt)
    if policy.evaluator_type in {"deterministic_cloze", "deterministic_dictation"}:
        return _evaluate_normalized_text(policy, activity, attempt)
    return DeterministicAssessment(
        activity_type=activity.activity_type,
        evaluator_type=policy.evaluator_type,
        status="no_evidence",
        reason="No evaluator implementation is available for this policy.",
    )


def derive_evidence(
    *,
    policy: ActivityEvidencePolicy,
    assessment: DeterministicAssessment,
    user_id: UUID,
    concept_id: UUID,
    attempt_id: UUID,
    assessment_id: UUID,
    activity_id: UUID,
    learning_object_id: UUID | None,
) -> list[Evidence]:
    if assessment.status != "assessed" or assessment.score is None:
        return []
    return [
        Evidence(
            user_id=user_id,
            concept_id=concept_id,
            attempt_id=attempt_id,
            assessment_id=assessment_id,
            activity_id=activity_id,
            learning_object_id=learning_object_id,
            dimension=dimension,
            score=assessment.score,
            weight=policy.evidence_weight,
            confidence=assessment.confidence if assessment.confidence is not None else policy.assessment_confidence,
            provenance=policy.evaluator_type or f"policy_{policy.activity_type.value}",
        )
        for dimension in policy.evidence_dimensions
    ]


def assessment_payload(
    *,
    assessment_id: UUID,
    attempt: Attempt,
    policy: ActivityEvidencePolicy,
    assessment: DeterministicAssessment,
    evidence: list[Evidence],
) -> dict:
    payload = {
        "id": str(assessment_id),
        "attempt_id": str(attempt.id),
        "assessor_type": "deterministic",
        "overall_score": assessment.score,
        "feedback": {
            "deterministic": True,
            "policy": policy.model_dump(mode="json"),
            "assessment": assessment.model_dump(mode="json"),
            "evidence": [item.model_dump(mode="json") for item in evidence],
        },
    }
    for item in evidence:
        score_field = ASSESSMENT_SCORE_FIELD_BY_DIMENSION[item.dimension]
        payload[score_field] = item.score
    return payload


def normalize_text_response(value: object) -> str:
    normalized = unicodedata.normalize("NFKC", str(value))
    collapsed = " ".join(normalized.strip().casefold().split())
    # Chinese and Japanese are written without spaces, so a space beside a Han/kana character or
    # CJK punctuation carries no meaning (AI transcripts insert them between phrases). Korean
    # (Hangul) and Latin text keep their spaces.
    return _SPACE_BESIDE_UNSPACED_SCRIPT.sub("", collapsed)


_UNSPACED_CHARS = "　-〿぀-ヿ㐀-䶿一-鿿豈-﫿＀-￯"
_SPACE_BESIDE_UNSPACED_SCRIPT = re.compile(f"(?<=[{_UNSPACED_CHARS}]) | (?=[{_UNSPACED_CHARS}])")


def _evaluate_exact_option(
    policy: ActivityEvidencePolicy,
    activity: SessionActivity,
    attempt: Attempt,
) -> DeterministicAssessment:
    expected = (activity.expected_response_payload or {}).get("correct_option")
    actual = attempt.response_payload.get("selected_option")
    if expected is None or actual is None:
        return DeterministicAssessment(
            activity_type=activity.activity_type,
            evaluator_type=policy.evaluator_type,
            status="no_evidence",
            reason="Missing trusted correct_option or submitted selected_option.",
        )
    correct = actual == expected
    return DeterministicAssessment(
        activity_type=activity.activity_type,
        evaluator_type=policy.evaluator_type,
        status="assessed",
        correct=correct,
        score=1.0 if correct else 0.0,
        confidence=policy.assessment_confidence,
        reason="Exact selected_option comparison against trusted activity data.",
    )


def _evaluate_normalized_text(
    policy: ActivityEvidencePolicy,
    activity: SessionActivity,
    attempt: Attempt,
) -> DeterministicAssessment:
    expected_key = "text" if activity.activity_type == ActivityType.DICTATION else "answer"
    actual_key = "text" if activity.activity_type in {ActivityType.CLOZE, ActivityType.DICTATION} else expected_key
    expected = (activity.expected_response_payload or {}).get(expected_key)
    actual = attempt.response_payload.get(actual_key)
    if actual is None and actual_key != expected_key:
        actual = attempt.response_payload.get(expected_key)
    if expected is None or actual is None:
        return DeterministicAssessment(
            activity_type=activity.activity_type,
            evaluator_type=policy.evaluator_type,
            status="no_evidence",
            reason=f"Missing trusted {expected_key} or submitted {actual_key}.",
        )
    correct = normalize_text_response(actual) == normalize_text_response(expected)
    return DeterministicAssessment(
        activity_type=activity.activity_type,
        evaluator_type=policy.evaluator_type,
        status="assessed",
        correct=correct,
        score=1.0 if correct else 0.0,
        confidence=policy.assessment_confidence,
        reason="Exact match after NFKC, whitespace, and case normalization.",
        metadata={"normalization": "NFKC + strip + casefold + whitespace collapse + no spaces beside Han/kana"},
    )

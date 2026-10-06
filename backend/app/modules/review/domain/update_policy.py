from typing import NamedTuple

from app.kernel.activity_types import ActivityType
from app.modules.learning.contracts import LearningSession
from app.modules.review.domain.models import (
    NoReviewUpdateReason,
    ReviewGrade,
    ReviewMode,
    ReviewUpdateContext,
    ReviewUpdateDecision,
    ReviewUpdateStatus,
)
from app.modules.assessment.contracts import SemanticAssessmentVerdict


DETERMINISTIC_REVIEW_ACTIVITIES = {
    ActivityType.MCQ: ReviewMode.CONCEPT_TO_MEANING,
    ActivityType.CLOZE: ReviewMode.MEANING_TO_CONCEPT,
    ActivityType.DICTATION: ReviewMode.AUDIO_TO_TEXT,
}

SEMANTIC_REVIEW_ACTIVITIES = {
    ActivityType.RECALL: ReviewMode.MEANING_TO_CONCEPT,
    ActivityType.TRANSLATION: ReviewMode.TEXT_TO_MEANING,
    ActivityType.SENTENCE_BUILD: ReviewMode.PRODUCTION_PROMPT,
}

EXPOSURE_ONLY_REVIEW_ACTIVITIES = {ActivityType.WATCH, ActivityType.NOTICE}


class ReviewUpdatePolicy:
    def decide(self, context: ReviewUpdateContext) -> ReviewUpdateDecision:
        activity = context.activity
        attempt = context.attempt
        assessment = context.assessment
        activity_id = activity.id
        attempt_id = attempt.id
        if attempt_id is None:
            raise ValueError("Review update policy requires persistent attempt identity")

        review_provenance = _trusted_review_provenance(context.learning_session)
        if review_provenance.is_review_origin and review_provenance.review_mode is None:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.INVALID_REVIEW_MODE,
                provenance=f"review_update_policy:{activity.activity_type.value}:invalid_review_provenance",
            )

        if activity.activity_type in EXPOSURE_ONLY_REVIEW_ACTIVITIES:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.EXPOSURE_ONLY,
                provenance=f"review_update_policy:{activity.activity_type.value}:exposure_only",
            )

        if context.assessment_status == "reused":
            return _no_update(
                context,
                reason=NoReviewUpdateReason.DUPLICATE_ASSESSMENT,
                provenance=f"review_update_policy:{activity.activity_type.value}:duplicate",
            )
        if context.assessment_status != "created":
            return _no_update(
                context,
                reason=NoReviewUpdateReason.NO_VALIDATED_OUTCOME,
                provenance=f"review_update_policy:{activity.activity_type.value}:no_validated_outcome",
            )
        if assessment is None:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.MISSING_ASSESSMENT,
                provenance=f"review_update_policy:{activity.activity_type.value}:missing_assessment",
            )

        if activity.activity_type in DETERMINISTIC_REVIEW_ACTIVITIES:
            return self._deterministic_decision(context, explicit_review_mode=review_provenance.review_mode)
        if activity.activity_type in SEMANTIC_REVIEW_ACTIVITIES:
            return self._semantic_decision(context, explicit_review_mode=review_provenance.review_mode)
        return _no_update(
            context,
            reason=NoReviewUpdateReason.UNSUPPORTED_ACTIVITY,
            provenance=f"review_update_policy:{activity.activity_type.value}:unsupported",
        )

    def _deterministic_decision(
        self,
        context: ReviewUpdateContext,
        *,
        explicit_review_mode: ReviewMode | None,
    ) -> ReviewUpdateDecision:
        activity = context.activity
        assessment = context.assessment
        review_mode = DETERMINISTIC_REVIEW_ACTIVITIES[activity.activity_type]
        if explicit_review_mode is not None:
            if explicit_review_mode != review_mode:
                return _no_update(
                    context,
                    reason=NoReviewUpdateReason.INVALID_REVIEW_MODE,
                    provenance=f"review_update_policy:{activity.activity_type.value}:inconsistent_review_provenance",
                )
            review_mode = explicit_review_mode
        if assessment is None or assessment.assessor_type != "deterministic":
            return _no_update(
                context,
                reason=NoReviewUpdateReason.INVALID_ASSESSMENT,
                provenance=f"review_update_policy:{activity.activity_type.value}:invalid_deterministic_assessment",
            )
        if not context.evidence:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.MISSING_EVIDENCE,
                provenance=f"review_update_policy:{activity.activity_type.value}:missing_evidence",
            )
        grade = _binary_score_to_grade(assessment.overall_score)
        if grade is None:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.INSUFFICIENT_MAPPING,
                provenance=f"review_update_policy:{activity.activity_type.value}:non_binary_score",
            )
        return _update(
            context,
            review_mode=review_mode,
            grade=grade,
            provenance=f"review_update_policy:{activity.activity_type.value}:{_mode_source(explicit_review_mode)}:deterministic_binary",
        )

    def _semantic_decision(
        self,
        context: ReviewUpdateContext,
        *,
        explicit_review_mode: ReviewMode | None,
    ) -> ReviewUpdateDecision:
        activity = context.activity
        assessment = context.assessment
        review_mode = SEMANTIC_REVIEW_ACTIVITIES[activity.activity_type]
        if explicit_review_mode is not None:
            if explicit_review_mode != review_mode:
                return _no_update(
                    context,
                    reason=NoReviewUpdateReason.INVALID_REVIEW_MODE,
                    provenance=f"review_update_policy:{activity.activity_type.value}:inconsistent_review_provenance",
                )
            review_mode = explicit_review_mode
        if assessment is None or assessment.assessor_type != "llm":
            return _no_update(
                context,
                reason=NoReviewUpdateReason.INVALID_ASSESSMENT,
                provenance=f"review_update_policy:{activity.activity_type.value}:invalid_semantic_assessment",
            )
        semantic = (assessment.feedback or {}).get("assessment") or {}
        evidence_policy = ((assessment.feedback or {}).get("policy") or {})
        verdict = semantic.get("metadata", {}).get("verdict")
        if verdict == SemanticAssessmentVerdict.UNCERTAIN.value:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.UNCERTAIN_SEMANTIC_ASSESSMENT,
                provenance=f"review_update_policy:{activity.activity_type.value}:uncertain_semantic",
            )
        if evidence_policy.get("semantic_evidence_status") != "accepted":
            reason = NoReviewUpdateReason.LOW_CONFIDENCE
            if evidence_policy.get("no_evidence_reason") != "low_confidence":
                reason = NoReviewUpdateReason.MISSING_EVIDENCE
            return _no_update(
                context,
                reason=reason,
                provenance=f"review_update_policy:{activity.activity_type.value}:semantic_evidence_not_accepted",
            )
        if not context.evidence:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.MISSING_EVIDENCE,
                provenance=f"review_update_policy:{activity.activity_type.value}:missing_semantic_evidence",
            )
        grade = _binary_score_to_grade(assessment.overall_score)
        if grade is None:
            return _no_update(
                context,
                reason=NoReviewUpdateReason.INSUFFICIENT_MAPPING,
                provenance=f"review_update_policy:{activity.activity_type.value}:semantic_score_needs_calibration",
            )
        return _update(
            context,
            review_mode=review_mode,
            grade=grade,
            provenance=f"review_update_policy:{activity.activity_type.value}:{_mode_source(explicit_review_mode)}:semantic_binary",
        )


def _binary_score_to_grade(score: float | None) -> ReviewGrade | None:
    if score == 1:
        return ReviewGrade.GOOD
    if score == 0:
        return ReviewGrade.AGAIN
    return None


class _ReviewProvenance(NamedTuple):
    is_review_origin: bool
    review_mode: ReviewMode | None


def _trusted_review_provenance(session: LearningSession | None) -> _ReviewProvenance:
    activity = getattr(session, "_review_activity", None)
    if activity is not None and getattr(activity, "review_origin", False):
        try:
            return _ReviewProvenance(is_review_origin=True, review_mode=ReviewMode(getattr(activity, "review_mode")))
        except (TypeError, ValueError):
            return _ReviewProvenance(is_review_origin=True, review_mode=None)
    if session is None:
        return _ReviewProvenance(is_review_origin=False, review_mode=None)
    goal = session.goal if isinstance(session.goal, dict) else {}
    is_review_origin = (session.type or "").casefold() == "review" or goal.get("origin") == "review"
    if not is_review_origin:
        return _ReviewProvenance(is_review_origin=False, review_mode=None)
    try:
        return _ReviewProvenance(is_review_origin=True, review_mode=ReviewMode(goal.get("review_mode")))
    except (TypeError, ValueError):
        return _ReviewProvenance(is_review_origin=True, review_mode=None)


def _mode_source(explicit_review_mode: ReviewMode | None) -> str:
    if explicit_review_mode is None:
        return "activity_type_fallback"
    return "explicit_review_provenance"


def _update(
    context: ReviewUpdateContext,
    *,
    review_mode: ReviewMode,
    grade: ReviewGrade,
    provenance: str,
) -> ReviewUpdateDecision:
    evidence = context.evidence[0]
    return ReviewUpdateDecision(
        status=ReviewUpdateStatus.UPDATE,
        user_id=context.current_user_id,
        concept_id=evidence.concept_id,
        activity_id=context.activity.id,
        attempt_id=context.attempt.id,
        assessment_id=context.assessment.id if context.assessment else None,
        learning_object_id=evidence.learning_object_id,
        review_mode=review_mode,
        grade=grade,
        provenance=provenance,
    )


def _no_update(
    context: ReviewUpdateContext,
    *,
    reason: NoReviewUpdateReason,
    provenance: str,
) -> ReviewUpdateDecision:
    return ReviewUpdateDecision(
        status=ReviewUpdateStatus.NO_UPDATE,
        user_id=context.current_user_id,
        concept_id=context.activity.concept_id,
        activity_id=context.activity.id,
        attempt_id=context.attempt.id,
        assessment_id=context.assessment.id if context.assessment else None,
        learning_object_id=context.activity.learning_object_id,
        provenance=provenance,
        reason=reason,
    )

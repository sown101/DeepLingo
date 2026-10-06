from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.planner import (
    EligibilityEvaluation,
    EligibilityReason,
    EligibilityReasonCode,
    EligibilityResult,
    EligibilityStatus,
    PlannerCandidate,
    PlannerContext,
    PlannerRequest,
)
from app.modules.assessment.contracts import resolve_activity_policy
from app.modules.learning.domain.candidate_generation import STRUCTURALLY_GENERATABLE_ACTIVITY_TYPES


class CandidateEligibilityError(ValueError):
    pass


class EligibilityEvaluator:
    def evaluate(
        self,
        *,
        candidate: PlannerCandidate,
        context: PlannerContext,
        request: PlannerRequest,
    ) -> EligibilityResult:
        _ = request
        reasons = [
            *_language_reasons(candidate, context),
            *_provenance_reasons(candidate),
            *_activity_reasons(candidate),
            *_context_reasons(context),
        ]
        eligible = not reasons
        return EligibilityResult(
            candidate_id=candidate.candidate_id,
            status=EligibilityStatus.ELIGIBLE if eligible else EligibilityStatus.REJECTED,
            eligible=eligible,
            reasons=reasons,
            candidate=candidate,
        )

    def filter(
        self,
        *,
        candidates: list[PlannerCandidate],
        context: PlannerContext,
        request: PlannerRequest,
    ) -> EligibilityEvaluation:
        results = [self.evaluate(candidate=candidate, context=context, request=request) for candidate in candidates]
        return EligibilityEvaluation(
            user_id=context.user_id,
            target_language_code=context.target_language_code,
            eligible_candidates=[result.candidate for result in results if result.eligible],
            rejected_candidates=[result for result in results if not result.eligible],
            results=results,
            metadata={
                "round": "5C",
                "eligibility": "evaluated",
                "candidate_count": len(candidates),
                "eligible_count": sum(1 for result in results if result.eligible),
                "rejected_count": sum(1 for result in results if not result.eligible),
                "session_type": request.constraints.session_type.value,
                "max_activities": request.constraints.max_activities,
                "time_budget_seconds": request.constraints.time_budget_seconds,
                "constraint_selection": "not_applied",
                "scoring": "not_implemented",
            },
        )


def _language_reasons(candidate: PlannerCandidate, context: PlannerContext) -> list[EligibilityReason]:
    reasons: list[EligibilityReason] = []
    target_language = _normalize_language(context.target_language_code)
    preference_language = _normalize_language(context.language_preference.language_code)
    candidate_language = _normalize_language(candidate.language_code)
    if not target_language or not preference_language:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_REQUIRED_CONTEXT,
                message="PlannerContext is missing trusted target language or language preference.",
            )
        )
    if target_language and preference_language and target_language != preference_language:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.TARGET_LANGUAGE_MISMATCH,
                message="Planner target language does not match the trusted language preference.",
            )
        )
    if candidate_language != target_language:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.WRONG_LANGUAGE,
                message="Candidate language does not match PlannerContext target language.",
            )
        )
    return reasons


def _provenance_reasons(candidate: PlannerCandidate) -> list[EligibilityReason]:
    reasons: list[EligibilityReason] = []
    learning_object = candidate.learning_object
    if candidate.learning_object_id != learning_object.id:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.INVALID_LEARNING_OBJECT,
                message="Candidate learning_object_id does not match embedded LearningObject id.",
            )
        )
    if candidate.concept_id != learning_object.concept_id:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_CONCEPT,
                message="Candidate concept_id does not match LearningObject concept_id.",
            )
        )
    if not str(learning_object.video_id) or not str(learning_object.transcript_segment_id):
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_SOURCE,
                message="LearningObject is missing source video or transcript segment provenance.",
            )
        )
    if not (learning_object.evidence_text or "").strip():
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.INVALID_LEARNING_OBJECT,
                message="LearningObject evidence_text is required.",
            )
        )
    if candidate.activity_type == ActivityType.DICTATION and (learning_object.start_ms is None or learning_object.end_ms is None):
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_SOURCE,
                message="Dictation candidate requires source segment timing.",
            )
        )
    return reasons


def _activity_reasons(candidate: PlannerCandidate) -> list[EligibilityReason]:
    reasons: list[EligibilityReason] = []
    if candidate.activity_type not in STRUCTURALLY_GENERATABLE_ACTIVITY_TYPES:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.UNSUPPORTED_ACTIVITY,
                message="Candidate activity has no structural candidate-generation rule.",
            )
        )
    try:
        policy = resolve_activity_policy(candidate.activity_type)
    except Exception as exc:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.UNSUPPORTED_ACTIVITY,
                message=str(exc),
            )
        )
        return reasons
    if not candidate.evidence_policies:
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_REQUIRED_CONTEXT,
                message="Candidate is missing resolved ActivityEvidencePolicy.",
            )
        )
        return reasons
    if any(item.activity_type != policy.activity_type for item in candidate.evidence_policies):
        reasons.append(
            EligibilityReason(
                code=EligibilityReasonCode.UNSUPPORTED_ACTIVITY,
                message="Candidate evidence policy does not match candidate activity type.",
            )
        )
    return reasons


def _context_reasons(context: PlannerContext) -> list[EligibilityReason]:
    if context.user_id != context.language_preference.user_id:
        return [
            EligibilityReason(
                code=EligibilityReasonCode.MISSING_REQUIRED_CONTEXT,
                message="PlannerContext language preference does not belong to the authenticated user.",
            )
        ]
    return []


def _normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()

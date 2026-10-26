from enum import Enum

from pydantic import BaseModel, Field

from app.modules.assessment.domain.models import AssessmentResult


class LearnerAssessmentStatus(str, Enum):
    ASSESSED = "assessed"
    UNASSESSED = "unassessed"


class LearnerAssessmentOutcome(str, Enum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    PARTIAL = "partial"
    UNCERTAIN = "uncertain"


class LearnerAssessmentFeedback(BaseModel):
    """Narrow learner-facing result; excludes assessment and adaptive internals."""

    status: LearnerAssessmentStatus
    outcome: LearnerAssessmentOutcome | None = None
    correct: bool | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    feedback_text: str | None = None


def learner_assessment_feedback(result: AssessmentResult) -> LearnerAssessmentFeedback:
    assessment = result.assessment
    if assessment is None or assessment.overall_score is None:
        return LearnerAssessmentFeedback(
            status=LearnerAssessmentStatus.UNASSESSED,
            outcome=LearnerAssessmentOutcome.UNCERTAIN,
            feedback_text="Unable to assess confidently — try again.",
        )

    correct = None
    internal_result = assessment.feedback.get("assessment") if assessment.feedback else None
    if isinstance(internal_result, dict) and isinstance(internal_result.get("correct"), bool):
        correct = internal_result["correct"]

    feedback = assessment.feedback or {}
    is_semantic = feedback.get("semantic") is True
    if is_semantic:
        policy = feedback.get("policy") if isinstance(feedback.get("policy"), dict) else {}
        evidence_status = policy.get("semantic_evidence_status")
        internal_confidence = internal_result.get("confidence") if isinstance(internal_result, dict) else None
        if evidence_status != "accepted" or (
            isinstance(internal_confidence, (int, float)) and internal_confidence < 0.7
        ):
            return LearnerAssessmentFeedback(
                status=LearnerAssessmentStatus.UNASSESSED,
                outcome=LearnerAssessmentOutcome.UNCERTAIN,
                feedback_text="Unable to assess confidently — try again.",
            )
        if assessment.overall_score not in {0, 1}:
            return LearnerAssessmentFeedback(
                status=LearnerAssessmentStatus.ASSESSED,
                outcome=LearnerAssessmentOutcome.PARTIAL,
                correct=False,
                score=assessment.overall_score,
                feedback_text="Partly correct.",
            )

    outcome = LearnerAssessmentOutcome.CORRECT if correct is True else LearnerAssessmentOutcome.INCORRECT

    return LearnerAssessmentFeedback(
        status=LearnerAssessmentStatus.ASSESSED,
        outcome=outcome,
        correct=correct,
        score=assessment.overall_score,
        feedback_text=(
            "Correct."
            if correct is True
            else "Not quite."
            if correct is False
            else "Response assessed."
        ),
    )

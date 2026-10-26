from enum import Enum

from pydantic import BaseModel, Field

from app.modules.assessment.domain.models import GradedAnswer


class LearnerAssessmentOutcome(str, Enum):
    CORRECT = "correct"
    INCORRECT = "incorrect"


class LearnerAssessmentFeedback(BaseModel):
    """Narrow learner-facing result of one answer; excludes grading and adaptive internals."""

    outcome: LearnerAssessmentOutcome
    correct: bool
    score: float = Field(ge=0, le=1)
    feedback_text: str


def learner_assessment_feedback(answer: GradedAnswer) -> LearnerAssessmentFeedback:
    correct = answer.outcome == LearnerAssessmentOutcome.CORRECT.value
    return LearnerAssessmentFeedback(
        outcome=LearnerAssessmentOutcome(answer.outcome),
        correct=correct,
        score=answer.score,
        feedback_text="Correct." if correct else "Not quite.",
    )

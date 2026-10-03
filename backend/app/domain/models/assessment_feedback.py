from enum import Enum

from pydantic import BaseModel, Field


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

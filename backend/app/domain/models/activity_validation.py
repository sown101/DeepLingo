from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.domain.models.activity_generation import GeneratedActivity


class ActivityValidationStatus(str, Enum):
    VALID = "valid"
    REJECTED = "rejected"


class ActivityValidationCheckStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    NOT_RUN = "not_run"


class ActivityValidationChecks(BaseModel):
    structure: ActivityValidationCheckStatus = ActivityValidationCheckStatus.NOT_RUN
    source_grounding: ActivityValidationCheckStatus = ActivityValidationCheckStatus.NOT_RUN
    semantic_correctness: ActivityValidationCheckStatus = ActivityValidationCheckStatus.NOT_RUN
    evidence_policy: ActivityValidationCheckStatus = ActivityValidationCheckStatus.NOT_RUN


class ActivityValidationRequest(BaseModel):
    generated_activity: GeneratedActivity


class ValidatedActivity(BaseModel):
    generated_activity: GeneratedActivity
    validation_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ActivityValidationResult(BaseModel):
    status: ActivityValidationStatus
    checks: ActivityValidationChecks
    reasons: list[str] = Field(default_factory=list)
    validated_activity: ValidatedActivity | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

from __future__ import annotations

from uuid import UUID


from app.modules.learning.domain.activity import GeneratedActivity
from app.modules.learning.domain.validation import (
    ActivityValidationCheckStatus,
    ActivityValidationChecks,
    ActivityValidationResult,
    ActivityValidationStatus,
    ValidatedActivity,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.domain.activity_builders import ActivityGenerationError
from app.modules.learning.application.generation import ActivityGenerationService
from app.modules.learning.domain.activity_checks import (
    ACTIVITY_VALIDATION_VERSION,
    validate_evidence_policy,
    validate_semantics,
    validate_source_grounding,
    validate_structure,
    validation_metadata,
)



class ActivityValidationError(ValueError):
    pass


class ActivityValidationService:
    def __init__(self, *, generation_service: ActivityGenerationService):
        self.generation_service = generation_service

    def validate(
        self,
        current_user: CurrentUser,
        session_activity_id: UUID,
        generated_activity: GeneratedActivity,
    ) -> ActivityValidationResult:
        try:
            request = self.generation_service.build_request(current_user, session_activity_id)
        except ActivityGenerationError as exc:
            raise ActivityValidationError(str(exc)) from exc

        reasons: list[str] = []
        checks = ActivityValidationChecks()

        checks.structure = _run_check(reasons, lambda: validate_structure(request, generated_activity, reasons))
        if checks.structure == ActivityValidationCheckStatus.PASSED:
            checks.source_grounding = _run_check(
                reasons,
                lambda: validate_source_grounding(request, generated_activity, reasons),
            )
        if checks.source_grounding == ActivityValidationCheckStatus.PASSED:
            checks.semantic_correctness = _run_check(
                reasons,
                lambda: validate_semantics(request, generated_activity, reasons),
            )
        if checks.semantic_correctness == ActivityValidationCheckStatus.PASSED:
            checks.evidence_policy = _run_check(
                reasons,
                lambda: validate_evidence_policy(request, generated_activity, reasons),
            )

        if all(
            value == ActivityValidationCheckStatus.PASSED
            for value in [
                checks.structure,
                checks.source_grounding,
                checks.semantic_correctness,
                checks.evidence_policy,
            ]
        ):
            return ActivityValidationResult(
                status=ActivityValidationStatus.VALID,
                checks=checks,
                validated_activity=ValidatedActivity(
                    generated_activity=generated_activity,
                    validation_version=ACTIVITY_VALIDATION_VERSION,
                    metadata={
                        "source_learning_object_id": str(request.learning_object_id),
                        "source_concept_id": str(request.concept_id),
                        "language_code": request.language_code,
                    },
                ),
                metadata=validation_metadata(request),
            )

        return ActivityValidationResult(
            status=ActivityValidationStatus.REJECTED,
            checks=checks,
            reasons=reasons,
            validated_activity=None,
            metadata=validation_metadata(request),
        )


def _run_check(reasons: list[str], validator) -> ActivityValidationCheckStatus:
    before = len(reasons)
    validator()
    return ActivityValidationCheckStatus.PASSED if len(reasons) == before else ActivityValidationCheckStatus.FAILED



from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.learning.contracts import ActivityType
from app.modules.review.domain.models import (
    ReviewActivityPlan,
    ReviewActivityPlanReason,
    ReviewActivityPlanStatus,
    ReviewContext,
    ReviewContextResolutionResult,
    ReviewContextResolutionStatus,
    ReviewMode,
    SelectedReviewCandidate,
)
from app.modules.assessment.contracts import resolve_activity_policy
from app.modules.review.application.context import (
    ReviewContextResolutionError,
    ReviewContextResolver,
)
from app.modules.review.domain.update_policy import (
    DETERMINISTIC_REVIEW_ACTIVITIES,
    SEMANTIC_REVIEW_ACTIVITIES,
)


REVIEW_ACTIVITY_MAPPING_POLICY_VERSION = "review-activity-mapping-v1"
SUPPORTED_GENERATION_ACTIVITY_TYPES = {
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.DICTATION,
    ActivityType.MCQ,
    ActivityType.CLOZE,
    ActivityType.TRANSLATION,
    ActivityType.SENTENCE_BUILD,
}


@dataclass(frozen=True)
class ReviewModeMapping:
    review_mode: ReviewMode
    activity_type: ActivityType | None
    required_context: tuple[str, ...]
    supported: bool
    reason: ReviewActivityPlanReason | None
    assessment_capability: str
    evidence_capability: str
    review_scheduling_compatible: bool
    rationale: str


REVIEW_ACTIVITY_MAPPING_POLICY: dict[ReviewMode, ReviewModeMapping] = {
    ReviewMode.CONCEPT_TO_MEANING: ReviewModeMapping(
        review_mode=ReviewMode.CONCEPT_TO_MEANING,
        activity_type=ActivityType.MCQ,
        required_context=("concept", "learning_object", "source_text"),
        supported=True,
        reason=None,
        assessment_capability="deterministic_mcq",
        evidence_capability="recognition",
        review_scheduling_compatible=True,
        rationale="MCQ is the current supported recognition activity and review update maps it to concept_to_meaning.",
    ),
    ReviewMode.MEANING_TO_CONCEPT: ReviewModeMapping(
        review_mode=ReviewMode.MEANING_TO_CONCEPT,
        activity_type=ActivityType.CLOZE,
        required_context=("concept", "learning_object", "source_text"),
        supported=True,
        reason=None,
        assessment_capability="deterministic_cloze",
        evidence_capability="recall",
        review_scheduling_compatible=True,
        rationale="CLOZE is the current supported recall-style activity and review update maps it to meaning_to_concept.",
    ),
    ReviewMode.AUDIO_TO_TEXT: ReviewModeMapping(
        review_mode=ReviewMode.AUDIO_TO_TEXT,
        activity_type=ActivityType.DICTATION,
        required_context=("concept", "learning_object", "source_text", "audio"),
        supported=True,
        reason=None,
        assessment_capability="deterministic_dictation",
        evidence_capability="listening",
        review_scheduling_compatible=True,
        rationale="DICTATION is the supported listening review activity when ReviewContext resolves trusted source audio.",
    ),
    ReviewMode.TEXT_TO_MEANING: ReviewModeMapping(
        review_mode=ReviewMode.TEXT_TO_MEANING,
        activity_type=ActivityType.TRANSLATION,
        required_context=("concept", "learning_object", "source_text", "meaning_context"),
        supported=True,
        reason=None,
        assessment_capability="semantic_translation",
        evidence_capability="semantic_comprehension",
        review_scheduling_compatible=True,
        rationale="TRANSLATION is the supported target-focused semantic activity for text_to_meaning.",
    ),
    ReviewMode.PRODUCTION_PROMPT: ReviewModeMapping(
        review_mode=ReviewMode.PRODUCTION_PROMPT,
        activity_type=ActivityType.SENTENCE_BUILD,
        required_context=("concept", "learning_object", "source_text", "production_context"),
        supported=True,
        reason=None,
        assessment_capability="semantic_sentence_build",
        evidence_capability="semantic_production",
        review_scheduling_compatible=True,
        rationale="SENTENCE_BUILD is the supported independent-production activity and review update maps it to production_prompt.",
    ),
    ReviewMode.SHADOWING_PROMPT: ReviewModeMapping(
        review_mode=ReviewMode.SHADOWING_PROMPT,
        activity_type=ActivityType.SHADOWING,
        required_context=("concept", "learning_object", "source_text", "audio"),
        supported=False,
        reason=ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE,
        assessment_capability="unsupported",
        evidence_capability="unsupported",
        review_scheduling_compatible=False,
        rationale="Shadowing review is not part of the current executable review-update policy.",
    ),
}


class ReviewActivityMappingError(ValueError):
    pass


class ReviewActivityMapper:
    def __init__(
        self,
        *,
        context_resolver: ReviewContextResolver,
    ):
        self.context_resolver = context_resolver

    def plan_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
    ) -> ReviewActivityPlan:
        try:
            context_result = self.context_resolver.resolve_for_identity(
                current_user,
                concept_id=concept_id,
                review_mode=review_mode,
            )
        except ReviewContextResolutionError as exc:
            raise ReviewActivityMappingError(str(exc)) from exc
        if context_result.selected_candidate is None:
            return _unresolved_plan(
                review_mode=review_mode,
                reason=ReviewActivityPlanReason.CONTEXT_UNRESOLVED,
                metadata={
                    "context_status": context_result.status.value,
                    "context_reason": context_result.reason.value if context_result.reason else None,
                },
            )
        return self.plan(current_user, context_result.selected_candidate, context_result)

    def plan(
        self,
        current_user: CurrentUser,
        selected: SelectedReviewCandidate,
        context_result: ReviewContextResolutionResult,
    ) -> ReviewActivityPlan:
        if not _candidate_belongs_to_user(current_user, selected):
            raise ReviewActivityMappingError("SelectedReviewCandidate not found for current user")
        selected_review_mode = _normalize_review_mode(selected.review_mode)
        if selected_review_mode is None:
            return _unsupported_plan(
                review_mode=ReviewMode.CONCEPT_TO_MEANING,
                mapping=None,
                reason=ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE,
                metadata={"candidate_review_mode": str(selected.review_mode)},
            )
        mapping = REVIEW_ACTIVITY_MAPPING_POLICY.get(selected_review_mode)
        if mapping is None:
            return _unresolved_plan(
                review_mode=selected_review_mode,
                reason=ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE,
            )
        if context_result.status != ReviewContextResolutionStatus.RESOLVED or context_result.context is None:
            return _unresolved_plan(
                review_mode=selected_review_mode,
                reason=ReviewActivityPlanReason.CONTEXT_UNRESOLVED,
                mapping=mapping,
                metadata={
                    "context_status": context_result.status.value,
                    "context_reason": context_result.reason.value if context_result.reason else None,
                },
            )

        context = context_result.context
        mismatch_reason = _context_mismatch(selected, context)
        if mismatch_reason is not None:
            return _unresolved_plan(
                review_mode=selected.review_mode,
                reason=mismatch_reason,
                mapping=mapping,
            )
        if not mapping.supported:
            return _unsupported_plan(
                review_mode=selected.review_mode,
                mapping=mapping,
                context=context,
                reason=mapping.reason or ReviewActivityPlanReason.UNSUPPORTED_REVIEW_MODE,
            )
        missing = _missing_required_context(mapping.required_context, context)
        if missing:
            return _unresolved_plan(
                review_mode=selected.review_mode,
                reason=_missing_reason(missing),
                mapping=mapping,
                context=context,
                metadata={"missing_context": missing},
            )
        if mapping.activity_type is None:
            return _unsupported_plan(
                review_mode=selected.review_mode,
                mapping=mapping,
                context=context,
                reason=ReviewActivityPlanReason.UNSUPPORTED_ACTIVITY_TYPE,
            )
        if mapping.activity_type not in SUPPORTED_GENERATION_ACTIVITY_TYPES:
            return _unsupported_plan(
                review_mode=selected.review_mode,
                mapping=mapping,
                context=context,
                reason=ReviewActivityPlanReason.UNSUPPORTED_GENERATION_CAPABILITY,
                metadata={"generation_capability_status": "unsupported"},
            )
        evidence_policy = resolve_activity_policy(mapping.activity_type)
        semantic_review_mode = SEMANTIC_REVIEW_ACTIVITIES.get(mapping.activity_type)
        if not evidence_policy.produces_evidence and semantic_review_mode is None:
            return _unsupported_plan(
                review_mode=selected.review_mode,
                mapping=mapping,
                context=context,
                reason=ReviewActivityPlanReason.UNSUPPORTED_EVIDENCE_CAPABILITY,
            )
        expected_review_mode = DETERMINISTIC_REVIEW_ACTIVITIES.get(mapping.activity_type) or semantic_review_mode
        if expected_review_mode != selected.review_mode:
            return _unsupported_plan(
                review_mode=selected.review_mode,
                mapping=mapping,
                context=context,
                reason=ReviewActivityPlanReason.UNSUPPORTED_ASSESSMENT_CAPABILITY,
                metadata={
                    "review_update_mode": expected_review_mode.value if expected_review_mode else None,
                },
            )

        return ReviewActivityPlan(
            status=ReviewActivityPlanStatus.SUPPORTED,
            review_mode=selected.review_mode,
            activity_type=mapping.activity_type,
            concept_id=context.concept_id,
            learning_object_id=context.learning_object_id,
            transcript_segment_id=context.transcript_segment_id,
            required_context=_required_context_status(mapping.required_context, context),
            reason=None,
            mapping_policy_version=REVIEW_ACTIVITY_MAPPING_POLICY_VERSION,
            generation_capability="supported",
            assessment_capability=mapping.assessment_capability,
            evidence_capability=mapping.evidence_capability,
            review_scheduling_compatible=mapping.review_scheduling_compatible,
            metadata={
                "rationale": mapping.rationale,
                "context_resolution_version": context.metadata.get("resolution_version"),
                "activity_generation": "not_performed",
                "persistence": "not_applied",
            },
        )


def _unresolved_plan(
    *,
    review_mode: ReviewMode,
    reason: ReviewActivityPlanReason,
    mapping: ReviewModeMapping | None = None,
    context: ReviewContext | None = None,
    metadata: dict | None = None,
) -> ReviewActivityPlan:
    return ReviewActivityPlan(
        status=ReviewActivityPlanStatus.UNRESOLVED,
        review_mode=review_mode,
        activity_type=mapping.activity_type if mapping else None,
        concept_id=context.concept_id if context else None,
        learning_object_id=context.learning_object_id if context else None,
        transcript_segment_id=context.transcript_segment_id if context else None,
        required_context=_required_context_status(mapping.required_context, context) if mapping else {},
        reason=reason,
        mapping_policy_version=REVIEW_ACTIVITY_MAPPING_POLICY_VERSION,
        generation_capability="not_checked",
        assessment_capability=mapping.assessment_capability if mapping else "not_checked",
        evidence_capability=mapping.evidence_capability if mapping else "not_checked",
        review_scheduling_compatible=False,
        metadata={
            "activity_generation": "not_performed",
            "persistence": "not_applied",
            **(metadata or {}),
        },
    )


def _unsupported_plan(
    *,
    review_mode: ReviewMode,
    reason: ReviewActivityPlanReason,
    mapping: ReviewModeMapping | None = None,
    context: ReviewContext | None = None,
    metadata: dict | None = None,
) -> ReviewActivityPlan:
    return ReviewActivityPlan(
        status=ReviewActivityPlanStatus.UNSUPPORTED,
        review_mode=review_mode,
        activity_type=mapping.activity_type if mapping else None,
        concept_id=context.concept_id if context else None,
        learning_object_id=context.learning_object_id if context else None,
        transcript_segment_id=context.transcript_segment_id if context else None,
        required_context=_required_context_status(mapping.required_context, context) if mapping else {},
        reason=reason,
        mapping_policy_version=REVIEW_ACTIVITY_MAPPING_POLICY_VERSION,
        generation_capability="unsupported",
        assessment_capability=mapping.assessment_capability if mapping else "unsupported",
        evidence_capability=mapping.evidence_capability if mapping else "unsupported",
        review_scheduling_compatible=False,
        metadata={
            "rationale": mapping.rationale if mapping else None,
            "activity_generation": "not_performed",
            "persistence": "not_applied",
            **(metadata or {}),
        },
    )


def _context_mismatch(selected: SelectedReviewCandidate, context: ReviewContext) -> ReviewActivityPlanReason | None:
    if context.concept_id != selected.concept_id:
        return ReviewActivityPlanReason.INCOMPATIBLE_CONTEXT
    if context.review_mode != selected.review_mode:
        return ReviewActivityPlanReason.INCOMPATIBLE_CONTEXT
    if context.learning_object_id is None or context.transcript_segment_id is None:
        return ReviewActivityPlanReason.INCOMPATIBLE_CONTEXT
    return None


def _missing_required_context(required: tuple[str, ...], context: ReviewContext) -> list[str]:
    missing: list[str] = []
    for item in required:
        if item == "concept" and context.concept_id is None:
            missing.append(item)
        elif item == "learning_object" and context.learning_object_id is None:
            missing.append(item)
        elif item == "source_text" and not _clean_text(context.source_text):
            missing.append(item)
        elif item == "translation" and not _clean_text(context.translation):
            missing.append(item)
        elif item == "audio" and (context.audio_context is None or not context.audio_context.is_available):
            missing.append(item)
        elif item == "meaning_context" and not _has_meaning_context(context):
            missing.append(item)
        elif item == "production_context" and not _has_production_context(context):
            missing.append(item)
    return missing


def _required_context_status(required: tuple[str, ...], context: ReviewContext | None) -> dict[str, bool]:
    if context is None:
        return {item: False for item in required}
    missing = set(_missing_required_context(required, context))
    return {item: item not in missing for item in required}


def _missing_reason(missing: list[str]) -> ReviewActivityPlanReason:
    if "audio" in missing:
        return ReviewActivityPlanReason.MISSING_AUDIO
    if "source_text" in missing:
        return ReviewActivityPlanReason.MISSING_SOURCE_TEXT
    if "translation" in missing:
        return ReviewActivityPlanReason.MISSING_TRANSLATION
    if "production_context" in missing:
        return ReviewActivityPlanReason.MISSING_PRODUCTION_CONTEXT
    return ReviewActivityPlanReason.MISSING_REQUIRED_CONTEXT


def _has_meaning_context(context: ReviewContext) -> bool:
    return any(
        _clean_text(value)
        for value in [
            context.translation,
            context.evidence_text,
            context.previous_context,
            context.next_context,
        ]
    )


def _has_production_context(context: ReviewContext) -> bool:
    return bool(_clean_text(context.source_text) and _clean_text(context.evidence_text))


def _candidate_belongs_to_user(current_user: CurrentUser, selected: SelectedReviewCandidate) -> bool:
    return selected.candidate_id.startswith(f"{current_user.id}:")


def _normalize_review_mode(value: ReviewMode | str) -> ReviewMode | None:
    if isinstance(value, ReviewMode):
        return value
    try:
        return ReviewMode(str(value))
    except ValueError:
        return None


def _clean_text(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.strip().split())
    return text or None

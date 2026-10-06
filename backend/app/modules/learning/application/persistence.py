from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.modules.learning.domain.activity import (
    ActivityGenerationRequest,
    GeneratedActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.modules.learning.domain.persistence import (
    ActivityPersistenceResult,
    ActivityPersistenceStatus,
    PersistActivityRequest,
    PersistedActivity,
)
from app.modules.learning.domain.validation import ValidatedActivity
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import SessionActivity
from app.modules.learner.contracts import MasteryDimension
from app.modules.learning.domain.activity_builders import ActivityGenerationError
from app.modules.learning.application.generation import ActivityGenerationService
from app.modules.learning.domain.activity_checks import ACTIVITY_VALIDATION_VERSION
from app.modules.learning.application.ports import ActivityMaterializationPort
from app.modules.learning.application.execution import (
    ActivityExecutionError,
    validate_materialized_execution,
)


ACTIVITY_PERSISTENCE_VERSION = "5g5-validated-activity-persistence"
MATERIALIZED_ACTIVITY_STATUS = "active"
logger = logging.getLogger(__name__)


class ActivityPersistenceError(ValueError):
    pass


class ActivityPersistenceService:
    def __init__(
        self,
        *,
        generation_service: ActivityGenerationService,
        activities: ActivityMaterializationPort,
    ):
        self.generation_service = generation_service
        self.activities = activities

    def persist(
        self,
        current_user: CurrentUser,
        session_activity_id: UUID,
        request: PersistActivityRequest,
    ) -> ActivityPersistenceResult:
        validated_activity = request.validated_activity
        try:
            trusted_request = self.generation_service.build_request(current_user, session_activity_id)
        except ActivityGenerationError as exc:
            raise ActivityPersistenceError(str(exc)) from exc

        _verify_validated_activity(trusted_request, validated_activity)
        prompt_payload, expected_response_payload = _storage_payload(validated_activity)
        existing = trusted_request.context.session_activity

        if _has_materialized_payload(existing):
            validate_canonical_materialization(existing, trusted_request)
            logger.info("activity_materialization_cache_hit activity_id=%s", existing.id)
            return _result(
                status=ActivityPersistenceStatus.REUSED, activity=existing,
                prompt_payload=existing.prompt_payload,
                expected_response_payload=existing.expected_response_payload,
                identity=_canonical_identity(existing),
            )

        if existing.status not in {"planned", MATERIALIZED_ACTIVITY_STATUS}:
            raise ActivityPersistenceError("SessionActivity state does not allow payload materialization")

        updated, installed = self.activities.materialize_if_absent(
            user_id=current_user.id,
            activity_id=existing.id,
            prompt_payload=prompt_payload,
            expected_response_payload=expected_response_payload,
        )
        if updated is None:
            raise ActivityPersistenceError("SessionActivity persistence failed")
        validate_canonical_materialization(updated, trusted_request)
        logger.info("activity_materialization_cas_%s activity_id=%s", "won" if installed else "lost", updated.id)

        return _result(
            status=ActivityPersistenceStatus.PERSISTED if installed else ActivityPersistenceStatus.REUSED,
            activity=updated,
            prompt_payload=updated.prompt_payload,
            expected_response_payload=updated.expected_response_payload,
            identity=_canonical_identity(updated),
        )


def _verify_validated_activity(
    request: ActivityGenerationRequest,
    validated_activity: ValidatedActivity,
) -> None:
    if validated_activity.validation_version != ACTIVITY_VALIDATION_VERSION:
        raise ActivityPersistenceError("ValidatedActivity version is not supported")
    generated = validated_activity.generated_activity
    session_activity = request.context.session_activity
    if generated.session_activity_id != request.session_activity_id:
        raise ActivityPersistenceError("ValidatedActivity session_activity_id does not match trusted SessionActivity")
    if generated.activity_type != session_activity.activity_type:
        raise ActivityPersistenceError("ValidatedActivity activity_type does not match trusted SessionActivity")
    if request.learning_object_id != session_activity.learning_object_id:
        raise ActivityPersistenceError("Trusted LearningObject chain does not match SessionActivity")
    if request.concept_id != session_activity.concept_id:
        raise ActivityPersistenceError("Trusted Concept chain does not match SessionActivity")
    _verify_source_chain(request, generated)
    _verify_expected_response_policy(request, generated)


def _verify_source_chain(request: ActivityGenerationRequest, generated: GeneratedActivity) -> None:
    provenance = generated.provenance or {}
    segment = request.context.transcript_segment
    if segment is None:
        raise ActivityPersistenceError("Trusted TranscriptSegment is required for activity persistence")
    expected = {
        "source_learning_object_id": str(request.learning_object_id),
        "source_concept_id": str(request.concept_id),
        "source_transcript_segment_id": str(segment.id),
    }
    for key, value in expected.items():
        if value is not None and provenance.get(key) != value:
            raise ActivityPersistenceError(f"ValidatedActivity {key} does not match trusted source chain")
    source = generated.prompt_payload.get("source")
    if isinstance(source, dict):
        if source.get("learning_object_id") and source.get("learning_object_id") != str(request.learning_object_id):
            raise ActivityPersistenceError("ValidatedActivity source learning_object_id mismatch")
        if source.get("concept_id") and source.get("concept_id") != str(request.concept_id):
            raise ActivityPersistenceError("ValidatedActivity source concept_id mismatch")
        if source.get("transcript_segment_id") and source.get("transcript_segment_id") != str(segment.id):
            raise ActivityPersistenceError("ValidatedActivity source transcript_segment_id mismatch")
    if _normalize_language(provenance.get("language_code") or request.language_code) != _normalize_language(request.language_code):
        raise ActivityPersistenceError("ValidatedActivity language does not match trusted session language")


def _verify_expected_response_policy(request: ActivityGenerationRequest, generated: GeneratedActivity) -> None:
    policy = request.capability.evidence_policy
    expected = generated.expected_response_payload
    if generated.activity_type in {ActivityType.WATCH, ActivityType.NOTICE}:
        if policy.produces_evidence or expected is not None:
            raise ActivityPersistenceError("No-evidence activity cannot persist an expected response")
        return
    if generated.activity_type == ActivityType.DICTATION:
        if policy.expected_response_type != "text" or policy.evidence_dimensions != [MasteryDimension.LISTENING]:
            raise ActivityPersistenceError("DICTATION evidence policy mismatch")
        if not expected or expected.get("text") != request.context.transcript_segment.text:
            raise ActivityPersistenceError("DICTATION expected response is not trusted transcript text")
        return
    if generated.activity_type == ActivityType.MCQ:
        if policy.expected_response_type != "selected_option" or policy.evidence_dimensions != [MasteryDimension.RECOGNITION]:
            raise ActivityPersistenceError("MCQ evidence policy mismatch")
        if not expected or not isinstance(expected.get("correct_option"), int):
            raise ActivityPersistenceError("MCQ missing validated correct_option")
        return
    if generated.activity_type == ActivityType.CLOZE:
        if policy.expected_response_type != "answer" or policy.evidence_dimensions != [MasteryDimension.RECALL]:
            raise ActivityPersistenceError("CLOZE evidence policy mismatch")
        if not expected or not expected.get("answer"):
            raise ActivityPersistenceError("CLOZE missing validated expected answer")
        return
    if generated.activity_type == ActivityType.TRANSLATION:
        if policy.produces_evidence or policy.expected_response_type != "none":
            raise ActivityPersistenceError("TRANSLATION generation evidence policy mismatch")
        try:
            target = TranslationSemanticTarget.model_validate((expected or {}).get("semantic_target"))
        except ValidationError as exc:
            raise ActivityPersistenceError("TRANSLATION missing validated semantic target") from exc
        segment = request.context.transcript_segment
        if (
            target.concept_id != request.concept_id
            or target.learning_object_id != request.learning_object_id
            or segment is None
            or target.transcript_segment_id != segment.id
            or target.concept_sense_key != request.context.concept.sense_key
            or _normalize_language(target.response_language)
            != _normalize_language(request.context.support_language_code)
        ):
            raise ActivityPersistenceError("TRANSLATION semantic target does not match trusted source chain")
        return
    if generated.activity_type == ActivityType.SENTENCE_BUILD:
        if policy.produces_evidence or policy.expected_response_type != "none":
            raise ActivityPersistenceError("SENTENCE_BUILD generation evidence policy mismatch")
        try:
            target = ProductionSemanticTarget.model_validate((expected or {}).get("semantic_target"))
        except ValidationError as exc:
            raise ActivityPersistenceError("SENTENCE_BUILD missing validated semantic target") from exc
        segment = request.context.transcript_segment
        if (
            target.concept_id != request.concept_id
            or target.learning_object_id != request.learning_object_id
            or segment is None
            or target.transcript_segment_id != segment.id
            or target.concept_sense_key != request.context.concept.sense_key
            or _normalize_text(target.canonical_target_expression)
            != _normalize_text(request.context.concept.canonical_text)
            or _normalize_text(target.occurrence_text)
            != _normalize_text(request.context.learning_object.evidence_text)
            or _normalize_text(target.source_occurrence) != _normalize_text(segment.text)
            or _normalize_language(target.learning_language) != _normalize_language(request.language_code)
            or _normalize_language(target.support_language)
            != _normalize_language(request.context.support_language_code)
        ):
            raise ActivityPersistenceError("SENTENCE_BUILD semantic target does not match trusted source chain")
        return
    raise ActivityPersistenceError("Unsupported activity type for persistence")


def _storage_payload(validated_activity: ValidatedActivity) -> tuple[dict[str, Any], dict[str, Any] | None]:
    generated = validated_activity.generated_activity
    prompt_payload = deepcopy(generated.prompt_payload)
    prompt_payload["_materialization"] = {
        "persistence_version": ACTIVITY_PERSISTENCE_VERSION,
        "validation_version": validated_activity.validation_version,
        "generation_strategy": generated.generation_strategy.value,
        "generation_version": generated.generation_version,
        "provenance": generated.provenance,
    }
    return prompt_payload, deepcopy(generated.expected_response_payload)


def _has_materialized_payload(activity: SessionActivity) -> bool:
    return bool(activity.prompt_payload) or activity.expected_response_payload is not None


def validate_canonical_materialization(activity: SessionActivity, request: ActivityGenerationRequest) -> None:
    original = request.context.session_activity
    identity_fields = ("id", "session_id", "activity_type", "learning_object_id", "concept_id", "position",
                       "review_origin", "review_mode", "review_state_id", "source_review_state_version",
                       "review_provenance_version")
    if any(getattr(activity, field) != getattr(original, field) for field in identity_fields):
        raise ActivityPersistenceError("Canonical activity identity mismatch")
    try:
        validate_materialized_execution(activity, request)
        materialization = activity.prompt_payload["_materialization"]
        if any(not isinstance(materialization.get(key), str) or not materialization[key]
               for key in ("generation_version", "validation_version", "persistence_version")):
            raise ActivityPersistenceError("Canonical materialization versions are missing")
        canonical = GeneratedActivity(
            session_activity_id=activity.id, activity_type=activity.activity_type,
            prompt_payload=activity.prompt_payload, expected_response_payload=activity.expected_response_payload,
            provenance=materialization["provenance"], generation_version=materialization["generation_version"],
            generation_strategy=materialization["generation_strategy"], status="generated",
        )
        _verify_source_chain(request, canonical)
        _verify_expected_response_policy(request, canonical)
    except (ActivityExecutionError, ValidationError, KeyError, TypeError) as exc:
        raise ActivityPersistenceError("Canonical activity is not usable") from exc


def _canonical_identity(activity: SessionActivity) -> str:
    marker = activity.prompt_payload["_materialization"]
    return ":".join([str(activity.id), marker["generation_version"],
                     marker["validation_version"], marker["persistence_version"]])


def _result(
    *,
    status: ActivityPersistenceStatus,
    activity: SessionActivity,
    prompt_payload: dict[str, Any],
    expected_response_payload: dict[str, Any] | None,
    identity: str,
) -> ActivityPersistenceResult:
    return ActivityPersistenceResult(
        status=status,
        session_activity_id=activity.id,
        activity_type=activity.activity_type,
        persisted_activity=PersistedActivity(
            session_activity_id=activity.id,
            activity_type=activity.activity_type,
            prompt_payload=prompt_payload,
            expected_response_payload=expected_response_payload,
            status=activity.status,
            session_activity=activity,
            persistence_identity=identity,
        ),
        metadata=_metadata(identity, persisted=True, concurrency_safe=True),
    )


def _metadata(identity: str, *, persisted: bool, concurrency_safe: bool) -> dict[str, Any]:
    return {
        "round": "5G-5",
        "persistence_version": ACTIVITY_PERSISTENCE_VERSION,
        "persistence_identity": identity,
        "persisted": persisted,
        "idempotency": "session_activity_id_first_valid_payload_wins",
        "db_atomicity": "conditional_update_and_canonical_read",
        "concurrency_safe": concurrency_safe,
        "technical_debt": [],
    }


def _normalize_language(value: object) -> str:
    return str(value or "").strip().casefold()


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())

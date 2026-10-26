from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.modules.learning.application.views import (
    ActivityExecution,
    ActivityExecutionResult,
    ClozeExecution,
    DictationExecution,
    MCQContext,
    MCQExecution,
    NoticeExecution,
    SentenceBuildExecution,
    TranslationExecution,
    WatchExecution,
)
from app.modules.learning.domain.activity import ProductionSemanticTarget, TranslationSemanticTarget
from app.modules.learning.domain.audio import audio_context_execution_payload
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.learning.domain.activity_builders import ActivityGenerationError
from app.modules.learning.application.activity_context import ActivityContextService, GroundingChain


ACTIVITY_EXECUTION_VERSION = "5g6-activity-execution"
MATERIALIZED_ACTIVITY_STATUS = "active"
# A25: a question closed before it was answered (a skipped Quick review item) takes no answer.
CLOSED_ACTIVITY_STATUSES = frozenset({"skipped", "completed"})


def takes_no_answer(activity: SessionActivity) -> bool:
    """A question that takes no new answer and no new grading: closed (A25), or an example practice
    question stored under the retired policy v1 with the meaning text as its key (A24), which would
    grade every real answer, an option index, as wrong. Such a question is treated as closed."""
    if activity.status in CLOSED_ACTIVITY_STATUSES:
        return True
    key = (activity.expected_response_payload or {}).get("correct_option")
    return activity.example_sentence_id is not None and (not isinstance(key, int) or isinstance(key, bool))
EXECUTABLE_ACTIVITY_TYPES = {
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.DICTATION,
    ActivityType.MCQ,
    ActivityType.CLOZE,
    ActivityType.TRANSLATION,
    ActivityType.SENTENCE_BUILD,
}


class ActivityExecutionError(ValueError):
    pass


class ActivityClosedError(ActivityExecutionError):
    """A25: the owned activity was closed (e.g. a skipped Quick review question) and takes no new answer."""

    def __init__(self, activity_type: ActivityType):
        super().__init__("activity_closed")
        self.activity_type = activity_type


class ExecutionDeliveryService:
    """Delivers a stored activity after checking it against its trusted context; never generates."""

    def __init__(self, *, context: ActivityContextService):
        self.context = context

    def get_execution(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityExecutionResult:
        try:
            owned, session = self.context.authorized_activity(current_user, session_activity_id)
        except ActivityGenerationError as exc:
            raise ActivityExecutionError(str(exc)) from exc
        return self._deliver(current_user, owned, session)

    def get_listed_execution(self, current_user: CurrentUser, activity: SessionActivity,
                             session: LearningSession, *, chain: GroundingChain | None = None) -> ActivityExecutionResult:
        """`activity` as just listed from `session`, which the caller read for `current_user` (Quick review's
        next): ownership is not read again. A question grounded in a video is read again (A25) unless
        `chain` holds it and its source rows from the same snapshot as the listing."""
        if activity.session_id != session.id or session.user_id != current_user.id:
            raise ActivityExecutionError("SessionActivity does not belong to the authenticated user")
        return self._deliver(current_user, activity, session, chain)

    def _deliver(self, current_user: CurrentUser, owned: SessionActivity,
                 session: LearningSession, chain: GroundingChain | None = None) -> ActivityExecutionResult:
        if takes_no_answer(owned):
            raise ActivityClosedError(owned.activity_type)
        if owned.example_sentence_id is not None:
            return self._example_execution(owned)
        if owned.learning_object_id is None:
            return self._meaning_execution(owned)
        try:
            request = self.context.build_request(current_user, owned.id, session=session, for_delivery=True,
                                                 chain=chain)
        except ActivityGenerationError as exc:
            raise ActivityExecutionError(str(exc)) from exc

        activity = request.context.session_activity
        if takes_no_answer(activity):
            # A25: closed (e.g. skipped) between the check above and this second read.
            raise ActivityClosedError(activity.activity_type)
        if activity.activity_type not in EXECUTABLE_ACTIVITY_TYPES:
            raise ActivityExecutionError("unsupported_activity_type")
        execution = validate_materialized_execution(activity, request)
        return ActivityExecutionResult(
            status="ready",
            activity=ActivityExecution(
                session_activity_id=activity.id,
                activity_type=activity.activity_type,
                learning_object_id=activity.learning_object_id,
                language_code=request.language_code,
                execution=execution,
            ),
            metadata={
                "round": "5G-6",
                "execution_version": ACTIVITY_EXECUTION_VERSION,
                "read_only": True,
            },
        )


    def _meaning_execution(self, activity: SessionActivity) -> ActivityExecutionResult:
        """M1 S7d: a stored Quick review "choose the meaning" question: the word alone, no sentence."""
        payload = activity.prompt_payload or {}
        provenance = (payload.get("_materialization") or {}).get("provenance")
        if (activity.activity_type != ActivityType.MCQ or not _is_materialized(activity)
                or payload.get("activity_kind") != ActivityType.MCQ.value or not isinstance(provenance, dict)
                or provenance.get("question_form") != "meaning"
                or provenance.get("source_concept_id") != str(activity.concept_id)
                or provenance.get("source_example_sentence_id") or provenance.get("source_learning_object_id")):
            raise ActivityExecutionError("malformed_persisted_payload")
        return ActivityExecutionResult(
            status="ready",
            activity=ActivityExecution(
                session_activity_id=activity.id,
                activity_type=activity.activity_type,
                learning_object_id=None,
                language_code=str(provenance.get("language_code") or ""),
                execution=_mcq_execution(payload),
            ),
            metadata={"round": "m1-s7d-meaning", "execution_version": ACTIVITY_EXECUTION_VERSION,
                      "read_only": True},
        )

    def _example_execution(self, activity: SessionActivity) -> ActivityExecutionResult:
        """ADR-020 section 7: a stored, deterministic meaning choice on an ExampleSentence."""
        if activity.activity_type != ActivityType.MCQ or activity.learning_object_id is not None:
            raise ActivityExecutionError("inconsistent_persisted_activity_type")
        payload = activity.prompt_payload or {}
        provenance = (payload.get("_materialization") or {}).get("provenance")
        if (not _is_materialized(activity) or payload.get("activity_kind") != ActivityType.MCQ.value
                or not isinstance(provenance, dict)
                or provenance.get("source_example_sentence_id") != str(activity.example_sentence_id)
                or provenance.get("source_concept_id") != str(activity.concept_id)):
            raise ActivityExecutionError("malformed_persisted_payload")
        return ActivityExecutionResult(
            status="ready",
            activity=ActivityExecution(
                session_activity_id=activity.id,
                activity_type=activity.activity_type,
                learning_object_id=None,
                language_code=str(provenance.get("language_code") or ""),
                execution=_mcq_execution(payload),
            ),
            metadata={"round": "adr020-example-practice", "execution_version": ACTIVITY_EXECUTION_VERSION,
                      "read_only": True},
        )


def validate_materialized_execution(activity: SessionActivity, request):
    """Validate a canonical row without generating or writing anything."""
    if not _is_materialized(activity):
        raise ActivityExecutionError("activity_not_materialized")
    _verify_payload_integrity(activity, request)
    return _execution_payload(activity, request.language_code)


def _is_materialized(activity: SessionActivity) -> bool:
    return activity.status == MATERIALIZED_ACTIVITY_STATUS and bool(activity.prompt_payload)


def _verify_payload_integrity(activity: SessionActivity, request) -> None:
    payload = activity.prompt_payload or {}
    activity_kind = payload.get("activity_kind")
    if activity_kind != activity.activity_type.value:
        raise ActivityExecutionError("inconsistent_persisted_activity_type")
    materialization = payload.get("_materialization")
    if not isinstance(materialization, dict):
        raise ActivityExecutionError("malformed_persisted_payload")
    provenance = materialization.get("provenance")
    if not isinstance(provenance, dict):
        raise ActivityExecutionError("malformed_persisted_payload")
    expected = {
        "source_learning_object_id": str(request.learning_object_id),
        "source_concept_id": str(request.concept_id),
        "source_transcript_segment_id": str(request.context.transcript_segment.id)
        if request.context.transcript_segment
        else None,
    }
    for key, value in expected.items():
        if value is not None and provenance.get(key) != value:
            raise ActivityExecutionError("persisted_source_chain_mismatch")
    if _normalize_language(provenance.get("language_code") or request.language_code) != _normalize_language(
        request.language_code
    ):
        raise ActivityExecutionError("persisted_language_mismatch")
    if activity.activity_type == ActivityType.DICTATION:
        _verify_dictation_audio(payload, request)
    if activity.activity_type == ActivityType.TRANSLATION:
        _verify_translation_payload(activity, request)
    if activity.activity_type == ActivityType.SENTENCE_BUILD:
        _verify_sentence_build_payload(activity, request)


def _execution_payload(activity: SessionActivity, language_code: str):
    payload = activity.prompt_payload
    if activity.activity_type == ActivityType.WATCH:
        return _watch_execution(payload)
    if activity.activity_type == ActivityType.NOTICE:
        return _notice_execution(payload)
    if activity.activity_type == ActivityType.DICTATION:
        return _dictation_execution(payload)
    if activity.activity_type == ActivityType.MCQ:
        return _mcq_execution(payload)
    if activity.activity_type == ActivityType.CLOZE:
        return _cloze_execution(payload)
    if activity.activity_type == ActivityType.TRANSLATION:
        return _translation_execution(payload)
    if activity.activity_type == ActivityType.SENTENCE_BUILD:
        return _sentence_build_execution(payload)
    raise ActivityExecutionError("unsupported_activity_type")


def _watch_execution(payload: dict[str, Any]) -> WatchExecution:
    source = _required_source(payload)
    return WatchExecution(
        video_id=source["video_id"],
        transcript_segment_id=source["transcript_segment_id"],
        start_ms=_required_int(source, "start_ms"),
        end_ms=_required_int(source, "end_ms"),
        transcript_text=_required_text(source, "transcript_text"),
    )


def _notice_execution(payload: dict[str, Any]) -> NoticeExecution:
    source = _required_source(payload)
    concept = payload.get("concept")
    if not isinstance(concept, dict):
        raise ActivityExecutionError("malformed_persisted_payload")
    display = {
        key: str(concept[key])
        for key in ["canonical_text", "normalized_text", "type"]
        if concept.get(key) is not None
    }
    return NoticeExecution(
        evidence_text=_required_text(source, "evidence_text"),
        previous_context=source.get("previous_context"),
        next_context=source.get("next_context"),
        concept_display=display,
    )


def _dictation_execution(payload: dict[str, Any]) -> DictationExecution:
    source = _required_source(payload)
    audio = payload.get("audio") if isinstance(payload.get("audio"), dict) else {}
    if audio.get("availability") != "available":
        raise ActivityExecutionError("dictation_audio_unavailable")
    return DictationExecution(
        audio=audio_context_execution_payload(audio),
        start_ms=_required_int(source, "start_ms"),
        end_ms=_required_int(source, "end_ms"),
    )


def _verify_dictation_audio(payload: dict[str, Any], request) -> None:
    audio_context = request.context.audio_context
    if audio_context is None or not audio_context.is_available:
        raise ActivityExecutionError("trusted_audio_context_unavailable")
    audio = payload.get("audio") if isinstance(payload.get("audio"), dict) else {}
    expected = {
        "kind": audio_context.kind.value,
        "provider": audio_context.provider,
        "video_id": str(audio_context.video_id),
        "external_video_id": audio_context.external_video_id,
        "transcript_segment_id": str(audio_context.transcript_segment_id),
        "start_ms": audio_context.start_ms,
        "end_ms": audio_context.end_ms,
        "availability": audio_context.availability.value,
        "provenance_version": audio_context.provenance_version,
    }
    for key, value in expected.items():
        if audio.get(key) != value:
            raise ActivityExecutionError("persisted_audio_context_mismatch")


def _mcq_execution(payload: dict[str, Any]) -> MCQExecution:
    question = _required_text(payload, "question")
    options = payload.get("options")
    if not isinstance(options, list) or len(options) != 4:
        raise ActivityExecutionError("malformed_persisted_payload")
    safe_options = [str(option) for option in options]
    if any(not option.strip() for option in safe_options):
        raise ActivityExecutionError("malformed_persisted_payload")
    context = payload.get("context")
    try:
        parsed = MCQContext.model_validate(context) if isinstance(context, dict) else None
    except ValidationError:
        parsed = None  # a bad context only hides "Xem ngữ cảnh"; the question still works
    return MCQExecution(question=question, options=safe_options, context=parsed)


def _cloze_execution(payload: dict[str, Any]) -> ClozeExecution:
    return ClozeExecution(cloze_text=_required_text(payload, "cloze_text"))


def _translation_execution(payload: dict[str, Any]) -> TranslationExecution:
    return TranslationExecution(
        instruction=_required_text(payload, "instruction"),
        source_text=_required_text(payload, "source_text"),
        target_text=_required_text(payload, "target_text"),
        response_language=_required_text(payload, "response_language"),
    )


def _sentence_build_execution(payload: dict[str, Any]) -> SentenceBuildExecution:
    return SentenceBuildExecution(
        instruction=_required_text(payload, "instruction"),
        target_expression=_required_text(payload, "target_expression"),
        meaning_hint=_required_text(payload, "meaning_hint"),
        response_language=_required_text(payload, "response_language"),
    )


def _verify_translation_payload(activity: SessionActivity, request) -> None:
    try:
        target = TranslationSemanticTarget.model_validate(
            (activity.expected_response_payload or {}).get("semantic_target")
        )
    except ValidationError as exc:
        raise ActivityExecutionError("malformed_persisted_payload") from exc
    payload = activity.prompt_payload or {}
    segment = request.context.transcript_segment
    if (
        target.concept_id != request.concept_id
        or target.learning_object_id != request.learning_object_id
        or segment is None
        or target.transcript_segment_id != segment.id
        or target.concept_sense_key != request.context.concept.sense_key
        or _normalize_text(target.concept_text) != _normalize_text(request.context.concept.canonical_text)
        or _normalize_text(target.target_text) != _normalize_text(request.context.learning_object.evidence_text)
        or _normalize_language(target.source_language) != _normalize_language(request.language_code)
        or _normalize_language(target.response_language)
        != _normalize_language(request.context.support_language_code)
    ):
        raise ActivityExecutionError("persisted_source_chain_mismatch")
    if (
        _normalize_text(payload.get("source_text")) != _normalize_text(segment.text)
        or _normalize_text(payload.get("target_text")) != _normalize_text(target.target_text)
        or _normalize_language(payload.get("response_language"))
        != _normalize_language(target.response_language)
    ):
        raise ActivityExecutionError("persisted_translation_authority_mismatch")


def _verify_sentence_build_payload(activity: SessionActivity, request) -> None:
    try:
        target = ProductionSemanticTarget.model_validate(
            (activity.expected_response_payload or {}).get("semantic_target")
        )
    except ValidationError as exc:
        raise ActivityExecutionError("malformed_persisted_payload") from exc
    payload = activity.prompt_payload or {}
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
        raise ActivityExecutionError("persisted_source_chain_mismatch")
    if (
        _normalize_text(payload.get("target_expression"))
        != _normalize_text(target.canonical_target_expression)
        or _normalize_text(payload.get("meaning_hint")) != _normalize_text(target.contextual_meaning)
        or _normalize_language(payload.get("response_language"))
        != _normalize_language(target.learning_language)
        or "source_text" in payload
        or "source_occurrence" in payload
    ):
        raise ActivityExecutionError("persisted_sentence_build_authority_mismatch")


def _required_source(payload: dict[str, Any]) -> dict[str, Any]:
    source = payload.get("source")
    if not isinstance(source, dict):
        raise ActivityExecutionError("malformed_persisted_payload")
    return source


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ActivityExecutionError("malformed_persisted_payload")
    return value


def _required_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int):
        raise ActivityExecutionError("malformed_persisted_payload")
    return value


def _normalize_language(value: object) -> str:
    return str(value or "").strip().casefold()


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())

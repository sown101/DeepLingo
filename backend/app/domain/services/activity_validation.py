from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.domain.models.activity_generation import (
    ActivityGenerationRequest,
    ActivityGenerationStrategy,
    GeneratedActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.domain.models.activity_validation import (
    ActivityValidationCheckStatus,
    ActivityValidationChecks,
    ActivityValidationResult,
    ActivityValidationStatus,
    ValidatedActivity,
)
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.learner.contracts import MasteryDimension
from app.domain.services.activity_generation import (
    VIDEO_CLOZE_GENERATION_VERSION, ActivityGenerationError, ActivityGenerationService,
)
from app.domain.services.video_cloze import video_cloze_span


ACTIVITY_VALIDATION_VERSION = "5g4-activity-validation"
VALIDATED_ACTIVITY_TYPES = {
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.DICTATION,
    ActivityType.MCQ,
    ActivityType.CLOZE,
    ActivityType.TRANSLATION,
    ActivityType.SENTENCE_BUILD,
}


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

        checks.structure = _run_check(reasons, lambda: _validate_structure(request, generated_activity, reasons))
        if checks.structure == ActivityValidationCheckStatus.PASSED:
            checks.source_grounding = _run_check(
                reasons,
                lambda: _validate_source_grounding(request, generated_activity, reasons),
            )
        if checks.source_grounding == ActivityValidationCheckStatus.PASSED:
            checks.semantic_correctness = _run_check(
                reasons,
                lambda: _validate_semantics(request, generated_activity, reasons),
            )
        if checks.semantic_correctness == ActivityValidationCheckStatus.PASSED:
            checks.evidence_policy = _run_check(
                reasons,
                lambda: _validate_evidence_policy(request, generated_activity, reasons),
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
                metadata=_metadata(request),
            )

        return ActivityValidationResult(
            status=ActivityValidationStatus.REJECTED,
            checks=checks,
            reasons=reasons,
            validated_activity=None,
            metadata=_metadata(request),
        )


def _run_check(reasons: list[str], validator) -> ActivityValidationCheckStatus:
    before = len(reasons)
    validator()
    return ActivityValidationCheckStatus.PASSED if len(reasons) == before else ActivityValidationCheckStatus.FAILED


def _validate_structure(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    if request.activity_type not in VALIDATED_ACTIVITY_TYPES:
        reasons.append("unsupported_activity_type")
        return
    if generated.session_activity_id != request.session_activity_id:
        reasons.append("session_activity_id_mismatch")
    if generated.activity_type != request.activity_type:
        reasons.append("activity_type_mismatch")
    if generated.status != "generated":
        reasons.append("generated_activity_not_generated")
    if generated.generation_strategy.value not in {"deterministic", "ai"}:
        reasons.append("unsupported_generation_strategy")
    _validate_required_provenance(request, generated, reasons)

    if request.activity_type == ActivityType.WATCH:
        _validate_watch_structure(generated, reasons)
    elif request.activity_type == ActivityType.NOTICE:
        _validate_notice_structure(generated, reasons)
    elif request.activity_type == ActivityType.DICTATION:
        _validate_dictation_structure(generated, reasons)
    elif request.activity_type == ActivityType.MCQ:
        _validate_mcq_structure(generated, reasons)
    elif request.activity_type == ActivityType.CLOZE:
        _validate_cloze_structure(generated, reasons)
    elif request.activity_type == ActivityType.TRANSLATION:
        _validate_translation_structure(generated, reasons)
    elif request.activity_type == ActivityType.SENTENCE_BUILD:
        _validate_sentence_build_structure(generated, reasons)


def _validate_source_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    if request.context.transcript_segment is None:
        reasons.append("missing_trusted_transcript_segment")
        return
    if request.activity_type == ActivityType.WATCH:
        _validate_watch_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.NOTICE:
        _validate_notice_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.DICTATION:
        _validate_dictation_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.MCQ:
        _validate_mcq_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.CLOZE:
        _validate_cloze_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.TRANSLATION:
        _validate_translation_grounding(request, generated, reasons)
    elif request.activity_type == ActivityType.SENTENCE_BUILD:
        _validate_sentence_build_grounding(request, generated, reasons)


def _validate_semantics(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    if request.activity_type in {ActivityType.WATCH, ActivityType.NOTICE}:
        return
    if request.activity_type == ActivityType.DICTATION:
        expected_text = (generated.expected_response_payload or {}).get("text")
        if _normalize(expected_text) != _normalize(request.context.transcript_segment.text):
            reasons.append("dictation_answer_mismatch")
        return
    if request.activity_type == ActivityType.MCQ:
        _validate_mcq_semantics(request, generated, reasons)
        return
    if request.activity_type == ActivityType.CLOZE:
        _validate_cloze_semantics(request, generated, reasons)
        return
    if request.activity_type == ActivityType.TRANSLATION:
        _validate_translation_semantics(request, generated, reasons)
        return
    if request.activity_type == ActivityType.SENTENCE_BUILD:
        _validate_sentence_build_semantics(request, generated, reasons)


def _validate_evidence_policy(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    policy = request.capability.evidence_policy
    expected = generated.expected_response_payload

    if request.activity_type in {ActivityType.WATCH, ActivityType.NOTICE}:
        if policy.produces_evidence:
            reasons.append("no_evidence_policy_expected")
        if expected is not None:
            reasons.append("unexpected_expected_response")
        return
    if request.activity_type == ActivityType.DICTATION:
        if not _policy_matches(policy, "text", [MasteryDimension.LISTENING]):
            reasons.append("dictation_evidence_policy_mismatch")
        if not expected or "text" not in expected:
            reasons.append("dictation_missing_expected_text")
        return
    if request.activity_type == ActivityType.MCQ:
        if not _policy_matches(policy, "selected_option", [MasteryDimension.RECOGNITION]):
            reasons.append("mcq_evidence_policy_mismatch")
        if not expected or "correct_option" not in expected:
            reasons.append("mcq_missing_correct_option")
        return
    if request.activity_type == ActivityType.CLOZE:
        if not _policy_matches(policy, "answer", [MasteryDimension.RECALL]):
            reasons.append("cloze_evidence_policy_mismatch")
        if not expected or "answer" not in expected:
            reasons.append("cloze_missing_expected_answer")
        return
    if request.activity_type == ActivityType.TRANSLATION:
        if policy.produces_evidence or policy.expected_response_type != "none":
            reasons.append("translation_generation_evidence_policy_mismatch")
        if not expected or not isinstance(expected.get("semantic_target"), dict):
            reasons.append("translation_missing_semantic_target")
        return
    if request.activity_type == ActivityType.SENTENCE_BUILD:
        if policy.produces_evidence or policy.expected_response_type != "none":
            reasons.append("sentence_build_generation_evidence_policy_mismatch")
        if not expected or not isinstance(expected.get("semantic_target"), dict):
            reasons.append("sentence_build_missing_semantic_target")


def _validate_required_provenance(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    provenance = generated.provenance or {}
    for key in ["generation_strategy", "generation_version", "source_learning_object_id", "source_concept_id"]:
        if not provenance.get(key):
            reasons.append(f"missing_provenance_{key}")
    expected_ids = {
        "source_learning_object_id": str(request.learning_object_id),
        "source_concept_id": str(request.concept_id),
        "source_transcript_segment_id": str(request.context.transcript_segment.id)
        if request.context.transcript_segment
        else None,
    }
    for key, expected in expected_ids.items():
        actual = provenance.get(key)
        if expected is not None and actual is not None and actual != expected:
            reasons.append(f"provenance_{key}_mismatch")


def _validate_watch_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    source = _source(generated)
    for key in ["learning_object_id", "transcript_segment_id", "video_id", "start_ms", "end_ms", "transcript_text"]:
        if source.get(key) is None:
            reasons.append(f"watch_missing_{key}")
    if generated.expected_response_payload is not None:
        reasons.append("watch_expected_response_not_allowed")


def _validate_notice_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    source = _source(generated)
    for key in ["learning_object_id", "transcript_segment_id", "start_ms", "end_ms", "evidence_text"]:
        if source.get(key) is None:
            reasons.append(f"notice_missing_{key}")
    if "explanation" in generated.prompt_payload:
        reasons.append("notice_synthetic_explanation_not_allowed")
    if generated.expected_response_payload is not None:
        reasons.append("notice_expected_response_not_allowed")


def _validate_dictation_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    source = _source(generated)
    audio = _audio(generated)
    expected = generated.expected_response_payload or {}
    for key in ["learning_object_id", "transcript_segment_id", "video_id", "start_ms", "end_ms"]:
        if source.get(key) is None:
            reasons.append(f"dictation_missing_{key}")
    for key in ["kind", "provider", "external_video_id", "video_id", "transcript_segment_id", "start_ms", "end_ms", "availability"]:
        if audio.get(key) is None:
            reasons.append(f"dictation_audio_missing_{key}")
    if audio.get("availability") != "available":
        reasons.append("dictation_audio_unavailable")
    if isinstance(audio.get("start_ms"), int) and isinstance(audio.get("end_ms"), int) and audio["end_ms"] <= audio["start_ms"]:
        reasons.append("dictation_audio_invalid_timing")
    if not _non_empty(expected.get("text")):
        reasons.append("dictation_missing_expected_text")


def _validate_mcq_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    payload = generated.prompt_payload
    expected = generated.expected_response_payload or {}
    options = payload.get("options")
    correct_option = expected.get("correct_option")
    if not _non_empty(payload.get("question")):
        reasons.append("mcq_empty_question")
    if not isinstance(options, list) or len(options) != 4:
        reasons.append("mcq_wrong_option_count")
        options = []
    normalized_options = [_normalize(item) for item in options if isinstance(item, str)]
    if len(normalized_options) != len(options) or any(not item for item in normalized_options):
        reasons.append("mcq_empty_option")
    if len(set(normalized_options)) != len(normalized_options):
        reasons.append("mcq_duplicate_options")
    if not isinstance(correct_option, int) or correct_option < 0 or correct_option > 3:
        reasons.append("mcq_invalid_correct_option")
    if not _non_empty(payload.get("explanation")):
        reasons.append("mcq_missing_explanation")


def _validate_cloze_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    payload = generated.prompt_payload
    expected = generated.expected_response_payload or {}
    for key in ["original_source_text", "cloze_text", "target_span"]:
        if not _non_empty(payload.get(key)):
            reasons.append(f"cloze_empty_{key}")
    if not _non_empty(expected.get("answer")):
        reasons.append("cloze_empty_expected_answer")
    if "______" not in str(payload.get("cloze_text", "")):
        reasons.append("cloze_missing_blank")


def _validate_translation_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    payload = generated.prompt_payload
    expected = generated.expected_response_payload or {}
    for key in ["instruction", "source_text", "target_text", "response_language"]:
        if not _non_empty(payload.get(key)):
            reasons.append(f"translation_empty_{key}")
    if payload.get("activity_kind") != ActivityType.TRANSLATION.value:
        reasons.append("translation_activity_kind_mismatch")
    if not isinstance(expected.get("semantic_target"), dict):
        reasons.append("translation_missing_semantic_target")
    forbidden_keys = {
        "semantic_target",
        "reference_translation",
        "contextual_meaning",
        "expected_answer",
        "expected_response",
        "rubric",
        "assessment_instructions",
    }
    if forbidden_keys.intersection(_nested_keys(payload)):
        reasons.append("translation_learner_payload_leaks_rubric")


def _validate_sentence_build_structure(generated: GeneratedActivity, reasons: list[str]) -> None:
    payload = generated.prompt_payload
    expected = generated.expected_response_payload or {}
    for key in ["instruction", "target_expression", "meaning_hint", "response_language"]:
        if not _non_empty(payload.get(key)):
            reasons.append(f"sentence_build_empty_{key}")
    if payload.get("activity_kind") != ActivityType.SENTENCE_BUILD.value:
        reasons.append("sentence_build_activity_kind_mismatch")
    if not isinstance(expected.get("semantic_target"), dict):
        reasons.append("sentence_build_missing_semantic_target")
    forbidden_keys = {
        "semantic_target",
        "source_text",
        "source_occurrence",
        "reference_sentence",
        "expected_answer",
        "expected_response",
        "rubric",
        "assessment_instructions",
    }
    if forbidden_keys.intersection(_nested_keys(payload)):
        reasons.append("sentence_build_learner_payload_leaks_rubric")


def _validate_watch_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    source = _source(generated)
    segment = request.context.transcript_segment
    learning_object = request.context.learning_object
    if source.get("learning_object_id") != str(learning_object.id):
        reasons.append("watch_learning_object_mismatch")
    if source.get("transcript_segment_id") != str(segment.id):
        reasons.append("watch_transcript_segment_mismatch")
    if source.get("start_ms") != learning_object.start_ms or source.get("end_ms") != learning_object.end_ms:
        reasons.append("watch_timestamp_mismatch")
    if _normalize(source.get("transcript_text")) != _normalize(segment.text):
        reasons.append("watch_transcript_text_mismatch")


def _validate_notice_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    source = _source(generated)
    learning_object = request.context.learning_object
    if source.get("learning_object_id") != str(learning_object.id):
        reasons.append("notice_learning_object_mismatch")
    if source.get("transcript_segment_id") != str(learning_object.transcript_segment_id):
        reasons.append("notice_transcript_segment_mismatch")
    if source.get("start_ms") != learning_object.start_ms or source.get("end_ms") != learning_object.end_ms:
        reasons.append("notice_timestamp_mismatch")
    if _normalize(source.get("evidence_text")) != _normalize(learning_object.evidence_text):
        reasons.append("notice_evidence_text_mismatch")
    if _normalize(source.get("previous_context")) != _normalize(learning_object.previous_context):
        reasons.append("notice_previous_context_mismatch")
    if _normalize(source.get("next_context")) != _normalize(learning_object.next_context):
        reasons.append("notice_next_context_mismatch")


def _validate_dictation_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    source = _source(generated)
    audio = _audio(generated)
    learning_object = request.context.learning_object
    segment = request.context.transcript_segment
    audio_context = request.context.audio_context
    if audio_context is None or not audio_context.is_available:
        reasons.append("missing_trusted_audio_context")
        return
    if source.get("learning_object_id") != str(learning_object.id):
        reasons.append("dictation_learning_object_mismatch")
    if source.get("transcript_segment_id") != str(segment.id):
        reasons.append("dictation_transcript_segment_mismatch")
    if source.get("video_id") != str(learning_object.video_id):
        reasons.append("dictation_video_mismatch")
    if source.get("start_ms") != audio_context.start_ms or source.get("end_ms") != audio_context.end_ms:
        reasons.append("dictation_timestamp_mismatch")
    expected_audio = {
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
    for key, expected in expected_audio.items():
        if audio.get(key) != expected:
            reasons.append(f"dictation_audio_{key}_mismatch")


def _validate_mcq_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    payload = generated.prompt_payload
    trusted_text = _trusted_context_text(request)
    question = payload.get("question", "")
    source_span = _source(payload).get("source_span") or _source(generated).get("source_span")
    if source_span and not _contains(trusted_text, source_span):
        reasons.append("mcq_source_span_not_grounded")
    if not _shares_meaningful_token(question, trusted_text):
        reasons.append("mcq_question_not_grounded")
    if _clear_language_mismatch(request.language_code, question, *payload.get("options", [])):
        reasons.append("language_mismatch")


def _validate_cloze_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    payload = generated.prompt_payload
    trusted_source = request.context.transcript_segment.text
    original = payload.get("original_source_text")
    target = payload.get("target_span")
    if generated.generation_strategy == ActivityGenerationStrategy.DETERMINISTIC:
        session = request.context.session
        if (generated.generation_version != VIDEO_CLOZE_GENERATION_VERSION
                or session.type != "practice" or not isinstance(session.goal, dict)
                or session.goal.get("origin") != "video_learning"):
            reasons.append("cloze_deterministic_origin_mismatch")
            return
        span = video_cloze_span(request.context.learning_object, request.context.transcript_segment)
        if span is None:
            reasons.append("cloze_trusted_occurrence_unavailable")
            return
        source = _source(generated)
        if (source.get("learning_object_id") != str(request.learning_object_id)
                or source.get("concept_id") != str(request.concept_id)
                or source.get("transcript_segment_id") != str(request.context.transcript_segment.id)
                or source.get("start_codepoint") != span.start_codepoint
                or source.get("end_codepoint") != span.end_codepoint):
            reasons.append("cloze_occurrence_identity_mismatch")
        if original != span.original_source_text:
            reasons.append("cloze_source_mismatch")
        if target != span.target_span:
            reasons.append("cloze_target_not_grounded")
        if payload.get("cloze_text") != span.cloze_text:
            reasons.append("cloze_unrelated_text_mutation")
        return
    if _clear_language_mismatch(request.language_code, original):
        reasons.append("language_mismatch")
    if _normalize(original) != _normalize(trusted_source):
        reasons.append("cloze_source_mismatch")
        return
    if not _contains(original, target):
        reasons.append("cloze_target_not_grounded")
        return
    if _count_normalized_occurrences(original, target) != 1:
        reasons.append("cloze_target_ambiguous")
        return
    expected_cloze = _replace_once_normalized(original, target, "______")
    if _normalize(payload.get("cloze_text")) != _normalize(expected_cloze):
        reasons.append("cloze_unrelated_text_mutation")


def _validate_translation_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    payload = generated.prompt_payload
    source = _source(generated)
    segment = request.context.transcript_segment
    learning_object = request.context.learning_object
    if source.get("learning_object_id") != str(learning_object.id):
        reasons.append("translation_learning_object_mismatch")
    if source.get("transcript_segment_id") != str(segment.id):
        reasons.append("translation_transcript_segment_mismatch")
    if source.get("occurrence_index") != learning_object.occurrence_index:
        reasons.append("translation_occurrence_mismatch")
    if _normalize(payload.get("source_text")) != _normalize(segment.text):
        reasons.append("translation_source_text_mismatch")
    if _normalize(payload.get("target_text")) != _normalize(learning_object.evidence_text):
        reasons.append("translation_target_text_mismatch")
    if not _contains(segment.text, payload.get("target_text")):
        reasons.append("translation_target_not_grounded")
    if _normalize(payload.get("response_language")) != _normalize(request.context.support_language_code):
        reasons.append("translation_response_language_mismatch")


def _validate_sentence_build_grounding(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    payload = generated.prompt_payload
    source = _source(generated)
    segment = request.context.transcript_segment
    learning_object = request.context.learning_object
    if source.get("learning_object_id") != str(learning_object.id):
        reasons.append("sentence_build_learning_object_mismatch")
    if source.get("transcript_segment_id") != str(segment.id):
        reasons.append("sentence_build_transcript_segment_mismatch")
    if source.get("occurrence_index") != learning_object.occurrence_index:
        reasons.append("sentence_build_occurrence_mismatch")
    if _normalize(payload.get("target_expression")) != _normalize(request.context.concept.canonical_text):
        reasons.append("sentence_build_canonical_target_mismatch")
    if _normalize(payload.get("response_language")) != _normalize(request.language_code):
        reasons.append("sentence_build_response_language_mismatch")
    if _normalize(segment.text) == _normalize(payload.get("source_text")):
        reasons.append("sentence_build_source_sentence_exposed")


def _validate_mcq_semantics(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    options = generated.prompt_payload.get("options") or []
    correct_index = (generated.expected_response_payload or {}).get("correct_option")
    if not isinstance(correct_index, int) or correct_index < 0 or correct_index >= len(options):
        reasons.append("mcq_invalid_correct_option")
        return
    correct_text = options[correct_index]
    trusted_semantics = _trusted_semantic_text(request)
    if not trusted_semantics:
        reasons.append("mcq_semantic_correctness_insufficient_evidence")
        return
    if not _shares_meaningful_token(correct_text, trusted_semantics):
        reasons.append("mcq_correct_answer_not_supported")
    for option in options:
        if _normalize(option) in {"", "none", "all of the above", "both a and b"}:
            reasons.append("mcq_malformed_distractor")


def _validate_cloze_semantics(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    expected = (generated.expected_response_payload or {}).get("answer")
    target = generated.prompt_payload.get("target_span")
    if _normalize(expected) != _normalize(target):
        reasons.append("cloze_expected_answer_mismatch")


def _validate_translation_semantics(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    raw_target = (generated.expected_response_payload or {}).get("semantic_target")
    try:
        target = TranslationSemanticTarget.model_validate(raw_target)
    except ValidationError:
        reasons.append("translation_invalid_semantic_target")
        return
    learning_object = request.context.learning_object
    segment = request.context.transcript_segment
    expected_ids = [
        (target.concept_id, request.concept_id),
        (target.learning_object_id, request.learning_object_id),
        (target.transcript_segment_id, segment.id),
    ]
    if any(actual != expected for actual, expected in expected_ids):
        reasons.append("translation_semantic_target_identity_mismatch")
    if _normalize(target.target_text) != _normalize(learning_object.evidence_text):
        reasons.append("translation_semantic_target_span_mismatch")
    if _normalize(target.concept_text) != _normalize(request.context.concept.canonical_text):
        reasons.append("translation_semantic_target_concept_mismatch")
    if target.concept_sense_key != request.context.concept.sense_key:
        reasons.append("translation_semantic_target_sense_mismatch")
    if _normalize(target.source_language) != _normalize(request.language_code):
        reasons.append("translation_semantic_target_source_language_mismatch")
    if _normalize(target.response_language) != _normalize(request.context.support_language_code):
        reasons.append("translation_semantic_target_response_language_mismatch")
    trusted_meaning = _trusted_translation_meaning(request)
    if not trusted_meaning or _normalize(target.contextual_meaning) != _normalize(trusted_meaning):
        reasons.append("translation_semantic_target_meaning_mismatch")
    visible = json.dumps(generated.prompt_payload, ensure_ascii=False, sort_keys=True).casefold()
    for hidden in [target.contextual_meaning, (generated.expected_response_payload or {}).get("reference_translation")]:
        normalized_hidden = " ".join(str(hidden or "").strip().split()).casefold()
        if len(normalized_hidden) >= 4 and normalized_hidden in visible:
            reasons.append("translation_learner_payload_leaks_rubric")
            break


def _validate_sentence_build_semantics(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    reasons: list[str],
) -> None:
    raw_target = (generated.expected_response_payload or {}).get("semantic_target")
    try:
        target = ProductionSemanticTarget.model_validate(raw_target)
    except ValidationError:
        reasons.append("sentence_build_invalid_semantic_target")
        return
    learning_object = request.context.learning_object
    segment = request.context.transcript_segment
    expected_ids = [
        (target.concept_id, request.concept_id),
        (target.learning_object_id, request.learning_object_id),
        (target.transcript_segment_id, segment.id),
    ]
    if any(actual != expected for actual, expected in expected_ids):
        reasons.append("sentence_build_semantic_target_identity_mismatch")
    if _normalize(target.canonical_target_expression) != _normalize(request.context.concept.canonical_text):
        reasons.append("sentence_build_semantic_target_concept_mismatch")
    if target.concept_sense_key != request.context.concept.sense_key:
        reasons.append("sentence_build_semantic_target_sense_mismatch")
    if _normalize(target.occurrence_text) != _normalize(learning_object.evidence_text):
        reasons.append("sentence_build_semantic_target_occurrence_mismatch")
    if _normalize(target.source_occurrence) != _normalize(segment.text):
        reasons.append("sentence_build_semantic_target_source_mismatch")
    if _normalize(target.learning_language) != _normalize(request.language_code):
        reasons.append("sentence_build_semantic_target_learning_language_mismatch")
    if _normalize(target.support_language) != _normalize(request.context.support_language_code):
        reasons.append("sentence_build_semantic_target_support_language_mismatch")
    trusted_meaning = _trusted_translation_meaning(request)
    if not trusted_meaning or _normalize(target.contextual_meaning) != _normalize(trusted_meaning):
        reasons.append("sentence_build_semantic_target_meaning_mismatch")
    if _normalize(generated.prompt_payload.get("meaning_hint")) != _normalize(target.contextual_meaning):
        reasons.append("sentence_build_meaning_hint_mismatch")
    visible = json.dumps(generated.prompt_payload, ensure_ascii=False, sort_keys=True).casefold()
    source_occurrence = " ".join(target.source_occurrence.strip().split()).casefold()
    if len(source_occurrence) >= 4 and source_occurrence in visible:
        reasons.append("sentence_build_source_sentence_exposed")


def _policy_matches(policy, expected_response_type: str, dimensions: list[MasteryDimension]) -> bool:
    return (
        policy.expected_response_type == expected_response_type
        and policy.evidence_dimensions == dimensions
        and policy.produces_evidence is True
    )


def _source(value: GeneratedActivity | dict[str, Any]) -> dict[str, Any]:
    payload = value.prompt_payload if isinstance(value, GeneratedActivity) else value
    source = payload.get("source") if isinstance(payload, dict) else None
    return source if isinstance(source, dict) else {}


def _audio(value: GeneratedActivity | dict[str, Any]) -> dict[str, Any]:
    payload = value.prompt_payload if isinstance(value, GeneratedActivity) else value
    audio = payload.get("audio") if isinstance(payload, dict) else None
    return audio if isinstance(audio, dict) else {}


def _metadata(request: ActivityGenerationRequest) -> dict[str, Any]:
    return {
        "round": "5G-4",
        "validation_version": ACTIVITY_VALIDATION_VERSION,
        "persistence": "not_applied",
        "source_learning_object_id": str(request.learning_object_id),
        "source_concept_id": str(request.concept_id),
        "language_code": request.language_code,
    }


def _trusted_context_text(request: ActivityGenerationRequest) -> str:
    parts = [
        request.context.learning_object.evidence_text,
        request.context.learning_object.previous_context,
        request.context.learning_object.next_context,
        request.context.transcript_segment.text if request.context.transcript_segment else None,
        request.context.concept.canonical_text,
        request.context.concept.normalized_text,
        request.context.translation.text if request.context.translation else None,
        *[item.text for item in request.context.romanizations],
    ]
    return " ".join(item for item in parts if item)


def _trusted_semantic_text(request: ActivityGenerationRequest) -> str:
    diagnostics = request.context.learning_object.raw_ai_diagnostics or {}
    enrichment = diagnostics.get("enrichment") if isinstance(diagnostics, dict) else None
    enrichment_texts: list[str] = []
    if isinstance(enrichment, dict):
        for key in ["contextual_meaning", "explanation", "translation"]:
            value = enrichment.get(key)
            if isinstance(value, str):
                enrichment_texts.append(value)
    return " ".join(
        item
        for item in [
            request.context.concept.canonical_text,
            request.context.concept.normalized_text,
            request.context.learning_object.evidence_text,
            request.context.translation.text if request.context.translation else None,
            *enrichment_texts,
        ]
        if item
    )


def _trusted_translation_meaning(request: ActivityGenerationRequest) -> str | None:
    diagnostics = request.context.learning_object.raw_ai_diagnostics or {}
    enrichment = diagnostics.get("enrichment") if isinstance(diagnostics, dict) else None
    if not isinstance(enrichment, dict):
        return None
    if _normalize(enrichment.get("source_language_code")) != _normalize(request.language_code):
        return None
    if _normalize(enrichment.get("target_language_code")) != _normalize(request.context.support_language_code):
        return None
    value = enrichment.get("contextual_meaning")
    return " ".join(value.strip().split()) if isinstance(value, str) and value.strip() else None


def _non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _normalize(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _contains(haystack: object, needle: object) -> bool:
    return bool(_normalize(needle)) and _normalize(needle) in _normalize(haystack)


def _meaningful_tokens(value: object) -> set[str]:
    stop = {
        "a",
        "an",
        "and",
        "does",
        "for",
        "here",
        "it",
        "of",
        "off",
        "or",
        "the",
        "to",
        "what",
    }
    return {token.strip(".,?!:;\"'()[]{}") for token in _normalize(value).split() if len(token) > 2 and token not in stop}


def _shares_meaningful_token(left: object, right: object) -> bool:
    return bool(_meaningful_tokens(left) & _meaningful_tokens(right))


def _count_normalized_occurrences(haystack: object, needle: object) -> int:
    normalized_haystack = _normalize(haystack)
    normalized_needle = _normalize(needle)
    if not normalized_needle:
        return 0
    return normalized_haystack.count(normalized_needle)


def _replace_once_normalized(original: str, target: str, replacement: str) -> str:
    index = original.casefold().find(target.casefold())
    if index < 0:
        return original
    return original[:index] + replacement + original[index + len(target):]


def _clear_language_mismatch(language_code: str, *values: object) -> bool:
    if language_code.strip().casefold() != "en":
        return False
    text = " ".join(str(value or "") for value in values)
    return any("\u3040" <= char <= "\u30ff" or "\u4e00" <= char <= "\u9fff" for char in text)


def _nested_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        keys = {str(key) for key in value}
        for child in value.values():
            keys = keys | _nested_keys(child)
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for child in value:
            keys = keys | _nested_keys(child)
        return keys
    return set()

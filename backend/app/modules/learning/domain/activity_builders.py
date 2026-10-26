

from app.modules.learning.domain.activity import (
    ActivityCapability,
    ActivityCapabilityStatus,
    ActivityGenerationRequest,
    ActivityGenerationResult,
    ActivityGenerationStrategy,
    GeneratedActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.modules.learning.domain.audio import audio_context_prompt_payload
from app.kernel.activity_types import ActivityType
from app.modules.assessment.contracts import resolve_activity_policy
from app.modules.learning.domain.video_cloze import video_cloze_span


GENERATION_CONTRACT_VERSION = "5g3-llm-activity-generation"


DETERMINISTIC_GENERATION_VERSION = "5g2-deterministic"


TRANSLATION_GENERATION_VERSION = "5j1-translation-deterministic"


SENTENCE_BUILD_GENERATION_VERSION = "5k1-sentence-build-deterministic"


VIDEO_CLOZE_GENERATION_VERSION = "6a7b-video-cloze-exact-occurrence"


DETERMINISTIC_ACTIVITY_TYPES = {
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.DICTATION,
    ActivityType.TRANSLATION,
    ActivityType.SENTENCE_BUILD,
}


AI_ACTIVITY_TYPES = {ActivityType.MCQ, ActivityType.CLOZE}


class ActivityGenerationError(ValueError):
    pass


class ActivityGenerationNotImplementedError(ActivityGenerationError):
    pass


class ActivityCapabilityRegistry:
    def resolve(self, activity_type: ActivityType | str, *, video_learning: bool = False) -> ActivityCapability:
        normalized = activity_type if isinstance(activity_type, ActivityType) else ActivityType(activity_type)
        policy = resolve_activity_policy(normalized)
        if normalized == ActivityType.CLOZE and video_learning:
            return ActivityCapability(
                activity_type=normalized,
                status=ActivityCapabilityStatus.SUPPORTED,
                reason="Trusted video occurrence supports exact-span contextual recall.",
                allowed_future_strategies=[ActivityGenerationStrategy.DETERMINISTIC],
                evidence_policy=policy,
            )
        if normalized in DETERMINISTIC_ACTIVITY_TYPES:
            reason = (
                "Activity has a deterministic, target-focused semantic generator."
                if normalized in {ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD}
                else "Activity has a Round 5G-2 deterministic, source-grounded generator."
            )
            return ActivityCapability(
                activity_type=normalized,
                status=ActivityCapabilityStatus.SUPPORTED,
                reason=reason,
                allowed_future_strategies=[ActivityGenerationStrategy.DETERMINISTIC],
                evidence_policy=policy,
            )
        if normalized in AI_ACTIVITY_TYPES:
            return ActivityCapability(
                activity_type=normalized,
                status=ActivityCapabilityStatus.SUPPORTED,
                reason="Activity has a Round 5G-3 AI generator with structured output validation.",
                allowed_future_strategies=[ActivityGenerationStrategy.AI],
                evidence_policy=policy,
            )
        return ActivityCapability(
            activity_type=normalized,
            status=ActivityCapabilityStatus.UNSUPPORTED,
            reason="No Round 5G-1 generation contract is defined for this activity type.",
            allowed_future_strategies=[],
            evidence_policy=policy,
        )


class ActivityGenerator:
    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        raise ActivityGenerationNotImplementedError(
            "This ActivityGenerator implementation does not generate content."
        )


class DeterministicActivityGenerator(ActivityGenerator):
    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        if request.capability.status != ActivityCapabilityStatus.SUPPORTED:
            return deferred_result(request, f"Generation capability is {request.capability.status.value}.")
        if request.activity_type == ActivityType.WATCH:
            return generated_result(request, _watch_activity(request))
        if request.activity_type == ActivityType.NOTICE:
            return generated_result(request, _notice_activity(request))
        if request.activity_type == ActivityType.DICTATION:
            return generated_result(request, _dictation_activity(request))
        if request.activity_type == ActivityType.CLOZE and is_video_learning_request(request):
            return generated_result(request, _video_cloze_activity(request), round_name="6A-7B")
        if request.activity_type == ActivityType.TRANSLATION:
            return generated_result(request, _translation_activity(request), round_name="5J-1")
        if request.activity_type == ActivityType.SENTENCE_BUILD:
            return generated_result(request, _sentence_build_activity(request), round_name="5K-1")
        return deferred_result(request, f"No deterministic Round 5G-2 generator exists for {request.activity_type.value}.")


class CompositeActivityGenerator(ActivityGenerator):
    def __init__(self, *, deterministic: ActivityGenerator, ai: ActivityGenerator):
        self.deterministic = deterministic
        self.ai = ai

    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        if request.activity_type == ActivityType.CLOZE and is_video_learning_request(request):
            return self.deterministic.generate(request)
        if request.activity_type in DETERMINISTIC_ACTIVITY_TYPES:
            return self.deterministic.generate(request)
        if request.activity_type in AI_ACTIVITY_TYPES:
            return self.ai.generate(request)
        return deferred_result(request, f"No generator exists for {request.activity_type.value}.")


def normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()


# Sessions practising one trusted video occurrence: video learning and the ADR-020 known check.
VIDEO_PRACTICE_ORIGINS = frozenset({"video_learning", "known_check"})


def is_video_learning_request(request: ActivityGenerationRequest) -> bool:
    session = request.context.session
    return (session.type == "practice" and isinstance(session.goal, dict)
            and session.goal.get("origin") in VIDEO_PRACTICE_ORIGINS)


def generated_result(
    request: ActivityGenerationRequest,
    generated: GeneratedActivity,
    *,
    round_name: str = "5G-2",
    generation_strategy: ActivityGenerationStrategy = ActivityGenerationStrategy.DETERMINISTIC,
    llm_status: str = "not_applied",
    attempts: int = 1,
) -> ActivityGenerationResult:
    return ActivityGenerationResult(
        request=request,
        generated_activity=generated,
        status="generated",
        metadata={
            "round": round_name,
            "generation_contract_version": GENERATION_CONTRACT_VERSION,
            "generation_strategy": generation_strategy.value,
            "persistence": "not_applied",
            "llm": llm_status,
            "ai": llm_status,
            "payload_persistence": "not_applied",
            "attempts": attempts,
        },
    )


def deferred_result(request: ActivityGenerationRequest, reason: str) -> ActivityGenerationResult:
    return ActivityGenerationResult(
        request=request,
        generated_activity=None,
        status="deferred",
        messages=[reason],
        metadata={
            "round": "5G-3",
            "generation_contract_version": GENERATION_CONTRACT_VERSION,
            "generation_strategy": ActivityGenerationStrategy.DETERMINISTIC.value,
            "persistence": "not_applied",
            "llm": "not_applied",
            "ai": "not_applied",
        },
    )


def _watch_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    learning_object = request.context.learning_object
    payload = {
        "activity_kind": "watch",
        "source": {
            "learning_object_id": str(learning_object.id),
            "transcript_segment_id": str(segment.id),
            "video_id": str(learning_object.video_id),
            "start_ms": learning_object.start_ms,
            "end_ms": learning_object.end_ms,
            "transcript_text": segment.text,
        },
        "audio": {
            "available": False,
            "reason": "No trustworthy audio URL/source is represented in the current backend domain.",
        },
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=payload,
        expected_response_payload=None,
        provenance=_provenance(request),
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=DETERMINISTIC_GENERATION_VERSION,
        status="generated",
    )


def _notice_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    learning_object = request.context.learning_object
    payload = {
        "activity_kind": "notice",
        "source": {
            "learning_object_id": str(learning_object.id),
            "transcript_segment_id": str(segment.id),
            "start_ms": learning_object.start_ms,
            "end_ms": learning_object.end_ms,
            "evidence_text": learning_object.evidence_text,
            "previous_context": learning_object.previous_context,
            "next_context": learning_object.next_context,
        },
        "concept": {
            "concept_id": str(request.context.concept.id),
            "canonical_text": request.context.concept.canonical_text,
            "normalized_text": request.context.concept.normalized_text,
            "type": request.context.concept.type.value,
        },
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=payload,
        expected_response_payload=None,
        provenance=_provenance(request),
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=DETERMINISTIC_GENERATION_VERSION,
        status="generated",
    )


def _dictation_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    if not segment.text.strip():
        raise ActivityGenerationError("Cannot generate dictation without authoritative transcript text")
    learning_object = request.context.learning_object
    audio_context = request.context.audio_context
    if audio_context is None or not audio_context.is_available:
        raise ActivityGenerationError("Cannot generate dictation without trusted playable source audio")
    prompt_payload = {
        "activity_kind": "dictation",
        "source": {
            "learning_object_id": str(learning_object.id),
            "transcript_segment_id": str(segment.id),
            "video_id": str(learning_object.video_id),
            "start_ms": audio_context.start_ms,
            "end_ms": audio_context.end_ms,
        },
        "audio": audio_context_prompt_payload(audio_context),
    }
    expected_response_payload = {
        "text": segment.text,
        "source": "trusted_transcript_segment",
        "transcript_segment_id": str(segment.id),
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=prompt_payload,
        expected_response_payload=expected_response_payload,
        provenance=_provenance(request),
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=DETERMINISTIC_GENERATION_VERSION,
        status="generated",
    )


def _video_cloze_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    learning_object = request.context.learning_object
    span = video_cloze_span(learning_object, segment)
    if span is None:
        raise ActivityGenerationError("CLOZE requires one exact trusted video occurrence with source context")
    if request.context.concept.id != learning_object.concept_id:
        raise ActivityGenerationError("CLOZE Concept does not match trusted occurrence")
    source = {
        "learning_object_id": str(learning_object.id),
        "concept_id": str(request.concept_id),
        "transcript_segment_id": str(segment.id),
        "video_id": str(learning_object.video_id),
        "start_ms": learning_object.start_ms,
        "end_ms": learning_object.end_ms,
        "source_span": span.target_span,
        "start_codepoint": span.start_codepoint,
        "end_codepoint": span.end_codepoint,
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload={
            "activity_kind": ActivityType.CLOZE.value,
            "original_source_text": span.original_source_text,
            "cloze_text": span.cloze_text,
            "target_span": span.target_span,
            "source": source,
        },
        expected_response_payload={
            "answer": span.target_span,
            "target_span": span.target_span,
            "source": "trusted_video_occurrence",
        },
        provenance={
            **_provenance(request),
            "generation_version": VIDEO_CLOZE_GENERATION_VERSION,
            "language_code": request.language_code,
        },
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=VIDEO_CLOZE_GENERATION_VERSION,
        status="generated",
    )


def _translation_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    learning_object = request.context.learning_object
    concept = request.context.concept
    target_text = " ".join(learning_object.evidence_text.strip().split())
    if not target_text or not contains_text(segment.text, target_text):
        raise ActivityGenerationError("TRANSLATION target span is not grounded in the selected occurrence")
    response_language = normalize_language(request.context.support_language_code or "")
    if not response_language:
        raise ActivityGenerationError("Trusted support language is required for TRANSLATION")
    contextual_meaning = _trusted_contextual_meaning(request, response_language)
    semantic_target = TranslationSemanticTarget(
        concept_id=request.concept_id,
        learning_object_id=request.learning_object_id,
        transcript_segment_id=segment.id,
        concept_type=concept.type.value,
        concept_text=concept.canonical_text,
        concept_sense_key=concept.sense_key,
        target_text=target_text,
        contextual_meaning=contextual_meaning,
        source_language=request.language_code,
        response_language=response_language,
    )
    prompt_payload = {
        "activity_kind": "translation",
        "instruction": "Translate the highlighted expression as it is used here.",
        "source_text": segment.text,
        "target_text": target_text,
        "response_language": response_language,
        "source": {
            "learning_object_id": str(learning_object.id),
            "transcript_segment_id": str(segment.id),
            "video_id": str(learning_object.video_id),
            "occurrence_index": learning_object.occurrence_index,
            "start_ms": learning_object.start_ms,
            "end_ms": learning_object.end_ms,
        },
    }
    expected_response_payload = {
        "semantic_target": semantic_target.model_dump(mode="json"),
        "reference_translation": request.context.translation.text if request.context.translation else None,
        "reference_usage": "supporting_evidence_not_exact_match",
    }
    provenance = {
        **_provenance(request),
        "generation_version": TRANSLATION_GENERATION_VERSION,
        "language_code": request.language_code,
        "response_language": response_language,
        "semantic_target_version": semantic_target.rubric_version,
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=prompt_payload,
        expected_response_payload=expected_response_payload,
        provenance=provenance,
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=TRANSLATION_GENERATION_VERSION,
        status="generated",
    )


def _sentence_build_activity(request: ActivityGenerationRequest) -> GeneratedActivity:
    segment = required_segment(request)
    learning_object = request.context.learning_object
    concept = request.context.concept
    target_expression = " ".join(concept.canonical_text.strip().split())
    if not target_expression:
        raise ActivityGenerationError("Trusted canonical production form is required for SENTENCE_BUILD")
    occurrence_text = " ".join(learning_object.evidence_text.strip().split())
    if not occurrence_text or not contains_text(segment.text, occurrence_text):
        raise ActivityGenerationError("SENTENCE_BUILD occurrence is not grounded in the selected source")
    learning_language = normalize_language(request.language_code)
    support_language = normalize_language(request.context.support_language_code or "")
    if not learning_language or not support_language:
        raise ActivityGenerationError("Trusted learning and support languages are required for SENTENCE_BUILD")
    contextual_meaning = _trusted_contextual_meaning(request, support_language)
    instruction = _sentence_build_instruction(support_language)
    semantic_target = ProductionSemanticTarget(
        concept_id=request.concept_id,
        learning_object_id=request.learning_object_id,
        transcript_segment_id=segment.id,
        concept_type=concept.type.value,
        canonical_target_expression=target_expression,
        concept_sense_key=concept.sense_key,
        occurrence_text=occurrence_text,
        contextual_meaning=contextual_meaning,
        learning_language=learning_language,
        support_language=support_language,
        source_occurrence=segment.text,
    )
    prompt_payload = {
        "activity_kind": ActivityType.SENTENCE_BUILD.value,
        "instruction": instruction,
        "target_expression": target_expression,
        "meaning_hint": contextual_meaning,
        "response_language": learning_language,
        "source": {
            "learning_object_id": str(learning_object.id),
            "transcript_segment_id": str(segment.id),
            "video_id": str(learning_object.video_id),
            "occurrence_index": learning_object.occurrence_index,
            "start_ms": learning_object.start_ms,
            "end_ms": learning_object.end_ms,
        },
    }
    expected_response_payload = {
        "semantic_target": semantic_target.model_dump(mode="json"),
        "reference_usage": "hidden_source_grounding_not_copyable_answer",
    }
    provenance = {
        **_provenance(request),
        "generation_version": SENTENCE_BUILD_GENERATION_VERSION,
        "language_code": learning_language,
        "support_language": support_language,
        "response_language": learning_language,
        "semantic_target_version": semantic_target.rubric_version,
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=prompt_payload,
        expected_response_payload=expected_response_payload,
        provenance=provenance,
        generation_strategy=ActivityGenerationStrategy.DETERMINISTIC,
        generation_version=SENTENCE_BUILD_GENERATION_VERSION,
        status="generated",
    )


def _sentence_build_instruction(support_language: str) -> str:
    instructions = {
        "en": "Write your own sentence using the expression below.",
        "vi": "Hãy viết một câu của riêng bạn sử dụng cụm từ dưới đây.",
    }
    return instructions.get(
        normalize_language(support_language),
        "Write your own sentence using the expression below.",
    )


def required_segment(request: ActivityGenerationRequest):
    segment = request.context.transcript_segment
    if segment is None:
        raise ActivityGenerationError("Cannot generate activity without trusted transcript segment grounding")
    if not segment.text.strip():
        raise ActivityGenerationError("Cannot generate activity without trusted transcript text")
    return segment


def _provenance(request: ActivityGenerationRequest) -> dict:
    segment = request.context.transcript_segment
    learning_object = request.context.learning_object
    audio_context = request.context.audio_context
    return {
        "generation_strategy": ActivityGenerationStrategy.DETERMINISTIC.value,
        "generation_version": DETERMINISTIC_GENERATION_VERSION,
        "source_learning_object_id": str(learning_object.id),
        "source_concept_id": str(request.context.concept.id),
        "source_transcript_segment_id": str(segment.id) if segment else None,
        "source_video_id": str(learning_object.video_id),
        # materialize_session_activity_if_absent matches this against the session language.
        "language_code": request.language_code,
        "audio_context_provenance_version": audio_context.provenance_version if audio_context else None,
        "evidence_policy": request.capability.evidence_policy.model_dump(mode="json"),
    }


def _trusted_contextual_meaning(request: ActivityGenerationRequest, response_language: str) -> str:
    diagnostics = request.context.learning_object.raw_ai_diagnostics or {}
    enrichment = diagnostics.get("enrichment") if isinstance(diagnostics, dict) else None
    if not isinstance(enrichment, dict):
        raise ActivityGenerationError("Trusted support-language contextual meaning is required")
    if normalize_language(enrichment.get("source_language_code") or "") != normalize_language(request.language_code):
        raise ActivityGenerationError("Contextual meaning source language does not match Session language")
    if normalize_language(enrichment.get("target_language_code") or "") != response_language:
        raise ActivityGenerationError("Contextual meaning does not match trusted support language")
    meaning = " ".join(str(enrichment.get("contextual_meaning") or "").strip().split())
    if not meaning:
        raise ActivityGenerationError("Trusted support-language contextual meaning is required")
    return meaning


def contains_text(haystack: str, needle: str) -> bool:
    return normalize_text(needle) in normalize_text(haystack)


def normalize_text(value: str) -> str:
    return " ".join((value or "").casefold().split())

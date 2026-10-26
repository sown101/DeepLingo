

from app.modules.learning.domain.activity import (
    ActivityCapability,
    ActivityCapabilityStatus,
    ActivityGenerationRequest,
    ActivityGenerationResult,
    ActivityGenerationStrategy,
    GeneratedActivity,
)
from app.modules.learning.domain.audio import audio_context_prompt_payload
from app.kernel.activity_types import ActivityType
from app.modules.assessment.contracts import resolve_activity_policy
from app.modules.learning.domain.video_cloze import video_cloze_span


GENERATION_CONTRACT_VERSION = "5g3-llm-activity-generation"


DETERMINISTIC_GENERATION_VERSION = "5g2-deterministic"


VIDEO_CLOZE_GENERATION_VERSION = "6a7b-video-cloze-exact-occurrence"


DETERMINISTIC_ACTIVITY_TYPES = {
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.DICTATION,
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
            return ActivityCapability(
                activity_type=normalized,
                status=ActivityCapabilityStatus.SUPPORTED,
                reason="Activity has a Round 5G-2 deterministic, source-grounded generator.",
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


def contains_text(haystack: str, needle: str) -> bool:
    return normalize_text(needle) in normalize_text(haystack)


def normalize_text(value: str) -> str:
    return " ".join((value or "").casefold().split())

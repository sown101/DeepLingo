from uuid import UUID

from pydantic import ValidationError

from app.platform.config import settings
from app.domain.models.activity_generation import (
    ActivityCapability,
    ActivityCapabilityStatus,
    ActivityGenerationRequest,
    ActivityGenerationResult,
    ActivityGenerationStrategy,
    GeneratedActivity,
    GenerationContext,
    LLMClozeActivity,
    LLMMCQActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.domain.models.audio import audio_context_prompt_payload
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.domain.models.learner import SessionActivity
from app.domain.services.audio_context import resolve_source_audio_context
from app.modules.assessment.contracts import resolve_activity_policy
from app.domain.services.video_cloze import video_cloze_span
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.segment_romanizations import SegmentRomanizationRepository
from app.repositories.v3.segment_translations import SegmentTranslationRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.videos import VideoRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.modules.learner.infrastructure.user_language_preferences import (
    UserLanguagePreferenceRepository,
)
from app.services.ai.prompts import (
    ACTIVITY_GENERATION_CLOZE_PROMPT_VERSION,
    ACTIVITY_GENERATION_MCQ_PROMPT_VERSION,
    build_activity_generation_system_prompt,
    build_cloze_activity_prompt,
    build_mcq_activity_prompt,
)
from app.platform.llm.port import LLMProvider, LLMProviderError


GENERATION_CONTRACT_VERSION = "5g3-llm-activity-generation"
DETERMINISTIC_GENERATION_VERSION = "5g2-deterministic"
TRANSLATION_GENERATION_VERSION = "5j1-translation-deterministic"
SENTENCE_BUILD_GENERATION_VERSION = "5k1-sentence-build-deterministic"
AI_GENERATION_VERSION = "5g3-llm"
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
            return _deferred_result(request, f"Generation capability is {request.capability.status.value}.")
        if request.activity_type == ActivityType.WATCH:
            return _generated_result(request, _watch_activity(request))
        if request.activity_type == ActivityType.NOTICE:
            return _generated_result(request, _notice_activity(request))
        if request.activity_type == ActivityType.DICTATION:
            return _generated_result(request, _dictation_activity(request))
        if request.activity_type == ActivityType.CLOZE and _is_video_learning_request(request):
            return _generated_result(request, _video_cloze_activity(request), round_name="6A-7B")
        if request.activity_type == ActivityType.TRANSLATION:
            return _generated_result(request, _translation_activity(request), round_name="5J-1")
        if request.activity_type == ActivityType.SENTENCE_BUILD:
            return _generated_result(request, _sentence_build_activity(request), round_name="5K-1")
        return _deferred_result(request, f"No deterministic Round 5G-2 generator exists for {request.activity_type.value}.")


class AIActivityGenerator(ActivityGenerator):
    def __init__(self, *, provider: LLMProvider, max_retries: int | None = None):
        self.provider = provider
        self.max_retries = max_retries if max_retries is not None else settings.AI_ACTIVITY_GENERATION_MAX_RETRIES

    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        if request.activity_type not in AI_ACTIVITY_TYPES:
            return _deferred_result(request, f"No Round 5G-3 AI generator exists for {request.activity_type.value}.")
        if request.activity_type == ActivityType.CLOZE and _is_video_learning_request(request):
            return _deferred_result(request, "Video CLOZE requires the exact-occurrence deterministic generator.")
        if request.capability.status != ActivityCapabilityStatus.SUPPORTED:
            return _deferred_result(request, f"Generation capability is {request.capability.status.value}.")

        _required_segment(request)
        prompt, prompt_version, response_model = _ai_prompt_for_request(request)
        system_prompt = build_activity_generation_system_prompt()
        errors: list[str] = []
        attempts = max(self.max_retries, 0) + 1

        for _attempt in range(1, attempts + 1):
            try:
                response = self.provider.generate_structured(
                    prompt,
                    response_model,
                    system_prompt=system_prompt,
                    temperature=0.2,
                    max_tokens=1200,
                )
                if request.activity_type == ActivityType.MCQ:
                    generated = _mcq_activity_from_ai(request, response, self.provider, prompt_version)
                else:
                    generated = _cloze_activity_from_ai(request, response, self.provider, prompt_version)
                return _generated_result(
                    request,
                    generated,
                    round_name="5G-3",
                    generation_strategy=ActivityGenerationStrategy.AI,
                    llm_status="applied",
                    attempts=len(errors) + 1,
                )
            except (LLMProviderError, ValidationError, ActivityGenerationError) as exc:
                errors.append(type(exc).__name__)

        return ActivityGenerationResult(
            request=request,
            generated_activity=None,
            status="generation_failed",
            messages=["AI activity generation failed closed after bounded retry."],
            metadata={
                "round": "5G-3",
                "generation_contract_version": GENERATION_CONTRACT_VERSION,
                "generation_strategy": ActivityGenerationStrategy.AI.value,
                "llm": "failed",
                "ai": "failed",
                "provider": self.provider.provider_name,
                "model": self.provider.model_name,
                "prompt_version": prompt_version,
                "attempts": attempts,
                "errors": errors,
                "persistence": "not_applied",
                "payload_persistence": "not_applied",
            },
        )


class CompositeActivityGenerator(ActivityGenerator):
    def __init__(self, *, deterministic: ActivityGenerator, ai: ActivityGenerator):
        self.deterministic = deterministic
        self.ai = ai

    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        if request.activity_type == ActivityType.CLOZE and _is_video_learning_request(request):
            return self.deterministic.generate(request)
        if request.activity_type in DETERMINISTIC_ACTIVITY_TYPES:
            return self.deterministic.generate(request)
        if request.activity_type in AI_ACTIVITY_TYPES:
            return self.ai.generate(request)
        return _deferred_result(request, f"No generator exists for {request.activity_type.value}.")


class ActivityGenerationService:
    def __init__(
        self,
        *,
        sessions: LearningSessionRepository,
        activities: SessionActivityRepository,
        learning_objects: LearningObjectRepository,
        concepts: ConceptRepository,
        transcript_segments: TranscriptSegmentRepository,
        transcripts: VideoTranscriptRepository,
        videos: VideoRepository | None = None,
        translations: SegmentTranslationRepository | None = None,
        romanizations: SegmentRomanizationRepository | None = None,
        language_preferences: UserLanguagePreferenceRepository | None = None,
        registry: ActivityCapabilityRegistry | None = None,
        generator: ActivityGenerator | None = None,
    ):
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.transcript_segments = transcript_segments
        self.transcripts = transcripts
        self.videos = videos
        self.translations = translations
        self.romanizations = romanizations
        self.language_preferences = language_preferences
        self.registry = registry or ActivityCapabilityRegistry()
        self.generator = generator or DeterministicActivityGenerator()

    def build_request(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityGenerationRequest:
        activity = self._get_authorized_activity(current_user, session_activity_id)
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        if activity.learning_object_id is None:
            raise ActivityGenerationError("SessionActivity is not grounded to a LearningObject")
        learning_object = self.learning_objects.get_by_id(activity.learning_object_id)
        if learning_object is None:
            raise ActivityGenerationError("LearningObject not found for SessionActivity")
        concept_id = activity.concept_id or learning_object.concept_id
        if activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise ActivityGenerationError("SessionActivity concept does not match LearningObject concept")
        concept = self.concepts.get_by_id(concept_id)
        if concept is None:
            raise ActivityGenerationError("Concept not found for SessionActivity")
        if _normalize_language(concept.language_code) != _normalize_language(session.language_code):
            raise ActivityGenerationError("Session language does not match Concept language")
        transcript_segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
        transcript = self.transcripts.get_by_id(transcript_segment.transcript_id) if transcript_segment else None
        if transcript_segment is None:
            raise ActivityGenerationError("TranscriptSegment not found for SessionActivity")
        if transcript is None:
            raise ActivityGenerationError("VideoTranscript not found for SessionActivity")
        if _normalize_language(transcript.language_code) != _normalize_language(session.language_code):
            raise ActivityGenerationError("Session language does not match VideoTranscript language")
        video = self.videos.get_by_id(learning_object.video_id) if self.videos is not None else None
        audio_context = resolve_source_audio_context(
            learning_object=learning_object,
            segment=transcript_segment,
            transcript=transcript,
            video=video,
        )
        capability = self.registry.resolve(
            activity.activity_type,
            video_learning=(
                session.type == "practice" and isinstance(session.goal, dict)
                and session.goal.get("origin") == "video_learning"
            ),
        )
        support_language_code = None
        translation_language_code = session.language_code
        if activity.activity_type in {ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD}:
            if self.language_preferences is None:
                raise ActivityGenerationError("Trusted learner language profile is required for semantic text generation")
            preference = self.language_preferences.get_by_language_for_user(
                user_id=current_user.id,
                language_code=session.language_code,
            )
            if preference is None or not _normalize_language(preference.support_language_code or ""):
                raise ActivityGenerationError("Trusted support language is required for semantic text generation")
            if _normalize_language(preference.language_code) != _normalize_language(session.language_code):
                raise ActivityGenerationError("Learner language profile does not match Session language")
            support_language_code = _normalize_language(preference.support_language_code or "")
            translation_language_code = support_language_code
        translation = (
            self.translations.get_by_segment_language(
                learning_object.transcript_segment_id,
                translation_language_code,
            )
            if self.translations is not None
            else None
        )
        romanizations = (
            self.romanizations.list_for_segment(learning_object.transcript_segment_id)
            if self.romanizations is not None
            else []
        )
        context = GenerationContext(
            user_id=current_user.id,
            session=session,
            session_activity=activity,
            learning_object=learning_object,
            concept=concept,
            video=video,
            transcript_segment=transcript_segment,
            transcript=transcript,
            translation=translation,
            support_language_code=support_language_code,
            romanizations=romanizations,
            evidence_policy=capability.evidence_policy,
            audio_context=audio_context,
        )
        return ActivityGenerationRequest(
            user_id=current_user.id,
            session_activity_id=activity.id,
            activity_type=activity.activity_type,
            language_code=session.language_code,
            learning_object_id=learning_object.id,
            concept_id=concept.id,
            context=context,
            capability=capability,
        )

    def inspect(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityGenerationResult:
        request = self.build_request(current_user, session_activity_id)
        return ActivityGenerationResult(
            request=request,
            generated_activity=None,
            status="not_generated",
            messages=["Planner activity generation can inspect trusted context without persisting generated content."],
            metadata={
                "round": "5G-3",
                "generation_contract_version": GENERATION_CONTRACT_VERSION,
                "capability_status": request.capability.status.value,
                "persistence": "not_applied",
                "llm": "available_for_mcq_cloze" if request.activity_type in AI_ACTIVITY_TYPES else "not_applied",
                "exercise_generation": "available_via_generate" if request.activity_type in AI_ACTIVITY_TYPES else "not_applied",
                "evidence_policy_activity_type": request.capability.evidence_policy.activity_type.value,
                "produces_evidence": request.capability.evidence_policy.produces_evidence,
            },
        )

    def generate(self, current_user: CurrentUser, session_activity_id: UUID) -> ActivityGenerationResult:
        request = self.build_request(current_user, session_activity_id)
        return self.generator.generate(request)

    def _get_authorized_activity(self, current_user: CurrentUser, session_activity_id: UUID) -> SessionActivity:
        activity = self.activities.get_by_id(session_activity_id)
        if activity is None:
            raise ActivityGenerationError("SessionActivity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        return activity


def _normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()


def _is_video_learning_request(request: ActivityGenerationRequest) -> bool:
    session = request.context.session
    return (session.type == "practice" and isinstance(session.goal, dict)
            and session.goal.get("origin") == "video_learning")


def _generated_result(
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


def _deferred_result(request: ActivityGenerationRequest, reason: str) -> ActivityGenerationResult:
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
    segment = _required_segment(request)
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
    segment = _required_segment(request)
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
    segment = _required_segment(request)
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
    segment = _required_segment(request)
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
    segment = _required_segment(request)
    learning_object = request.context.learning_object
    concept = request.context.concept
    target_text = " ".join(learning_object.evidence_text.strip().split())
    if not target_text or not _contains_text(segment.text, target_text):
        raise ActivityGenerationError("TRANSLATION target span is not grounded in the selected occurrence")
    response_language = _normalize_language(request.context.support_language_code or "")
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
    segment = _required_segment(request)
    learning_object = request.context.learning_object
    concept = request.context.concept
    target_expression = " ".join(concept.canonical_text.strip().split())
    if not target_expression:
        raise ActivityGenerationError("Trusted canonical production form is required for SENTENCE_BUILD")
    occurrence_text = " ".join(learning_object.evidence_text.strip().split())
    if not occurrence_text or not _contains_text(segment.text, occurrence_text):
        raise ActivityGenerationError("SENTENCE_BUILD occurrence is not grounded in the selected source")
    learning_language = _normalize_language(request.language_code)
    support_language = _normalize_language(request.context.support_language_code or "")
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
        _normalize_language(support_language),
        "Write your own sentence using the expression below.",
    )


def _required_segment(request: ActivityGenerationRequest):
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
        "audio_context_provenance_version": audio_context.provenance_version if audio_context else None,
        "evidence_policy": request.capability.evidence_policy.model_dump(mode="json"),
    }


def _trusted_contextual_meaning(request: ActivityGenerationRequest, response_language: str) -> str:
    diagnostics = request.context.learning_object.raw_ai_diagnostics or {}
    enrichment = diagnostics.get("enrichment") if isinstance(diagnostics, dict) else None
    if not isinstance(enrichment, dict):
        raise ActivityGenerationError("Trusted support-language contextual meaning is required")
    if _normalize_language(enrichment.get("source_language_code") or "") != _normalize_language(request.language_code):
        raise ActivityGenerationError("Contextual meaning source language does not match Session language")
    if _normalize_language(enrichment.get("target_language_code") or "") != response_language:
        raise ActivityGenerationError("Contextual meaning does not match trusted support language")
    meaning = " ".join(str(enrichment.get("contextual_meaning") or "").strip().split())
    if not meaning:
        raise ActivityGenerationError("Trusted support-language contextual meaning is required")
    return meaning


def _ai_prompt_for_request(request: ActivityGenerationRequest):
    context = request.context
    segment = _required_segment(request)
    source_language = context.transcript.language_code if context.transcript else request.language_code
    prompt_kwargs = {
        "source_language": source_language,
        "target_language": request.language_code,
        "concept_type": context.concept.type.value,
        "concept_canonical_text": context.concept.canonical_text,
        "concept_sense_key": context.concept.sense_key,
        "evidence_text": context.learning_object.evidence_text,
        "source_segment": segment.text,
        "previous_context": context.learning_object.previous_context,
        "next_context": context.learning_object.next_context,
        "translation": context.translation.text if context.translation else None,
        "romanizations": [item.text for item in context.romanizations],
    }
    if request.activity_type == ActivityType.MCQ:
        return (
            build_mcq_activity_prompt(**prompt_kwargs),
            ACTIVITY_GENERATION_MCQ_PROMPT_VERSION,
            LLMMCQActivity,
        )
    if request.activity_type == ActivityType.CLOZE:
        return (
            build_cloze_activity_prompt(**prompt_kwargs),
            ACTIVITY_GENERATION_CLOZE_PROMPT_VERSION,
            LLMClozeActivity,
        )
    raise ActivityGenerationError(f"No AI prompt is defined for {request.activity_type.value}")


def _mcq_activity_from_ai(
    request: ActivityGenerationRequest,
    response: LLMMCQActivity,
    provider: LLMProvider,
    prompt_version: str,
) -> GeneratedActivity:
    correct_option_text = response.options[response.correct_option]
    prompt_payload = {
        "activity_kind": "mcq",
        "question": response.question,
        "options": response.options,
        "explanation": response.explanation,
        "source": _source_payload(request, response.source_span),
    }
    expected_response_payload = {
        "correct_option": response.correct_option,
        "correct_option_text": correct_option_text,
        "source": "llm_proposed_structural_output",
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=prompt_payload,
        expected_response_payload=expected_response_payload,
        provenance=_ai_provenance(request, provider, prompt_version),
        generation_strategy=ActivityGenerationStrategy.AI,
        generation_version=AI_GENERATION_VERSION,
        status="generated",
    )


def _cloze_activity_from_ai(
    request: ActivityGenerationRequest,
    response: LLMClozeActivity,
    provider: LLMProvider,
    prompt_version: str,
) -> GeneratedActivity:
    _validate_cloze_traceability(request, response)
    prompt_payload = {
        "activity_kind": "cloze",
        "original_source_text": response.original_source_text,
        "cloze_text": response.cloze_text,
        "target_span": response.target_span,
        "explanation": response.explanation,
        "source": _source_payload(request, response.source_span),
    }
    expected_response_payload = {
        "answer": response.expected_answer,
        "target_span": response.target_span,
        "source": "llm_proposed_structural_output",
    }
    return GeneratedActivity(
        session_activity_id=request.session_activity_id,
        activity_type=request.activity_type,
        prompt_payload=prompt_payload,
        expected_response_payload=expected_response_payload,
        provenance=_ai_provenance(request, provider, prompt_version),
        generation_strategy=ActivityGenerationStrategy.AI,
        generation_version=AI_GENERATION_VERSION,
        status="generated",
    )


def _source_payload(request: ActivityGenerationRequest, source_span: str) -> dict:
    segment = request.context.transcript_segment
    learning_object = request.context.learning_object
    return {
        "learning_object_id": str(learning_object.id),
        "concept_id": str(request.context.concept.id),
        "transcript_segment_id": str(segment.id) if segment else None,
        "video_id": str(learning_object.video_id),
        "start_ms": learning_object.start_ms,
        "end_ms": learning_object.end_ms,
        "source_span": source_span,
    }


def _ai_provenance(request: ActivityGenerationRequest, provider: LLMProvider, prompt_version: str) -> dict:
    base = _source_payload(request, source_span="")
    return {
        "generation_strategy": ActivityGenerationStrategy.AI.value,
        "generation_version": AI_GENERATION_VERSION,
        "provider": provider.provider_name,
        "model": provider.model_name,
        "prompt_version": prompt_version,
        "source_learning_object_id": base["learning_object_id"],
        "source_concept_id": base["concept_id"],
        "source_transcript_segment_id": base["transcript_segment_id"],
        "source_video_id": base["video_id"],
        "language_code": request.language_code,
        "evidence_policy": request.capability.evidence_policy.model_dump(mode="json"),
    }


def _validate_cloze_traceability(request: ActivityGenerationRequest, response: LLMClozeActivity) -> None:
    trusted_source = _required_segment(request).text
    trusted_evidence = request.context.learning_object.evidence_text
    trusted_texts = [trusted_source, trusted_evidence]
    if "______" not in response.cloze_text:
        raise ActivityGenerationError("CLOZE output must contain a blank marker")
    if not any(_contains_text(text, response.original_source_text) for text in trusted_texts):
        raise ActivityGenerationError("CLOZE original source text is not traceable to trusted source")
    if not _contains_text(response.original_source_text, response.target_span):
        raise ActivityGenerationError("CLOZE target span is not traceable to original source text")
    if _normalize_text(response.expected_answer) != _normalize_text(response.target_span):
        raise ActivityGenerationError("CLOZE expected answer must match target span in Round 5G-3")


def _contains_text(haystack: str, needle: str) -> bool:
    return _normalize_text(needle) in _normalize_text(haystack)


def _normalize_text(value: str) -> str:
    return " ".join((value or "").casefold().split())

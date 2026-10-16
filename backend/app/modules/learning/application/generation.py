from uuid import UUID

from pydantic import ValidationError

from app.modules.learning.domain.activity import (
    ActivityCapabilityStatus,
    ActivityGenerationRequest,
    ActivityGenerationResult,
    ActivityGenerationStrategy,
    GeneratedActivity,
    GenerationContext,
    LLMClozeActivity,
    LLMMCQActivity,
)
from app.modules.identity.contracts import CurrentUser
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import SessionActivity
from app.modules.learning.domain.audio_context import resolve_source_audio_context
from app.modules.learning.application.prompts import (
    ACTIVITY_GENERATION_CLOZE_PROMPT_VERSION,
    ACTIVITY_GENERATION_MCQ_PROMPT_VERSION,
    build_activity_generation_system_prompt,
    build_cloze_activity_prompt,
    build_mcq_activity_prompt,
)
from app.platform.llm.port import LLMProvider, LLMProviderError
from app.modules.learning.domain.activity_builders import (
    AI_ACTIVITY_TYPES,
    VIDEO_PRACTICE_ORIGINS,
    ActivityCapabilityRegistry,
    ActivityGenerationError,
    ActivityGenerator,
    DeterministicActivityGenerator,
    GENERATION_CONTRACT_VERSION,
    contains_text,
    deferred_result,
    generated_result,
    is_video_learning_request,
    normalize_language,
    normalize_text,
    required_segment,
)
from app.modules.learning.application.ports import (
    ConceptReader,
    LanguagePreferenceReader,
    LearningObjectReader,
    LearningSessionReader,
    SegmentRomanizationReader,
    SegmentTranslationReader,
    SessionActivityReader,
    TranscriptSegmentReader,
    VideoReader,
    VideoTranscriptReader,
)



AI_GENERATION_VERSION = "5g3-llm"


# Default mirrors Settings.AI_ACTIVITY_GENERATION_MAX_RETRIES; production wiring passes the configured value.
DEFAULT_AI_GENERATION_MAX_RETRIES = 2


class AIActivityGenerator(ActivityGenerator):
    def __init__(self, *, provider: LLMProvider, max_retries: int | None = None):
        self.provider = provider
        self.max_retries = max_retries if max_retries is not None else DEFAULT_AI_GENERATION_MAX_RETRIES

    def generate(self, request: ActivityGenerationRequest) -> ActivityGenerationResult:
        if request.activity_type not in AI_ACTIVITY_TYPES:
            return deferred_result(request, f"No Round 5G-3 AI generator exists for {request.activity_type.value}.")
        if request.activity_type == ActivityType.CLOZE and is_video_learning_request(request):
            return deferred_result(request, "Video CLOZE requires the exact-occurrence deterministic generator.")
        if request.capability.status != ActivityCapabilityStatus.SUPPORTED:
            return deferred_result(request, f"Generation capability is {request.capability.status.value}.")

        required_segment(request)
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
                return generated_result(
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


class ActivityGenerationService:
    def __init__(
        self,
        *,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader,
        transcript_segments: TranscriptSegmentReader,
        transcripts: VideoTranscriptReader,
        videos: VideoReader | None = None,
        translations: SegmentTranslationReader | None = None,
        romanizations: SegmentRomanizationReader | None = None,
        language_preferences: LanguagePreferenceReader | None = None,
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
        if normalize_language(concept.language_code) != normalize_language(session.language_code):
            raise ActivityGenerationError("Session language does not match Concept language")
        transcript_segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
        transcript = self.transcripts.get_by_id(transcript_segment.transcript_id) if transcript_segment else None
        if transcript_segment is None:
            raise ActivityGenerationError("TranscriptSegment not found for SessionActivity")
        if transcript is None:
            raise ActivityGenerationError("VideoTranscript not found for SessionActivity")
        if normalize_language(transcript.language_code) != normalize_language(session.language_code):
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
                and session.goal.get("origin") in VIDEO_PRACTICE_ORIGINS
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
            if preference is None or not normalize_language(preference.support_language_code or ""):
                raise ActivityGenerationError("Trusted support language is required for semantic text generation")
            if normalize_language(preference.language_code) != normalize_language(session.language_code):
                raise ActivityGenerationError("Learner language profile does not match Session language")
            support_language_code = normalize_language(preference.support_language_code or "")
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

    def authorized_activity(self, current_user: CurrentUser, session_activity_id: UUID) -> SessionActivity:
        """The activity when it belongs to a session of the authenticated user."""
        return self._get_authorized_activity(current_user, session_activity_id)

    def _get_authorized_activity(self, current_user: CurrentUser, session_activity_id: UUID) -> SessionActivity:
        activity = self.activities.get_by_id(session_activity_id)
        if activity is None:
            raise ActivityGenerationError("SessionActivity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise ActivityGenerationError("SessionActivity does not belong to the authenticated user")
        return activity


def _ai_prompt_for_request(request: ActivityGenerationRequest):
    context = request.context
    segment = required_segment(request)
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
    trusted_source = required_segment(request).text
    trusted_evidence = request.context.learning_object.evidence_text
    trusted_texts = [trusted_source, trusted_evidence]
    if "______" not in response.cloze_text:
        raise ActivityGenerationError("CLOZE output must contain a blank marker")
    if not any(contains_text(text, response.original_source_text) for text in trusted_texts):
        raise ActivityGenerationError("CLOZE original source text is not traceable to trusted source")
    if not contains_text(response.original_source_text, response.target_span):
        raise ActivityGenerationError("CLOZE target span is not traceable to original source text")
    if normalize_text(response.expected_answer) != normalize_text(response.target_span):
        raise ActivityGenerationError("CLOZE expected answer must match target span in Round 5G-3")



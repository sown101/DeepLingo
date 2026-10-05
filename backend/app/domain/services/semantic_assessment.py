from __future__ import annotations

import logging
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.platform.config import settings
from app.domain.models.activity_policy import DeterministicAssessment
from app.domain.models.activity_generation import ProductionSemanticTarget, TranslationSemanticTarget
from app.modules.identity.contracts import CurrentUser
from app.domain.models.learner import ActivityType, AssessmentResult, Attempt, Evidence, SessionActivity
from app.domain.models.semantic_assessment import LLMSemanticAssessment, SemanticAssessmentVerdict
from app.domain.models.semantic_evidence import SemanticEvidenceStatus
from app.domain.services.activity_evidence_policy import ASSESSMENT_SCORE_FIELD_BY_DIMENSION, resolve_activity_policy
from app.domain.services.deterministic_assessment import MATERIALIZED_ACTIVITY_STATUS, _safe_attempt_for_response
from app.domain.services.semantic_evidence_policy import SemanticEvidencePolicy
from app.repositories.v3.assessments import AssessmentRepository
from app.repositories.v3.attempts import AttemptRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.services.ai.prompts import (
    PRODUCTION_SEMANTIC_ASSESSMENT_PROMPT_VERSION,
    SEMANTIC_ASSESSMENT_PROMPT_VERSION,
    build_semantic_assessment_prompt,
    build_semantic_assessment_system_prompt,
    production_semantic_assessment_instructions,
)
from app.platform.llm.port import LLMProvider, LLMProviderError, LLMProviderFailureCategory


logger = logging.getLogger(__name__)
SEMANTIC_ASSESSMENT_VERSION = "5g8b-semantic-assessment"
SEMANTIC_ACTIVITY_TYPES = {ActivityType.RECALL, ActivityType.TRANSLATION, ActivityType.SENTENCE_BUILD}
UNSUPPORTED_SEMANTIC_ACTIVITY_TYPES = {
    ActivityType.SPEAKING,
    ActivityType.SHADOWING,
    ActivityType.ROLEPLAY,
}
FORBIDDEN_LLM_OUTPUT_KEYS = {
    "user_id",
    "session_id",
    "session_activity_id",
    "activity_id",
    "attempt_id",
    "concept_id",
    "learning_object_id",
    "expected_answer",
    "expected_response",
    "reference_translation",
    "mastery",
    "skill",
    "skill_state",
    "review_state",
    "fsrs",
    "relevance",
    "priority",
}


class SemanticAssessmentError(ValueError):
    pass


class SemanticAssessmentLeakageError(SemanticAssessmentError):
    pass


class SemanticAssessmentService:
    def __init__(
        self,
        *,
        attempts: AttemptRepository,
        assessments: AssessmentRepository,
        sessions: LearningSessionRepository,
        activities: SessionActivityRepository,
        learning_objects: LearningObjectRepository,
        concepts: ConceptRepository,
        transcript_segments: TranscriptSegmentRepository,
        provider: LLMProvider,
        transcripts: VideoTranscriptRepository | None = None,
        max_retries: int | None = None,
    ):
        self.attempts = attempts
        self.assessments = assessments
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.transcript_segments = transcript_segments
        self.transcripts = transcripts
        self.provider = provider
        self.max_retries = max_retries if max_retries is not None else settings.AI_SEMANTIC_ASSESSMENT_MAX_RETRIES

    def assess_attempt(self, current_user: CurrentUser, attempt_id: UUID) -> AssessmentResult:
        context = self._context(current_user, attempt_id)
        response_attempt = _safe_attempt_for_response(context.attempt)
        existing_assessment = self.assessments.get_first_for_attempt(context.attempt.id)
        if existing_assessment:
            return AssessmentResult(
                attempt=response_attempt,
                assessment=existing_assessment,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing semantic assessment reused."],
            )
        if context.activity.activity_type not in SEMANTIC_ACTIVITY_TYPES:
            reason = (
                "Semantic text assessment is not supported for this activity type."
                if context.activity.activity_type in UNSUPPORTED_SEMANTIC_ACTIVITY_TYPES
                else "Activity type does not have a semantic assessment policy."
            )
            return AssessmentResult(
                attempt=response_attempt,
                assessment=None,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="unsupported",
                messages=[reason],
            )

        semantic_target = _semantic_target(context)
        if not semantic_target:
            return AssessmentResult(
                attempt=response_attempt,
                assessment=None,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="unsupported",
                messages=["Trusted semantic target is not available for this activity."],
            )
        learner_response = _learner_response(context.attempt)
        if not learner_response:
            raise SemanticAssessmentError("Attempt response is not valid for semantic assessment")

        llm_result = self._call_provider(context, semantic_target, learner_response)
        if llm_result.verdict == SemanticAssessmentVerdict.UNCERTAIN:
            return self._persist_uncertain(context, response_attempt, llm_result)
        return self._persist_assessed(context, response_attempt, llm_result)

    def _context(self, current_user: CurrentUser, attempt_id: UUID) -> "_SemanticAssessmentContext":
        attempt = self.attempts.get_for_user(attempt_id=attempt_id, user_id=current_user.id)
        if attempt is None:
            raise SemanticAssessmentError("Attempt not found for current user")
        if attempt.id is None:
            raise SemanticAssessmentError("Attempt is missing persistent identity")
        activity = self.activities.get_by_id(attempt.activity_id)
        if activity is None:
            raise SemanticAssessmentError("Activity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise SemanticAssessmentError("Activity does not belong to current user")
        if activity.status != MATERIALIZED_ACTIVITY_STATUS or not activity.prompt_payload:
            raise SemanticAssessmentError("Activity is not materialized for assessment")
        if activity.learning_object_id is None:
            raise SemanticAssessmentError("Activity is not grounded to a LearningObject")
        learning_object = self.learning_objects.get_by_id(activity.learning_object_id)
        if learning_object is None:
            raise SemanticAssessmentError("LearningObject not found for activity")
        concept_id = activity.concept_id or learning_object.concept_id
        if activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise SemanticAssessmentError("Activity concept does not match LearningObject concept")
        concept = self.concepts.get_by_id(concept_id)
        if concept is None:
            raise SemanticAssessmentError("Concept not found for activity")
        segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
        if segment is None:
            raise SemanticAssessmentError("TranscriptSegment not found for activity")
        transcript = self.transcripts.get_by_id(segment.transcript_id) if self.transcripts else None
        _validate_trusted_language_context(session=session, concept=concept, transcript=transcript)
        _validate_trusted_source_context(segment=segment, learning_object=learning_object)
        return _SemanticAssessmentContext(
            user_id=current_user.id,
            attempt=attempt,
            activity=activity,
            session=session,
            learning_object=learning_object,
            concept=concept,
            transcript_segment=segment,
            transcript=transcript,
        )

    def _call_provider(
        self,
        context: "_SemanticAssessmentContext",
        semantic_target: str | dict[str, Any],
        learner_response: str,
    ) -> LLMSemanticAssessment:
        prompt = _prompt(context, semantic_target, learner_response)
        system_prompt = build_semantic_assessment_system_prompt()
        errors: list[str] = []
        attempts = max(self.max_retries, 0) + 1
        for _ in range(attempts):
            try:
                result = self.provider.generate_structured(
                    prompt,
                    LLMSemanticAssessment,
                    system_prompt=system_prompt,
                    temperature=0,
                    max_tokens=900,
                )
                _validate_llm_result(
                    result,
                    sensitive_texts=[*_semantic_target_sensitive_texts(semantic_target), _reference_translation(context.activity)],
                )
                return result
            except (LLMProviderError, ValidationError, SemanticAssessmentError) as exc:
                category = _semantic_failure_category(exc)
                errors.append(category)
                logger.warning(
                    "semantic_assessment_attempt_failed category=%s provider=%s model=%s activity_type=%s prompt_version=%s",
                    category,
                    getattr(self.provider, "provider_name", "unknown"),
                    getattr(self.provider, "model_name", "unknown"),
                    context.activity.activity_type.value,
                    _semantic_prompt_version(context.activity.activity_type),
                )
                if isinstance(exc, LLMProviderError) and exc.category in {
                    LLMProviderFailureCategory.CONFIGURATION,
                    LLMProviderFailureCategory.INCOMPATIBLE_RESPONSE,
                }:
                    break
        raise SemanticAssessmentError("semantic_assessment_failed:" + ",".join(errors))

    def _persist_assessed(
        self,
        context: "_SemanticAssessmentContext",
        response_attempt: Attempt,
        llm_result: LLMSemanticAssessment,
    ) -> AssessmentResult:
        policy = resolve_activity_policy(context.activity.activity_type)
        semantic_assessment = _semantic_assessment(context.activity.activity_type, llm_result)
        assessment_id = uuid4()
        evidence_decision = SemanticEvidencePolicy().decide(
            activity_type=context.activity.activity_type,
            assessment=semantic_assessment,
            user_id=context.user_id,
            attempt_id=context.attempt.id,
            assessment_id=assessment_id,
            activity_id=context.activity.id,
            concept_id=context.concept.id,
            learning_object_id=context.learning_object.id,
        )
        evidence = _evidence_from_decision(evidence_decision)
        write = self.assessments.insert_authoritative_for_attempt(
            _semantic_assessment_payload(
                assessment_id=assessment_id,
                attempt=context.attempt,
                policy=policy,
                assessment=semantic_assessment,
                evidence=evidence,
                evidence_decision=evidence_decision,
            )
        )
        if not write.created:
            return AssessmentResult(
                attempt=response_attempt,
                assessment=write.assessment,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing semantic assessment reused after authoritative attempt-level write."],
            )
        assessment = write.assessment
        return AssessmentResult(
            attempt=response_attempt,
            assessment=assessment,
            evidence=evidence,
            mastery=None,
            skill_contributions=[],
            skill_states=[],
            status="created",
            messages=[_semantic_evidence_message(evidence_decision)],
        )

    def _persist_uncertain(
        self,
        context: "_SemanticAssessmentContext",
        response_attempt: Attempt,
        llm_result: LLMSemanticAssessment,
    ) -> AssessmentResult:
        policy = resolve_activity_policy(context.activity.activity_type)
        semantic_assessment = _semantic_assessment(context.activity.activity_type, llm_result, score=None)
        assessment_id = uuid4()
        evidence_decision = SemanticEvidencePolicy().decide(
            activity_type=context.activity.activity_type,
            assessment=semantic_assessment,
            user_id=context.user_id,
            attempt_id=context.attempt.id,
            assessment_id=assessment_id,
            activity_id=context.activity.id,
            concept_id=context.concept.id,
            learning_object_id=context.learning_object.id,
        )
        evidence = _evidence_from_decision(evidence_decision)
        write = self.assessments.insert_authoritative_for_attempt(
            _semantic_assessment_payload(
                assessment_id=assessment_id,
                attempt=context.attempt,
                policy=policy,
                assessment=semantic_assessment,
                evidence=evidence,
                evidence_decision=evidence_decision,
            )
        )
        if not write.created:
            return AssessmentResult(
                attempt=response_attempt,
                assessment=write.assessment,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing semantic assessment reused after authoritative attempt-level write."],
            )
        assessment = write.assessment
        return AssessmentResult(
            attempt=response_attempt,
            assessment=assessment,
            evidence=evidence,
            mastery=None,
            skill_contributions=[],
            skill_states=[],
            status="uncertain",
            messages=["Semantic assessor returned uncertain; no mastery evidence was created."],
        )


def _semantic_assessment(
    activity_type: ActivityType,
    llm_result: LLMSemanticAssessment,
    *,
    score: float | None | object = ...,
) -> DeterministicAssessment:
    final_score = llm_result.score if score is ... else score
    return DeterministicAssessment(
        activity_type=activity_type,
        evaluator_type=f"semantic_{activity_type.value}",
        status="assessed" if llm_result.verdict != SemanticAssessmentVerdict.UNCERTAIN else "uncertain",
        correct=llm_result.verdict == SemanticAssessmentVerdict.CORRECT,
        score=final_score,
        confidence=llm_result.confidence,
        reason=_learner_safe_reason(llm_result),
        metadata={
            "assessment_version": SEMANTIC_ASSESSMENT_VERSION,
            "verdict": llm_result.verdict.value,
            "evidence_alignment": llm_result.evidence_alignment,
            "score_source": "validated_structured_llm_output",
            "confidence_source": "validated_structured_llm_output",
            "evidence": "not_created_without_policy_support",
        },
    )


def _semantic_assessment_payload(
    *,
    assessment_id: UUID,
    attempt: Attempt,
    policy,
    assessment: DeterministicAssessment,
    evidence: list[Evidence],
    evidence_decision,
) -> dict:
    policy_payload = policy.model_dump(mode="json")
    policy_payload["semantic_evidence_status"] = evidence_decision.status.value
    policy_payload["no_evidence_reason"] = (
        evidence_decision.no_evidence_reason.value if evidence_decision.no_evidence_reason else None
    )
    payload = {
        "id": str(assessment_id),
        "attempt_id": str(attempt.id),
        "assessor_type": "llm",
        "overall_score": assessment.score,
        "feedback": {
            "semantic": True,
            "policy": policy_payload,
            "assessment": assessment.model_dump(mode="json"),
            "evidence": [item.model_dump(mode="json") for item in evidence],
        },
    }
    for item in evidence:
        payload[ASSESSMENT_SCORE_FIELD_BY_DIMENSION[item.dimension]] = item.score
    return payload


def _evidence_from_decision(decision) -> list[Evidence]:
    if decision.status != SemanticEvidenceStatus.ACCEPTED:
        return []
    return [decision.to_evidence()]


def _semantic_evidence_message(decision) -> str:
    if decision.status == SemanticEvidenceStatus.ACCEPTED:
        return "Semantic assessment created with policy-approved evidence."
    return "Semantic assessment created without policy-approved evidence."


def _prompt(
    context: "_SemanticAssessmentContext",
    semantic_target: str | dict[str, Any],
    learner_response: str,
) -> str:
    source_language = context.transcript.language_code if context.transcript else context.session.language_code
    response_language = context.session.language_code
    if context.activity.activity_type == ActivityType.TRANSLATION and isinstance(semantic_target, dict):
        response_language = str(semantic_target.get("response_language") or "")
    if context.activity.activity_type == ActivityType.SENTENCE_BUILD and isinstance(semantic_target, dict):
        response_language = str(semantic_target.get("learning_language") or "")
    production_instructions = (
        production_semantic_assessment_instructions()
        if context.activity.activity_type == ActivityType.SENTENCE_BUILD
        else []
    )
    return build_semantic_assessment_prompt(
        activity_type=context.activity.activity_type.value,
        source_language=source_language,
        target_language=response_language,
        concept_type=context.concept.type.value,
        concept_canonical_text=context.concept.canonical_text,
        source_text=context.transcript_segment.text,
        learner_response=learner_response,
        semantic_target=semantic_target,
        previous_context=context.learning_object.previous_context,
        next_context=context.learning_object.next_context,
        reference_translation=_reference_translation(context.activity),
        required_constraints=_required_constraints(context.activity),
        prompt_version=_semantic_prompt_version(context.activity.activity_type),
        activity_specific_instructions=production_instructions,
    )


def _semantic_prompt_version(activity_type: ActivityType) -> str:
    if activity_type == ActivityType.SENTENCE_BUILD:
        return PRODUCTION_SEMANTIC_ASSESSMENT_PROMPT_VERSION
    return SEMANTIC_ASSESSMENT_PROMPT_VERSION


def _validate_trusted_language_context(*, session, concept, transcript) -> None:
    if not _clean_text(session.language_code):
        raise SemanticAssessmentError("Trusted session language is not available for semantic assessment")
    if not _clean_text(concept.language_code):
        raise SemanticAssessmentError("Trusted concept language is not available for semantic assessment")
    if transcript is not None and not _clean_text(transcript.language_code):
        raise SemanticAssessmentError("Trusted transcript language is not available for semantic assessment")


def _validate_trusted_source_context(*, segment, learning_object) -> None:
    if not _clean_text(segment.text):
        raise SemanticAssessmentError("Trusted transcript source text is not available for semantic assessment")
    if not _clean_text(learning_object.evidence_text):
        raise SemanticAssessmentError("Trusted LearningObject evidence text is not available for semantic assessment")


def _semantic_target(context: "_SemanticAssessmentContext") -> str | dict[str, Any] | None:
    activity = context.activity
    expected = activity.expected_response_payload or {}
    prompt = activity.prompt_payload or {}
    if activity.activity_type == ActivityType.TRANSLATION:
        raw = expected.get("semantic_target")
        if isinstance(raw, str) and raw.strip():
            # Historical semantic activities predate the structured 5J-1 rubric.
            return raw.strip()
        try:
            target = TranslationSemanticTarget.model_validate(raw)
        except ValidationError as exc:
            raise SemanticAssessmentError("Trusted TRANSLATION semantic target is invalid") from exc
        if (
            target.concept_id != context.concept.id
            or target.learning_object_id != context.learning_object.id
            or target.transcript_segment_id != context.transcript_segment.id
            or target.concept_sense_key != context.concept.sense_key
            or _normalize_text(target.target_text) != _normalize_text(context.learning_object.evidence_text)
            or _normalize_text(target.source_language) != _normalize_text(context.session.language_code)
        ):
            raise SemanticAssessmentError("Trusted TRANSLATION semantic target does not match source authority")
        if _normalize_text((activity.prompt_payload or {}).get("response_language")) != _normalize_text(
            target.response_language
        ):
            raise SemanticAssessmentError("Trusted TRANSLATION response language is inconsistent")
        return target.model_dump(mode="json")
    if activity.activity_type == ActivityType.SENTENCE_BUILD:
        raw = expected.get("semantic_target")
        if isinstance(raw, str) and raw.strip():
            # Compatibility for pre-foundation isolated tests. Generated 5K-1
            # activities always persist the structured production rubric.
            return raw.strip()
        compatibility_target = expected.get("expected_meaning")
        if raw is None and isinstance(compatibility_target, str) and compatibility_target.strip():
            return compatibility_target.strip()
        try:
            target = ProductionSemanticTarget.model_validate(raw)
        except ValidationError as exc:
            raise SemanticAssessmentError("Trusted SENTENCE_BUILD semantic target is invalid") from exc
        if (
            target.concept_id != context.concept.id
            or target.learning_object_id != context.learning_object.id
            or target.transcript_segment_id != context.transcript_segment.id
            or target.concept_sense_key != context.concept.sense_key
            or _normalize_text(target.canonical_target_expression)
            != _normalize_text(context.concept.canonical_text)
            or _normalize_text(target.occurrence_text)
            != _normalize_text(context.learning_object.evidence_text)
            or _normalize_text(target.source_occurrence)
            != _normalize_text(context.transcript_segment.text)
            or _normalize_text(target.learning_language)
            != _normalize_text(context.session.language_code)
        ):
            raise SemanticAssessmentError("Trusted SENTENCE_BUILD semantic target does not match source authority")
        if (
            _normalize_text(prompt.get("target_expression"))
            != _normalize_text(target.canonical_target_expression)
            or _normalize_text(prompt.get("meaning_hint")) != _normalize_text(target.contextual_meaning)
            or _normalize_text(prompt.get("response_language"))
            != _normalize_text(target.learning_language)
            or "source_text" in prompt
            or "source_occurrence" in prompt
        ):
            raise SemanticAssessmentError("Trusted SENTENCE_BUILD learner payload is inconsistent")
        return target.model_dump(mode="json")
    candidates = [
        expected.get("semantic_target"),
        expected.get("expected_meaning"),
        expected.get("meaning"),
        expected.get("reference_answer"),
        expected.get("reference_translation"),
        expected.get("translation"),
        expected.get("answer"),
        prompt.get("semantic_target"),
        prompt.get("intended_meaning"),
    ]
    target = next((str(item).strip() for item in candidates if isinstance(item, str) and item.strip()), None)
    return target


def _semantic_target_sensitive_texts(semantic_target: str | dict[str, Any]) -> list[str]:
    if isinstance(semantic_target, str):
        return [semantic_target]
    return [
        str(semantic_target[key])
        for key in [
            "contextual_meaning",
            "source_occurrence",
            "occurrence_text",
            "canonical_target_expression",
            "concept_sense_key",
        ]
        if isinstance(semantic_target.get(key), str)
    ]


def _reference_translation(activity: SessionActivity) -> str | None:
    expected = activity.expected_response_payload or {}
    for key in ["reference_translation", "translation"]:
        value = expected.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _required_constraints(activity: SessionActivity) -> list[str]:
    constraints = (activity.prompt_payload or {}).get("constraints")
    if not isinstance(constraints, list):
        return []
    return [str(item).strip() for item in constraints if str(item).strip()]


def _clean_text(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _learner_response(attempt: Attempt) -> str | None:
    payload = attempt.response_payload or {}
    for key in ["text", "answer", "translation", "sentence", "response"]:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _validate_llm_result(result: LLMSemanticAssessment, *, sensitive_texts: list[str | None] | None = None) -> None:
    payload = result.model_dump(mode="json")
    if _contains_forbidden_key(payload):
        raise SemanticAssessmentError("Semantic assessment output contains authority fields")
    if result.verdict == SemanticAssessmentVerdict.UNCERTAIN and result.confidence > 0.5:
        raise SemanticAssessmentError("Uncertain semantic assessment must have low confidence")
    if _reveals_sensitive_text(result, sensitive_texts or []):
        raise SemanticAssessmentLeakageError("Semantic assessment output reveals hidden answer context")


def _semantic_failure_category(exc: Exception) -> str:
    if isinstance(exc, LLMProviderError):
        return exc.category.value
    if isinstance(exc, ValidationError):
        return "schema_violation"
    if isinstance(exc, SemanticAssessmentLeakageError):
        return "leakage_violation"
    return "semantic_validation_failure"


def _contains_forbidden_key(value: Any) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in FORBIDDEN_LLM_OUTPUT_KEYS or _contains_forbidden_key(child):
                return True
    if isinstance(value, list):
        return any(_contains_forbidden_key(item) for item in value)
    return False


def _reveals_sensitive_text(result: LLMSemanticAssessment, sensitive_texts: list[str | None]) -> bool:
    visible_text = f"{result.rationale}\n{result.evidence_alignment}".casefold()
    for item in sensitive_texts:
        if not isinstance(item, str):
            continue
        text = " ".join(item.strip().split()).casefold()
        if len(text) >= 12 and text in visible_text:
            return True
    return False


def _learner_safe_reason(result: LLMSemanticAssessment) -> str:
    if result.verdict == SemanticAssessmentVerdict.UNCERTAIN:
        return "The response could not be assessed confidently against the trusted task."
    return result.rationale


class _SemanticAssessmentContext:
    def __init__(
        self,
        *,
        user_id: UUID,
        attempt: Attempt,
        activity: SessionActivity,
        session,
        learning_object,
        concept,
        transcript_segment,
        transcript,
    ):
        self.user_id = user_id
        self.attempt = attempt
        self.activity = activity
        self.session = session
        self.learning_object = learning_object
        self.concept = concept
        self.transcript_segment = transcript_segment
        self.transcript = transcript

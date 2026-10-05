from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_authenticated_user
from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.domain.models.assessment_feedback import (
    LearnerAssessmentFeedback,
    LearnerAssessmentOutcome,
    LearnerAssessmentStatus,
)
from app.modules.identity.contracts import CurrentUser
from app.domain.models.learner import AssessmentResult
from app.domain.services.mastery_update import MasteryEvidenceService, MasteryUpdateError
from app.domain.services.review_scheduler import ReviewScheduler
from app.repositories.v3.assessment_applications import AssessmentApplicationRepository
from app.repositories.v3.assessments import AssessmentRepository
from app.repositories.v3.attempts import AttemptRepository
from app.repositories.v3.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.repositories.v3.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.review_events import ReviewEventRepository
from app.repositories.v3.review_states import ReviewStateRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider

router = APIRouter()


def get_mastery_evidence_service() -> MasteryEvidenceService:
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return MasteryEvidenceService(
        attempts=AttemptRepository(supabase_service),
        assessments=AssessmentRepository(supabase_service),
        mastery=ConceptMasteryRepository(supabase_service),
        skill_states=LearnerSkillStateRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        semantic_provider=OpenAICompatibleLLMProvider(
            model_name=settings.AI_SEMANTIC_ASSESSMENT_MODEL or None,
        ),
        review_scheduler=ReviewScheduler(
            review_states=ReviewStateRepository(supabase_service),
            review_events=ReviewEventRepository(supabase_service),
        ),
        assessment_applications=AssessmentApplicationRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
    )


@router.post(
    "/learner/me/attempts/{attempt_id}/assess",
    response_model=LearnerAssessmentFeedback,
    response_model_exclude_none=True,
)
async def assess_attempt(
    attempt_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MasteryEvidenceService = Depends(get_mastery_evidence_service),
) -> LearnerAssessmentFeedback:
    try:
        result = service.assess_attempt(current_user, attempt_id)
        return _learner_assessment_feedback(result)
    except MasteryUpdateError as exc:
        raise HTTPException(status_code=_assess_attempt_status_code(str(exc)), detail=str(exc)) from exc


def _assess_attempt_status_code(detail: str) -> int:
    normalized = detail.casefold()
    if "not found" in normalized or "does not belong" in normalized:
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_422_UNPROCESSABLE_ENTITY


def _learner_assessment_feedback(result: AssessmentResult) -> LearnerAssessmentFeedback:
    assessment = result.assessment
    if assessment is None or assessment.overall_score is None:
        return LearnerAssessmentFeedback(
            status=LearnerAssessmentStatus.UNASSESSED,
            outcome=LearnerAssessmentOutcome.UNCERTAIN,
            feedback_text="Unable to assess confidently — try again.",
        )

    correct = None
    internal_result = assessment.feedback.get("assessment") if assessment.feedback else None
    if isinstance(internal_result, dict) and isinstance(internal_result.get("correct"), bool):
        correct = internal_result["correct"]

    feedback = assessment.feedback or {}
    is_semantic = feedback.get("semantic") is True
    if is_semantic:
        policy = feedback.get("policy") if isinstance(feedback.get("policy"), dict) else {}
        evidence_status = policy.get("semantic_evidence_status")
        internal_confidence = internal_result.get("confidence") if isinstance(internal_result, dict) else None
        if evidence_status != "accepted" or (
            isinstance(internal_confidence, (int, float)) and internal_confidence < 0.7
        ):
            return LearnerAssessmentFeedback(
                status=LearnerAssessmentStatus.UNASSESSED,
                outcome=LearnerAssessmentOutcome.UNCERTAIN,
                feedback_text="Unable to assess confidently — try again.",
            )
        if assessment.overall_score not in {0, 1}:
            return LearnerAssessmentFeedback(
                status=LearnerAssessmentStatus.ASSESSED,
                outcome=LearnerAssessmentOutcome.PARTIAL,
                correct=False,
                score=assessment.overall_score,
                feedback_text="Partly correct.",
            )

    outcome = LearnerAssessmentOutcome.CORRECT if correct is True else LearnerAssessmentOutcome.INCORRECT

    return LearnerAssessmentFeedback(
        status=LearnerAssessmentStatus.ASSESSED,
        outcome=outcome,
        correct=correct,
        score=assessment.overall_score,
        feedback_text=(
            "Correct."
            if correct is True
            else "Not quite."
            if correct is False
            else "Response assessed."
        ),
    )

"""Assessment module object graph and FastAPI dependency providers."""
from fastapi import Depends

from app.bootstrap.wiring.learning import get_activity_execution_service
from app.bootstrap.wiring.clients import service_client
from app.bootstrap.wiring.learner import get_word_targets_service
from app.bootstrap.wiring.review import build_review_scheduler
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.assessment.application.attempts import ActivityAttemptService
from app.modules.assessment.application.evidence_application import MasteryEvidenceService
from app.modules.assessment.infrastructure.assessment_applications import AssessmentApplicationRepository
from app.modules.assessment.infrastructure.assessments import AssessmentRepository
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository
from app.platform.config import settings
from app.platform.llm.lazy import LazyLLMProvider
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.learning_objects import (
    LearningObjectRepository,
)
from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
from app.modules.content.infrastructure.repositories.transcript_segments import (
    TranscriptSegmentRepository,
)
from app.modules.content.infrastructure.repositories.video_transcripts import (
    VideoTranscriptRepository,
)


def get_mastery_evidence_service() -> MasteryEvidenceService:
    """The semantic provider is built only when a free-text answer is graded; an MCQ with a stored
    answer key is graded without any AI configuration."""
    supabase_service = service_client()
    return MasteryEvidenceService(
        attempts=AttemptRepository(supabase_service),
        assessments=AssessmentRepository(supabase_service),
        mastery=ConceptMasteryRepository(supabase_service),
        skill_states=LearnerSkillStateRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        transcript_segments=TranscriptSegmentRepository(supabase_service),
        transcripts=VideoTranscriptRepository(supabase_service),
        semantic_provider=LazyLLMProvider(lambda: OpenAICompatibleLLMProvider(
            model_name=settings.AI_SEMANTIC_ASSESSMENT_MODEL or None,
        ), provider_name=OpenAICompatibleLLMProvider.provider_name),
        semantic_max_retries=settings.AI_SEMANTIC_ASSESSMENT_MAX_RETRIES,
        review_scheduler=build_review_scheduler(supabase_service),
        assessment_applications=AssessmentApplicationRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        recognition=get_word_targets_service(),
    )


def get_activity_attempt_service(
    execution_service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityAttemptService:
    supabase_service = service_client()
    return ActivityAttemptService(
        execution_service=execution_service,
        attempts=AttemptRepository(supabase_service),
    )


def get_activity_calendar_service():
    """Read-only practice calendar over the learner's own submitted Attempts."""
    from app.modules.assessment.application.activity_calendar import ActivityCalendarService
    return ActivityCalendarService(attempts=AttemptRepository(service_client()))

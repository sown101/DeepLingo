"""Assessment module object graph and FastAPI dependency providers."""
from fastapi import Depends

from app.bootstrap.wiring.activity import build_activity_service
from app.bootstrap.wiring.clients import service_client
from app.bootstrap.wiring.learner import get_word_targets_service
from app.bootstrap.wiring.learning import get_activity_execution_service
from app.bootstrap.wiring.review import build_review_scheduler
from app.modules.assessment.application.answers import ActivityAnswerService
from app.modules.assessment.infrastructure.attempts import AttemptRepository
from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
from app.modules.content.infrastructure.repositories.learning_objects import LearningObjectRepository
from app.modules.learning.application.execution import ExecutionDeliveryService
from app.modules.learning.infrastructure.learning_sessions import LearningSessionRepository
from app.modules.learning.infrastructure.session_activities import SessionActivityRepository


def get_activity_answer_service(
    execution_service: ExecutionDeliveryService = Depends(get_activity_execution_service),
) -> ActivityAnswerService:
    """Every answer is graded from the stored answer key; no AI configuration is involved."""
    supabase_service = service_client()
    return ActivityAnswerService(
        execution_service=execution_service,
        attempts=AttemptRepository(supabase_service),
        sessions=LearningSessionRepository(supabase_service),
        activities=SessionActivityRepository(supabase_service),
        learning_objects=LearningObjectRepository(supabase_service),
        concepts=ConceptRepository(supabase_service),
        review_scheduler=build_review_scheduler(supabase_service),
        rung=get_word_targets_service(),
        learning_log=build_activity_service(supabase_service),
    )


def get_activity_calendar_service():
    """Read-only practice calendar over the learner's own submitted Attempts."""
    from app.modules.assessment.application.activity_calendar import ActivityCalendarService
    from app.modules.learning.infrastructure.speaking_activity import SpeakingActivityRepository
    client = service_client()
    return ActivityCalendarService(attempts=AttemptRepository(client), speaking=SpeakingActivityRepository(client))

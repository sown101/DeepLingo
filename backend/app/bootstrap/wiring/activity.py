"""Composition of the learning log and study requests (activity module)."""
from app.bootstrap.wiring.clients import service_client
from app.modules.activity.application.service import ActivityService
from app.modules.activity.infrastructure.repositories import ActivityLogRepository, StudyRequestRepository


def build_activity_service(client) -> ActivityService:
    """The one ActivityService every flow records through."""
    log, requests = ActivityLogRepository(client), StudyRequestRepository(client)
    return ActivityService(log=log, requests=requests, record_with_closure=log.insert_and_close,
                           record_consented=log.insert_consented,
                           create_deduped=requests.create_deduped)


def get_activity_service() -> ActivityService:
    return build_activity_service(service_client())

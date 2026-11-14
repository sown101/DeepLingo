"""Composition of the learning log and study requests (activity module)."""
from app.bootstrap.wiring.clients import service_client
from app.modules.activity.application.service import ActivityService
from app.modules.activity.infrastructure.repositories import ActivityLogRepository, StudyRequestRepository


def build_activity_service(client) -> ActivityService:
    """The one ActivityService every flow records through."""
    return ActivityService(log=ActivityLogRepository(client), requests=StudyRequestRepository(client))


def get_activity_service() -> ActivityService:
    return build_activity_service(service_client())


class AgentActivityTools:
    """What the voice agent may do with the learning log: read a few short rows, and ask the learner to practise
    a grammar point or word again once the server has checked it exists for that language."""

    def __init__(self, service: ActivityService, *, grammar_points, concept_language):
        self.service = service
        self.grammar_points = grammar_points  # (language, support_language) -> set of approved point keys
        self.concept_language = concept_language  # concept id -> language code or None

    def recent(self, user_id, language_code: str, *, kind: str | None, limit: int) -> list[dict]:
        from app.modules.activity.domain.models import ACTIVITY_KINDS
        kinds = [kind] if kind in ACTIVITY_KINDS else None
        rows = self.service.recent(user_id, language_code=language_code, kinds=kinds, limit=limit)
        return [{"kind": row.kind, "outcome": row.outcome, "score": row.score,
                 "item": f"{row.item_type}:{row.item_id}" if row.item_type else None,
                 "when": row.occurred_at.isoformat(timespec="minutes")} for row in rows]

    def create_request(self, user_id, language_code: str, support_language_code: str | None, *, kind: str,
                       item_id: str, reason: str | None):
        if kind == "grammar_redo":
            exists = item_id in self.grammar_points(language_code, support_language_code or "vi")
        elif kind == "word_review":
            exists = self.concept_language(item_id) == language_code
        else:
            exists = False
        if not exists:
            return "invalid"
        _, created = self.service.create_study_request(user_id, language_code=language_code, kind=kind,
                                                       item_id=item_id, reason=reason, created_by="agent")
        return "created" if created else "exists"


def agent_activity_tools(client) -> AgentActivityTools:
    from uuid import UUID
    from app.modules.content.infrastructure.grammar_banks import GrammarBanks
    from app.modules.content.infrastructure.repositories.concepts import ConceptRepository
    banks, concepts = GrammarBanks(), ConceptRepository(client)

    def grammar_points(language: str, support: str) -> set[str]:
        return {point.key for bank in banks.for_language(language, support) for point in bank.points}

    def concept_language(item_id: str) -> str | None:
        try:
            concept = concepts.get_by_id(UUID(item_id))
        except ValueError:
            return None
        return concept.language_code if concept else None

    return AgentActivityTools(build_activity_service(client), grammar_points=grammar_points,
                              concept_language=concept_language)

"""Read due review cards in the requested learning language."""
from datetime import UTC, datetime


class ReviewReadiness:
    def __init__(self, states, concepts):
        self.states = states
        self.concepts = concepts

    def ready_count(self, user, *, language_code: str) -> int:
        rows = self.states.list_due_for_user(user_id=user.id, due_at=datetime.now(UTC), limit=50,
                                             language_code=language_code, eligible_only=True)
        ids = list(dict.fromkeys(row.concept_id for row in rows))
        if not ids:
            return 0
        in_language = {concept.id for concept in self.concepts.list_by_ids(ids) if concept.language_code == language_code}
        return sum(1 for row in rows if row.concept_id in in_language)

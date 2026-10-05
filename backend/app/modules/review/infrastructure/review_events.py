from uuid import UUID

from app.modules.review.domain.models import ReviewEvent, serialize_review_event_for_insert
from app.platform.persistence import V3Repository


class ReviewEventRepository(V3Repository):
    table_name = "review_events"

    def list_for_review_state(self, *, review_state_id: UUID, limit: int = 50) -> list[ReviewEvent]:
        result = (
            self.table()
            .select("*")
            .eq("review_state_id", str(review_state_id))
            .order("reviewed_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [ReviewEvent(**row) for row in (result.data or [])]

    def get_for_assessment(self, *, assessment_id: UUID) -> ReviewEvent | None:
        result = (
            self.table()
            .select("*")
            .eq("assessment_id", str(assessment_id))
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return ReviewEvent(**rows[0]) if rows else None

    def append(self, event: ReviewEvent) -> ReviewEvent:
        result = self.table().insert(serialize_review_event_for_insert(event)).execute()
        return ReviewEvent(**result.data[0])

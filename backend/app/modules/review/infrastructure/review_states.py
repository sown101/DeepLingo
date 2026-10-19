from datetime import datetime
from uuid import UUID

from app.modules.review.domain.models import (
    ReviewMode,
    ReviewState,
    initial_review_state,
    serialize_review_state_for_insert,
    serialize_review_state_for_update,
)
from app.platform.persistence import V3Repository


class ReviewStateRepository(V3Repository):
    table_name = "review_states"

    def get_for_user(
        self,
        *,
        user_id: UUID,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> ReviewState | None:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("concept_id", str(concept_id))
            .eq("review_mode", review_mode.value)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return ReviewState(**rows[0]) if rows else None

    def next_due_by_concept(self, *, user_id: UUID, concept_ids: list[UUID]) -> dict[UUID, datetime]:
        """The earliest due time over every review mode, per Concept (ADR-020 My words)."""
        if not concept_ids:
            return {}
        rows = (
            self.table().select("concept_id,due_at").eq("user_id", str(user_id))
            .in_("concept_id", [str(item) for item in dict.fromkeys(concept_ids)])
            .execute().data or []
        )
        due: dict[UUID, datetime] = {}
        for row in rows:
            if not row.get("due_at"):
                continue
            concept_id = UUID(str(row["concept_id"]))
            value = datetime.fromisoformat(str(row["due_at"]).replace("Z", "+00:00"))
            if concept_id not in due or value < due[concept_id]:
                due[concept_id] = value
        return due

    def list_due_schedule_for_user(self, *, user_id: UUID, until: datetime) -> list[tuple[datetime, ReviewMode]]:
        """Owner-scoped due dates and modes only (no FSRS parameters)."""
        result = (
            self.table()
            .select("due_at,review_mode")
            .eq("user_id", str(user_id))
            .lte("due_at", until.isoformat())
            .limit(20000)
            .execute()
        )
        return [
            (datetime.fromisoformat(row["due_at"]), ReviewMode(row["review_mode"]))
            for row in (result.data or [])
        ]

    def list_for_user_concepts(
        self,
        *,
        user_id: UUID,
        concept_ids: list[UUID],
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> list[ReviewState]:
        """The learner's states of one mode for these Concepts, in one read (M1 S5)."""
        if not concept_ids:
            return []
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .eq("review_mode", review_mode.value)
            .in_("concept_id", [str(concept_id) for concept_id in concept_ids])
            .execute()
        )
        return [ReviewState(**row) for row in (result.data or [])]

    def list_due_for_user(
        self,
        *,
        user_id: UUID,
        due_at: datetime,
        limit: int = 50,
    ) -> list[ReviewState]:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .lte("due_at", due_at.isoformat())
            .order("due_at")
            .limit(limit)
            .execute()
        )
        return [ReviewState(**row) for row in (result.data or [])]

    def list_available_for_user(
        self,
        *,
        user_id: UUID,
        due_at: datetime,
        limit: int = 50,
    ) -> list[ReviewState]:
        result = (
            self.table()
            .select("*")
            .eq("user_id", str(user_id))
            .lte("due_at", due_at.isoformat())
            .order("concept_id")
            .order("review_mode")
            .limit(limit)
            .execute()
        )
        return [ReviewState(**row) for row in (result.data or [])]

    def create_initial_for_user(
        self,
        *,
        user_id: UUID,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
        due_at: datetime | None = None,
    ) -> ReviewState:
        state = initial_review_state(
            user_id=user_id,
            concept_id=concept_id,
            review_mode=review_mode,
            due_at=due_at,
        )
        result = self.table().insert(serialize_review_state_for_insert(state)).execute()
        return ReviewState(**result.data[0])

    def update_scheduling_state(self, review_state: ReviewState) -> ReviewState:
        if review_state.id is None:
            raise ValueError("ReviewState update requires a persistent id")
        result = (
            self.table()
            .update(serialize_review_state_for_update(review_state))
            .eq("id", str(review_state.id))
            .eq("user_id", str(review_state.user_id))
            .eq("concept_id", str(review_state.concept_id))
            .eq("review_mode", review_state.review_mode.value)
            .execute()
        )
        return ReviewState(**result.data[0])

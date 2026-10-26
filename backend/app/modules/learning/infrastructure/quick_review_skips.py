"""M1 S7d: words the learner removed from Quick review ("Bỏ mục này"). Rows are written by
`v3.skip_quick_review_item`; the learner removes their own row to bring a word back."""
from __future__ import annotations

from uuid import UUID

from app.platform.persistence import V3Repository


class QuickReviewSkipRepository(V3Repository):
    table_name = "learner_quick_review_skips"

    def concept_ids(self, user_id: UUID) -> set[UUID]:
        rows = self.table().select("concept_id").eq("user_id", str(user_id)).execute().data or []
        return {UUID(str(row["concept_id"])) for row in rows}

    def remove(self, user_id: UUID, concept_id: UUID) -> None:
        self.table().delete().eq("user_id", str(user_id)).eq("concept_id", str(concept_id)).execute()

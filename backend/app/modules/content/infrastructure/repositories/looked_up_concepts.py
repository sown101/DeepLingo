"""M1 S7d: words a learner looked up, resolved to one dictionary sense (Quick review candidates, 90 days).
Service-role writes through `v3.record_looked_up_concept`, with an explicit learner filter on reads."""
from __future__ import annotations

from uuid import UUID

from app.platform.persistence import V3Repository

MAX_LISTED = 2000


class LookedUpConceptRepository(V3Repository):
    table_name = "learner_looked_up_concepts"

    def record(self, *, user_id: UUID, concept_id: UUID, source: str) -> None:
        self.client.rpc("record_looked_up_concept", {
            "p_user_id": str(user_id), "p_concept_id": str(concept_id), "p_source": source,
        }).execute()


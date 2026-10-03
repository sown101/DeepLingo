"""Persistence capability consumed by synchronous activity materialization."""
from typing import Protocol
from uuid import UUID

from app.domain.models.learner import SessionActivity


class ActivityMaterializationPort(Protocol):
    def materialize_if_absent(
        self, *, user_id: UUID, activity_id: UUID,
        prompt_payload: dict, expected_response_payload: dict | None,
    ) -> tuple[SessionActivity | None, bool]:
        """Return the durable winner and whether this call installed it."""
        ...

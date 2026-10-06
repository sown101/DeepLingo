"""Vendor-neutral, server-owned Content execution identity."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class StaleContentClaim(RuntimeError):
    """Ownership was lost; neither success nor failure may mutate content."""


@dataclass(frozen=True)
class ContentClaim:
    intent_id: UUID
    video_id: UUID
    stage: str
    generation: int
    token: UUID
    epoch: int
    lease_expires_at: datetime

    def __post_init__(self):
        if self.epoch < 1 or self.generation < 1:
            raise ValueError("Content claim requires positive epoch/generation")
        if self.stage not in {"transcript", "learning_preparation"}:
            raise ValueError("Unsupported Content execution stage")
        if self.lease_expires_at.tzinfo is None:
            raise ValueError("Content lease requires a timezone")

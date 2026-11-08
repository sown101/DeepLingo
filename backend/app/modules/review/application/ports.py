"""Ports the review module consumes.

Each Protocol lists only the methods review calls. bootstrap/wiring/review.py
passes the concrete repositories/services, which satisfy them structurally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.modules.review.domain.models import ReviewEvent, ReviewGrade, ReviewMode, ReviewState
from app.modules.review.domain.scheduling import FSRSTransition


# --- Review-owned persistence -------------------------------------------------

class ReviewStateStore(Protocol):
    def get_for_user(
        self,
        *,
        user_id: UUID,
        concept_id: UUID,
        review_mode: ReviewMode = ReviewMode.CONCEPT_TO_MEANING,
    ) -> ReviewState | None: ...

    def list_available_for_user(self, *, user_id: UUID, due_at: datetime, limit: int = 50) -> list[ReviewState]: ...


class ReviewScheduleReader(Protocol):
    """Due dates and modes of one learner's ReviewStates due before ``until``."""

    def list_due_schedule_for_user(self, *, user_id: UUID, until: datetime) -> list[tuple[datetime, ReviewMode]]: ...


class ReviewEventStore(Protocol):
    def list_for_review_state(self, *, review_state_id: UUID, limit: int = 50) -> list[ReviewEvent]: ...


class SchedulingAlgorithm(Protocol):
    """FSRS math lives only in the infrastructure FSRSAdapter."""

    def apply(self, *, review_state: ReviewState, grade: ReviewGrade,
              reviewed_at: datetime | None = None) -> FSRSTransition: ...

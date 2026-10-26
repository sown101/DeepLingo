from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.review.domain.models import (
    FSRSState,
    ReviewCandidate,
    ReviewCandidateList,
    ReviewCandidateStatus,
    ReviewMode,
    ReviewState,
)
from app.modules.review.application.ports import ConceptReader, ReviewStateStore
from app.modules.review.application.request_reads import ConceptPreloader


class ReviewCandidateError(ValueError):
    pass


class ReviewCandidateService:
    def __init__(
        self,
        *,
        review_states: ReviewStateStore,
        concepts: ConceptReader,
        now: datetime | None = None,
    ):
        self.review_states = review_states
        self.concepts = concepts
        self.now = now

    def list_candidates(
        self,
        current_user: CurrentUser,
        *,
        now: datetime | None = None,
        limit: int = 50,
    ) -> ReviewCandidateList:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        states = self.review_states.list_available_for_user(
            user_id=current_user.id,
            due_at=trusted_now,
            limit=limit,
        )
        if isinstance(self.concepts, ConceptPreloader):
            self.concepts.preload([state.concept_id for state in states])
        candidates = [
            candidate
            for state in states
            if (candidate := self.get_candidate_for_state(current_user, state, now=trusted_now)) is not None
        ]
        candidates.sort(key=lambda item: (str(item.concept_id), item.review_mode.value))
        return ReviewCandidateList(
            items=candidates,
            generated_at=trusted_now,
            metadata={
                "source": "v3.review_states",
                "candidate_persistence": "ephemeral",
                "ordering": "neutral_concept_id_review_mode",
                "ranking": "not_applied",
            },
        )

    def get_candidate_for_state(
        self,
        current_user: CurrentUser,
        state: ReviewState,
        *,
        now: datetime | None = None,
    ) -> ReviewCandidate | None:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        _validate_state_owner(current_user, state)
        if state.id is None:
            raise ReviewCandidateError("ReviewState is missing persistent identity")
        due_at = _aware_utc(state.due_at, field_name="due_at")
        concept = self.concepts.get_by_id(state.concept_id)
        if concept is None:
            raise ReviewCandidateError("Concept not found for ReviewState")
        language_code = (concept.language_code or "").strip().casefold()
        if not language_code:
            raise ReviewCandidateError("Concept language is not available for ReviewCandidate")
        if due_at > trusted_now:
            return None

        status = _candidate_status(state, due_at=due_at, now=trusted_now)
        overdue_by_seconds = (
            max(1, ceil((trusted_now - due_at).total_seconds()))
            if status == ReviewCandidateStatus.OVERDUE
            else 0
        )
        return ReviewCandidate(
            candidate_id=_candidate_id(
                user_id=current_user.id,
                concept_id=state.concept_id,
                review_mode=state.review_mode,
            ),
            concept_id=state.concept_id,
            review_mode=state.review_mode,
            review_state_id=state.id,
            source_review_state_version=state.version,
            language_code=language_code,
            status=status,
            due_at=due_at,
            state=state.state,
            overdue_by_seconds=overdue_by_seconds,
        )


def _validate_state_owner(current_user: CurrentUser, state: ReviewState) -> None:
    if state.user_id != current_user.id:
        raise ReviewCandidateError("ReviewState does not belong to current user")
    if not isinstance(state.review_mode, ReviewMode):
        raise ReviewCandidateError("ReviewState has invalid review_mode")
    if not isinstance(state.state, FSRSState):
        raise ReviewCandidateError("ReviewState has invalid FSRS state")
    if state.state == FSRSState.NEW and (
        state.reps != 0 or state.lapses != 0 or state.elapsed_days != 0 or state.scheduled_days != 0
    ):
        raise ReviewCandidateError("ReviewState has invalid new-state scheduling fields")


def _candidate_status(state: ReviewState, *, due_at: datetime, now: datetime) -> ReviewCandidateStatus:
    if state.state == FSRSState.NEW and state.reps == 0:
        return ReviewCandidateStatus.NEW
    if due_at < now:
        return ReviewCandidateStatus.OVERDUE
    return ReviewCandidateStatus.DUE


def _candidate_id(*, user_id: UUID, concept_id: UUID, review_mode: ReviewMode) -> str:
    return f"{user_id}:{concept_id}:{review_mode.value}"


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ReviewCandidateError(f"{field_name} must be a datetime")
    if value.tzinfo is None:
        raise ReviewCandidateError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)

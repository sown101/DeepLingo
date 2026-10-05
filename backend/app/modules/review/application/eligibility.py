from datetime import UTC, datetime
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.review.domain.models import (
    FSRSState,
    ReviewCandidate,
    ReviewCandidateEligibility,
    ReviewCandidateEligibilityList,
    ReviewCandidateStatus,
    ReviewEligibilityReason,
    ReviewMode,
    ReviewState,
)
from app.modules.review.application.candidates import ReviewCandidateError, ReviewCandidateService


class ReviewEligibilityError(ValueError):
    pass


SUPPORTED_REVIEW_MODES = {
    ReviewMode.CONCEPT_TO_MEANING,
    ReviewMode.MEANING_TO_CONCEPT,
    ReviewMode.AUDIO_TO_TEXT,
    ReviewMode.TEXT_TO_MEANING,
    ReviewMode.PRODUCTION_PROMPT,
}


class ReviewEligibilityService:
    def __init__(
        self,
        *,
        candidates: ReviewCandidateService,
        now: datetime | None = None,
    ):
        self.candidates = candidates
        self.now = now

    def evaluate_collection(
        self,
        current_user: CurrentUser,
        *,
        now: datetime | None = None,
        limit: int = 50,
    ) -> ReviewCandidateEligibilityList:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        candidate_list = self.candidates.list_candidates(current_user, now=trusted_now, limit=limit)
        items = [self.evaluate_candidate(current_user, candidate, now=trusted_now) for candidate in candidate_list.items]
        return ReviewCandidateEligibilityList(
            items=items,
            generated_at=trusted_now,
            metadata={
                "candidate_source": "review_candidate_service",
                "eligibility_persistence": "ephemeral",
                "ordering": "preserves_candidate_neutral_order",
                "ranking": "not_applied",
            },
        )

    def evaluate_for_review_state(
        self,
        current_user: CurrentUser,
        state: ReviewState,
        *,
        now: datetime | None = None,
    ) -> ReviewCandidateEligibility:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        if state.user_id != current_user.id:
            raise ReviewEligibilityError("ReviewCandidate not found for current user")

        reasons = self._state_reasons(state, now=trusted_now)
        if reasons:
            return _eligibility_from_state(state, eligible=False, reasons=reasons)

        try:
            candidate = self.candidates.get_candidate_for_state(current_user, state, now=trusted_now)
        except ReviewCandidateError:
            return _eligibility_from_state(
                state,
                eligible=False,
                reasons=[ReviewEligibilityReason.OTHER_STRUCTURAL_REASON],
            )
        if candidate is None:
            return _eligibility_from_state(
                state,
                eligible=False,
                reasons=[ReviewEligibilityReason.INVALID_REVIEW_STATE],
            )
        return self.evaluate_candidate(current_user, candidate, now=trusted_now)

    def evaluate_for_identity(
        self,
        current_user: CurrentUser,
        *,
        concept_id: UUID,
        review_mode: ReviewMode,
        now: datetime | None = None,
    ) -> ReviewCandidateEligibility:
        state = self.candidates.review_states.get_for_user(
            user_id=current_user.id,
            concept_id=concept_id,
            review_mode=review_mode,
        )
        if state is None:
            raise ReviewEligibilityError("ReviewCandidate not found for current user")
        return self.evaluate_for_review_state(current_user, state, now=now)

    def evaluate_candidate(
        self,
        current_user: CurrentUser,
        candidate: ReviewCandidate,
        *,
        now: datetime | None = None,
    ) -> ReviewCandidateEligibility:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        mode_value = candidate.review_mode.value if isinstance(candidate.review_mode, ReviewMode) else str(candidate.review_mode)
        expected_prefix = f"{current_user.id}:{candidate.concept_id}:{mode_value}"
        if candidate.candidate_id != expected_prefix:
            raise ReviewEligibilityError("ReviewCandidate not found for current user")

        reasons: list[ReviewEligibilityReason] = []
        concept = self.candidates.concepts.get_by_id(candidate.concept_id)
        language_code = None
        if concept is None:
            reasons.append(ReviewEligibilityReason.MISSING_CONCEPT)
        else:
            language_code = (concept.language_code or "").strip().casefold()
            if not language_code:
                reasons.append(ReviewEligibilityReason.INVALID_LANGUAGE)
        if not isinstance(candidate.review_mode, ReviewMode):
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_MODE)
        elif candidate.review_mode not in SUPPORTED_REVIEW_MODES:
            reasons.append(ReviewEligibilityReason.UNSUPPORTED_REVIEW_MODE)
        try:
            due_at = _aware_utc(candidate.due_at, field_name="due_at")
        except ReviewEligibilityError:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
            due_at = None
        if due_at is not None and due_at > trusted_now:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        if candidate.status == ReviewCandidateStatus.OVERDUE and candidate.overdue_by_seconds <= 0:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        if candidate.status in {ReviewCandidateStatus.NEW, ReviewCandidateStatus.DUE} and candidate.overdue_by_seconds != 0:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)

        return ReviewCandidateEligibility(
            candidate_id=candidate.candidate_id,
            concept_id=candidate.concept_id,
            review_mode=candidate.review_mode,
            review_state_id=candidate.review_state_id,
            source_review_state_version=candidate.source_review_state_version,
            language_code=language_code,
            candidate_status=candidate.status,
            eligible=not reasons,
            reasons=reasons,
        )

    def _state_reasons(self, state: ReviewState, *, now: datetime) -> list[ReviewEligibilityReason]:
        reasons: list[ReviewEligibilityReason] = []
        if state.id is None:
            reasons.append(ReviewEligibilityReason.MISSING_REQUIRED_CONTEXT)
        if not isinstance(state.review_mode, ReviewMode):
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_MODE)
        elif state.review_mode not in SUPPORTED_REVIEW_MODES:
            reasons.append(ReviewEligibilityReason.UNSUPPORTED_REVIEW_MODE)
        if not isinstance(state.state, FSRSState):
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        if state.stability < 0 or state.difficulty < 0 or state.elapsed_days < 0 or state.scheduled_days < 0:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        if state.reps < 0 or state.lapses < 0:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        if state.state == FSRSState.NEW and (
            state.reps != 0 or state.lapses != 0 or state.elapsed_days != 0 or state.scheduled_days != 0
        ):
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)
        try:
            due_at = _aware_utc(state.due_at, field_name="due_at")
        except ReviewEligibilityError:
            reasons.append(ReviewEligibilityReason.MISSING_REQUIRED_CONTEXT)
            due_at = None
        if due_at is not None and due_at > now:
            reasons.append(ReviewEligibilityReason.INVALID_REVIEW_STATE)

        concept = self.candidates.concepts.get_by_id(state.concept_id)
        if concept is None:
            reasons.append(ReviewEligibilityReason.MISSING_CONCEPT)
            return _dedupe(reasons)
        language_code = (concept.language_code or "").strip().casefold()
        if not language_code:
            reasons.append(ReviewEligibilityReason.INVALID_LANGUAGE)
        return _dedupe(reasons)


def _eligibility_from_state(
    state: ReviewState,
    *,
    eligible: bool,
    reasons: list[ReviewEligibilityReason],
) -> ReviewCandidateEligibility:
    review_mode = state.review_mode if isinstance(state.review_mode, ReviewMode) else str(state.review_mode)
    review_mode_value = review_mode.value if isinstance(review_mode, ReviewMode) else review_mode
    return ReviewCandidateEligibility(
        candidate_id=f"{state.user_id}:{state.concept_id}:{review_mode_value}",
        concept_id=state.concept_id,
        review_mode=review_mode,
        review_state_id=state.id,
        source_review_state_version=state.version,
        language_code=None,
        candidate_status=None,
        eligible=eligible,
        reasons=_dedupe(reasons),
    )


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ReviewEligibilityError(f"{field_name} must be a datetime")
    if value.tzinfo is None:
        raise ReviewEligibilityError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _dedupe(reasons: list[ReviewEligibilityReason]) -> list[ReviewEligibilityReason]:
    return list(dict.fromkeys(reasons))

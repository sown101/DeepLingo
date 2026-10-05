from datetime import UTC, datetime

from app.modules.identity.contracts import CurrentUser
from app.modules.review.domain.models import (
    ReviewCandidateScore,
    ReviewCandidateScoreList,
    ReviewSelectionRequest,
    ReviewSelectionResult,
    SelectedReviewCandidate,
)
from app.modules.review.application.scoring import ReviewScoringError, ReviewScoringService


REVIEW_SELECTION_POLICY_VERSION = "review-selection-v1"
REVIEW_SELECTION_SOURCE_CANDIDATE_LIMIT = 200


class ReviewSelectionError(ValueError):
    pass


class ReviewSelectionService:
    def __init__(
        self,
        *,
        scoring: ReviewScoringService,
        now: datetime | None = None,
    ):
        self.scoring = scoring
        self.now = now

    def select_for_user(
        self,
        current_user: CurrentUser,
        request: ReviewSelectionRequest | None = None,
        *,
        now: datetime | None = None,
    ) -> ReviewSelectionResult:
        trusted_now = _aware_utc(now or self.now or datetime.now(UTC), field_name="now")
        trusted_request = request or ReviewSelectionRequest()
        try:
            scored = self.scoring.score_collection(
                current_user,
                now=trusted_now,
                limit=REVIEW_SELECTION_SOURCE_CANDIDATE_LIMIT,
            )
        except ReviewScoringError as exc:
            raise ReviewSelectionError(str(exc)) from exc
        return self.select_scored_candidates(scored, trusted_request, generated_at=trusted_now)

    def select_scored_candidates(
        self,
        scored: ReviewCandidateScoreList,
        request: ReviewSelectionRequest | None = None,
        *,
        generated_at: datetime | None = None,
    ) -> ReviewSelectionResult:
        trusted_request = request or ReviewSelectionRequest()
        trusted_now = _aware_utc(generated_at or self.now or scored.generated_at, field_name="generated_at")
        ranked = _rank_candidates(scored.items)
        selected: list[SelectedReviewCandidate] = []
        selected_concepts: set[str] = set()
        seen_candidate_ids: set[str] = set()
        excluded_ineligible = 0
        excluded_missing_score = 0
        excluded_duplicate_candidate = 0
        excluded_duplicate_concept = 0

        for rank_position, candidate_score in enumerate(ranked, start=1):
            if candidate_score.candidate_id in seen_candidate_ids:
                excluded_duplicate_candidate += 1
                continue
            seen_candidate_ids.add(candidate_score.candidate_id)
            if not candidate_score.eligible:
                excluded_ineligible += 1
                continue
            if candidate_score.score is None:
                excluded_missing_score += 1
                continue
            concept_key = str(candidate_score.concept_id)
            if concept_key in selected_concepts:
                excluded_duplicate_concept += 1
                continue
            selected.append(
                SelectedReviewCandidate(
                    candidate_id=candidate_score.candidate_id,
                    concept_id=candidate_score.concept_id,
                    review_mode=candidate_score.review_mode,
                    review_state_id=candidate_score.review_state_id,
                    source_review_state_version=candidate_score.source_review_state_version,
                    language_code=candidate_score.language_code,
                    candidate_status=candidate_score.candidate_status,
                    score=candidate_score.score,
                    rank_position=rank_position,
                    selection_position=len(selected) + 1,
                    selection_reason="Selected by review-selection-v1: score descending, deterministic tie-break, one candidate per concept.",
                    scoring_policy_version=candidate_score.scoring_policy_version,
                    selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
                )
            )
            selected_concepts.add(concept_key)
            if len(selected) >= trusted_request.max_candidates:
                break

        return ReviewSelectionResult(
            selected=selected,
            count=len(selected),
            max_candidates=trusted_request.max_candidates,
            generated_at=trusted_now,
            selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
            metadata={
                "round": "5G-10D",
                "candidate_source": "review_scoring_service",
                "selection_persistence": "ephemeral",
                "ranking": "score_desc_concept_id_asc_review_mode_asc_candidate_id_asc",
                "diversity_policy": "max_one_candidate_per_concept",
                "review_mode_policy": "no_hard_limit_v1",
                "score_source": "ReviewCandidateScore.score",
                "score_mutation": "not_performed",
                "learning_object_selection": "not_performed",
                "activity_generation": "not_performed",
                "session_creation": "not_performed",
                "excluded_ineligible": excluded_ineligible,
                "excluded_missing_score": excluded_missing_score,
                "excluded_duplicate_candidate": excluded_duplicate_candidate,
                "excluded_duplicate_concept": excluded_duplicate_concept,
                "input_count": len(scored.items),
                "eligible_scored_count": sum(1 for item in scored.items if item.eligible and item.score is not None),
            },
        )


def _rank_candidates(items: list[ReviewCandidateScore]) -> list[ReviewCandidateScore]:
    return sorted(
        items,
        key=lambda item: (
            -(item.score if item.eligible and item.score is not None else -1),
            str(item.concept_id),
            item.review_mode.value if hasattr(item.review_mode, "value") else str(item.review_mode),
            item.candidate_id,
        ),
    )


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ReviewSelectionError(f"{field_name} must be a datetime")
    if value.tzinfo is None:
        raise ReviewSelectionError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)

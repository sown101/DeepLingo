"""M1 S5 application policy `quick_review_v1` (assessment-owned rule, data authority M1 boundary).

A Quick review answer is graded and kept like any MCQ Attempt, but its application writes only the
ReviewState: never ConceptMastery or LearnerSkillState. A transition applies only to the exact review
opportunity the question was issued for:

- a question on a due state (review_origin) applies only while the state is still at the version the
  question recorded (`source_review_state_version`);
- a question on a new card applies only while the card still has no state (its first state is created).

Anything else (another tab already answered, the state moved on, an old question reopened) is extra
practice: graded and stored, with no scheduling effect.
"""
from __future__ import annotations

from typing import Any

QUICK_REVIEW_ORIGIN = "quick_review"
QUICK_REVIEW_POLICY_VERSION = "quick_review_v1"


def is_quick_review(session: Any) -> bool:
    goal = getattr(session, "goal", None)
    return (
        getattr(session, "type", None) == "practice" and isinstance(goal, dict)
        and goal.get("origin") == QUICK_REVIEW_ORIGIN
        and goal.get("session_policy_version") == QUICK_REVIEW_POLICY_VERSION
    )


def review_opportunity_open(activity: Any, state: Any) -> bool:
    """True when this answer may change the schedule of `state` (None = no state yet)."""
    if getattr(activity, "review_origin", False):
        expected = getattr(activity, "source_review_state_version", None)
        return (state is not None and expected is not None and state.version == expected
                and str(state.id) == str(getattr(activity, "review_state_id", None)))
    return state is None

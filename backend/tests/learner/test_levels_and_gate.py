"""Level labels, the out-of-level warning and the daily gate (L1a)."""
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.modules.learner.domain.levels import (
    declarable_levels,
    is_above_level,
    is_valid_declared_level,
    level_rank,
    normalize_level,
    scale_for_language,
)
from app.modules.learner.domain.word_targets import (
    BacklogCandidate,
    local_day_start,
    plan_activation,
    resolve_timezone,
    validate_daily_new_limit,
)


def test_each_language_has_its_own_scale_and_never_the_other():
    assert (scale_for_language("en"), scale_for_language("EN-us"), scale_for_language("zh"), scale_for_language("vi")) == (
        "CEFR", "CEFR", "HSK", None)
    assert normalize_level("en", "b1+") == "B1+"
    assert normalize_level("zh", "hsk 4") == "HSK4"
    assert normalize_level("zh", "B1") is None
    assert normalize_level("en", "HSK3") is None
    assert level_rank("en", "A2") < level_rank("en", "A2+") < level_rank("en", "B1")


def test_declared_levels_are_the_languages_declarable_labels_only():
    assert is_valid_declared_level("en", "A2+") and not is_valid_declared_level("en", "C2")
    assert is_valid_declared_level("zh", "hsk3") and not is_valid_declared_level("zh", "HSK7")
    assert declarable_levels("fr") == ()


@pytest.mark.parametrize("language, word, declared, expected", [
    ("en", "B1", "A2", False),   # one band above is fine
    ("en", "B2", "A2", True),    # two bands above warns
    ("en", "B2", "A2+", True),
    ("en", "B1", "A2+", False),
    ("en", "A1", "B2", False),   # easier words never warn
    ("en", "C1", "B1", True),
    ("en", None, "A2", False),   # an unclassified word never warns
    ("en", "B2", None, False),   # an undeclared level never warns
    ("zh", "HSK4", "HSK3", False),
    ("zh", "HSK5", "HSK3", True),
    ("zh", "HSK7", "HSK5", True),
    ("zh", "B2", "HSK3", False),  # scales are never mixed
])
def test_out_of_level_warns_only_for_a_known_word_more_than_one_band_above(language, word, declared, expected):
    assert is_above_level(language, word, declared) is expected


def candidate(n, priority, hours=0):
    return BacklogCandidate(concept_id=UUID(int=n), priority=priority,
                            created_at=datetime(2026, 10, 1, tzinfo=UTC) + timedelta(hours=hours))


def test_the_gate_activates_by_priority_then_age_up_to_the_room_left_today():
    backlog = [candidate(1, 40, 0), candidate(2, 100, 5), candidate(3, 100, 1), candidate(4, 50, 0), candidate(5, 100, 1)]
    picked = plan_activation(backlog, activated_today=0, daily_limit=3)
    assert [item.concept_id.int for item in picked] == [3, 5, 2]  # priority 100: oldest first, then id
    assert [item.concept_id.int for item in plan_activation(backlog, activated_today=2, daily_limit=3)] == [3]
    assert plan_activation(backlog, activated_today=3, daily_limit=3) == []
    assert plan_activation(backlog, activated_today=9, daily_limit=3) == []
    assert plan_activation([], activated_today=0, daily_limit=10) == []


def test_a_candidate_without_a_creation_time_goes_last_within_its_priority():
    backlog = [BacklogCandidate(concept_id=UUID(int=1), priority=50), candidate(2, 50, 3)]
    assert [item.concept_id.int for item in plan_activation(backlog, activated_today=0, daily_limit=2)] == [2, 1]


def test_the_daily_limit_is_between_one_and_fifty():
    assert validate_daily_new_limit(10) == 10
    for bad in (0, 51, -3):
        with pytest.raises(ValueError):
            validate_daily_new_limit(bad)


def test_the_local_day_starts_at_local_midnight_in_the_learners_timezone():
    now = datetime(2026, 10, 25, 20, 30, tzinfo=UTC)  # 03:30 on 26 Oct in Ho Chi Minh City
    assert local_day_start(now, "Asia/Ho_Chi_Minh") == datetime(2026, 10, 25, 17, 0, tzinfo=UTC)
    assert local_day_start(now, "UTC") == datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    assert local_day_start(now, "Not/AZone") == datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    assert resolve_timezone(None).key == "UTC"

"""L1a: Quick review builds its new words from the learner's active targets after the daily gate."""
from unittest.mock import Mock
from uuid import uuid4

from app.bootstrap.wiring.learning import _ActiveTargets
from tests.learning.test_quick_review import USER, batch, concept, make_service


def test_the_gate_runs_before_each_batch_with_the_learners_language():
    word = concept("rely on", "To trust.")
    service, sessions = make_service(saved=[word], concepts=[word])
    service.activation = Mock()
    service.start(USER)
    service.activation.activate_for_today.assert_called_once_with(USER, "en")
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(word.id)]


def test_a_failing_gate_never_stops_the_review_of_what_is_already_there():
    word = concept("rely on", "To trust.")
    service, sessions = make_service(saved=[word], concepts=[word])
    service.activation = Mock()
    service.activation.activate_for_today.side_effect = RuntimeError("database unavailable")
    service.start(USER)
    assert len(batch(sessions)["items"]) == 1


def test_the_preview_also_runs_the_gate_once():
    word = concept("rely on", "To trust.")
    service, _ = make_service(saved=[word], concepts=[word])
    service.activation = Mock()
    service.preview(USER)
    service.activation.activate_for_today.assert_called_once()


def test_new_words_are_the_active_targets_highest_priority_then_oldest_activation_first():
    low, high, tie_a, tie_b = (uuid4() for _ in range(4))
    rows = [
        {"concept_id": str(low), "priority": 50, "activated_at": "2026-10-02T01:00:00+00:00"},
        {"concept_id": str(tie_b), "priority": 100, "activated_at": "2026-10-02T03:00:00+00:00"},
        {"concept_id": str(high), "priority": 100, "activated_at": "2026-10-02T02:00:00+00:00"},
        {"concept_id": str(tie_a), "priority": 100, "activated_at": "2026-10-02T03:00:00+00:00"},
    ]
    targets = Mock()
    targets.list_for_user.return_value = rows
    ordered = _ActiveTargets(targets).list_for_user(uuid4())
    targets.list_for_user.assert_called_once()
    assert targets.list_for_user.call_args.kwargs == {"status": "active"}
    expected_tie = sorted([str(tie_a), str(tie_b)])
    assert [row["concept_id"] for row in ordered] == [str(high), *expected_tie, str(low)]

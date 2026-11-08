"""Stored pronunciation results hold numbers and weak words, and a storage failure never reaches the learner."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from app.modules.learning.application.speaking_activity import pronunciation_progress, record_pronunciation


def result(score, weak=()):
    words = [SimpleNamespace(word=word, accuracy=40) for word in weak] + [SimpleNamespace(word="fine", accuracy=95)]
    return SimpleNamespace(scores=SimpleNamespace(pronunciation=score, accuracy=score, fluency=score), words=words)


def test_a_practice_is_stored_as_averages_and_weak_words_only():
    store, user = Mock(), uuid4()
    record_pronunciation(store, user, language_code="en", source="jam", results=[result(80, ["ship"]), result(60, ["ship", "sheep"])])
    store.record.assert_called_once_with(user, language_code="en", source="jam", pronunciation=70.0, accuracy=70.0,
                                         fluency=70.0, weak_words=["ship", "sheep"])


def test_nothing_is_stored_without_results_and_a_failure_is_swallowed():
    store = Mock()
    record_pronunciation(store, uuid4(), language_code="en", source="jam", results=[])
    store.record.assert_not_called()
    store.record.side_effect = RuntimeError("table missing")
    record_pronunciation(store, uuid4(), language_code="en", source="jam", results=[result(80)])


def test_progress_is_grouped_by_day_with_the_most_often_weak_words_first():
    rows = [{"occurred_at": "2026-11-01T01:00:00Z", "pronunciation": 60, "accuracy": 60, "fluency": 60, "weak_words": ["a", "b"]},
            {"occurred_at": "2026-11-01T02:00:00Z", "pronunciation": 80, "accuracy": 80, "fluency": 80, "weak_words": ["b"]},
            {"occurred_at": "2026-11-02T02:00:00Z", "pronunciation": 90, "accuracy": 90, "fluency": 90, "weak_words": []}]
    view = pronunciation_progress(rows)
    assert [(day["date"], day["pronunciation"], day["sessions"]) for day in view["days"]] == [("2026-11-01", 70.0, 2), ("2026-11-02", 90.0, 1)]
    assert view["weak_words"] == ["b", "a"]

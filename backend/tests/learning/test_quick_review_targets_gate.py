"""Every intentional save is reviewable, without a daily activation gate."""
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.bootstrap.wiring.learning import _ActiveTargets
from app.modules.learning.application.quick_review import DueReviewCard
from tests.learning.test_quick_review import USER, batch, concept, make_service


@pytest.mark.parametrize("preview", [False, True])
def test_building_a_batch_never_activates_targets(preview):
    word = concept("rely on", "To trust.")
    service, sessions = make_service(saved=[word], concepts=[word])
    activation = service.activation = Mock()
    if preview:
        assert service.preview(USER).new_count == 1
        sessions.start_or_resume_quick_review_session.assert_not_called()
    else:
        service.start(USER)
        assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(word.id)]
    activation.activate_for_today.assert_not_called()


def target(word, *, status="active", explicit=True, day=1, priority=100):
    return {"concept_id": str(word.id), "status": status, "explicit": explicit,
            "created_at": f"2026-10-{day:02d}T00:00:00+00:00", "priority": priority}


def test_every_intentional_save_including_legacy_backlog_is_newest_first():
    words = [concept(f"word{i}", f"Meaning {i}.") for i in range(12)]
    targets = Mock()
    targets.list_for_user.return_value = [
        target(word, day=i + 1, priority=1000 - i, status="backlog" if i % 2 else "active")
        for i, word in enumerate(words)]
    service, sessions = make_service(concepts=words)
    service.saved = _ActiveTargets(targets)
    service.start(USER, size=20)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(word.id) for word in reversed(words)]
    targets.list_for_user.assert_called_once_with(USER.id)


@pytest.mark.parametrize("due", [False, True])
def test_lookup_only_suspended_known_and_other_language_words_are_excluded(due):
    keep = concept("rely on", "To trust.")
    lookup = concept("give in", "To surrender.")
    paused = concept("go on", "To continue.")
    known = concept("put off", "To delay.")
    chinese = concept("依靠", "To rely on.", language="zh")
    words = [keep, lookup, paused, known, chinese]
    targets = Mock()
    targets.list_for_user.return_value = [target(keep, status="backlog"), target(lookup, explicit=False),
                                          target(paused, status="suspended"), target(known), target(chinese)]
    cards = [DueReviewCard(uuid4(), word.id, 1) for word in words] if due else []
    service, sessions = make_service(concepts=words, known=[known.id], due=cards)
    service.saved = _ActiveTargets(targets)
    service.start(USER)
    assert [item["concept_id"] for item in batch(sessions)["items"]] == [str(keep.id)]


def test_due_cards_stay_before_the_most_recent_new_save():
    due = concept("put off", "To delay.")
    new = concept("rely on", "To trust.")
    targets = Mock()
    targets.list_for_user.return_value = [target(due, status="backlog"), target(new, day=2)]
    card = DueReviewCard(uuid4(), due.id, 3)
    service, sessions = make_service(concepts=[due, new], due=[card], scheduled=[due.id])
    service.saved = _ActiveTargets(targets)
    service.start(USER)
    items = batch(sessions)["items"]
    assert [item["concept_id"] for item in items] == [str(due.id), str(new.id)]
    assert items[0]["review_state_id"] == str(card.review_state_id)


def test_an_unsaved_due_lookup_is_excluded():
    word = concept("rely on", "To trust.")
    service, sessions = make_service(concepts=[word], due=[DueReviewCard(uuid4(), word.id, 1)])
    service.saved.list_for_user.return_value = []
    service.start(USER)
    assert batch(sessions)["items"] == []

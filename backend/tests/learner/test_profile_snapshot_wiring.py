from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learner import get_learner_model_service
from app.bootstrap.wiring.learner_profile import Grammar, Signals, Usage, Vocabulary, DeclaredLevel
from app.bootstrap.wiring.learner_profile import get_learner_profile_snapshot_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.domain.agent_signals import SignalKind
from app.modules.learner.domain.profile_snapshot import LearnerProfileSnapshot, VocabularySection

USER = CurrentUser(id=uuid4())


def _signal(kind, code, count=1, language="en"):
    return SimpleNamespace(kind=kind, code=code, usage_count=count, language_code=language)


class _Signals:
    def __init__(self, consent, rows):
        self.consent, self.rows = consent, rows

    def has_consent(self, user_id):
        return self.consent

    def signals(self, user_id):
        return SimpleNamespace(signals=self.rows)


def test_signals_are_empty_without_consent_even_when_some_were_stored():
    rows = [_signal(SignalKind.ERROR_TYPE, "articles", 4)]
    section = Signals(_Signals(False, rows)).signals(USER, "en")
    assert (section.error_kinds, section.interests, section.goals) == ((), (), ())


def test_signals_keep_the_language_order_by_use_and_a_small_cap():
    rows = [_signal(SignalKind.ERROR_TYPE, code, count) for code, count in
            [("articles", 1), ("prepositions", 9), ("word_order", 9), ("pronouns", 3), ("plural_forms", 2),
             ("conjunctions", 2), ("word_choice", 1)]]
    rows += [_signal(SignalKind.TOPIC, "travel"), _signal(SignalKind.GOAL, "exam"),
             _signal(SignalKind.ERROR_TYPE, "measure_words", 50, language="zh")]
    section = Signals(_Signals(True, rows)).signals(USER, "en")
    assert section.error_kinds == ("prepositions", "word_order", "pronouns", "conjunctions", "plural_forms")
    assert section.interests == ("travel",) and section.goals == ("exam",)


def test_usage_counts_words_by_rung_and_leaves_suspended_words_out():
    class Targets:
        def list_for_user(self, user_id, *, language_code=None, status=None):
            assert language_code == "en"
            return [{"rung": 1, "status": "active"}, {"rung": 1, "status": "backlog"}, {"rung": 4, "status": "active"},
                    {"rung": None, "status": "active"}, {"rung": 3, "status": "suspended"}]

    assert Usage(Targets()).words_by_rung(USER, "en") == {1: 2, 4: 1, 0: 1}


def test_the_vocabulary_of_another_language_is_not_used():
    views = [SimpleNamespace(language_code="zh", known_words=9, library_words=20, is_estimate=True)]
    coverage = SimpleNamespace(vocabulary=lambda user: views)
    assert Vocabulary(coverage).vocabulary(USER, "en") is None
    assert Vocabulary(coverage).vocabulary(USER, "zh") == VocabularySection(known_words=9, library_words=20)


def test_the_declared_level_is_read_for_the_asked_language():
    store = Mock()
    store.get_by_language_for_user.return_value = SimpleNamespace(declared_level="B1")
    assert DeclaredLevel(store).declared_level(USER, "en") == "B1"
    store.get_by_language_for_user.assert_called_once_with(user_id=USER.id, language_code="en")
    store.get_by_language_for_user.return_value = None
    assert DeclaredLevel(store).declared_level(USER, "en") is None


class _Catalog:
    def __init__(self, language="en"):
        self.language = language

    def catalog(self, user, level=None):
        if level is None:
            return {"language": self.language, "levels": ["A1", "A2"]}
        points = {"A1": [{"correct_count": 2, "incorrect_count": 0}, {"correct_count": 0, "incorrect_count": 0}],
                  "A2": [{"correct_count": 0, "incorrect_count": 1}]}[level]
        return {"points": points}


def test_grammar_counts_points_practised_at_least_once_across_levels():
    section = Grammar(_Catalog()).grammar_summary(USER, "en")
    assert (section.practised_points, section.total_points, section.practised_by_level) == (2, 3, {"A1": 1, "A2": 1})


def test_grammar_of_a_language_the_learner_is_not_learning_is_unavailable():
    assert Grammar(_Catalog(language="zh")).grammar_summary(USER, "en") is None


@pytest.fixture
def api():
    verifier = Mock()
    verifier.verify.side_effect = lambda token: USER
    snapshots = Mock()
    snapshots.snapshot.side_effect = lambda user, language: LearnerProfileSnapshot(
        language_code=language, unavailable=("review",)).with_version()
    model = Mock()
    model.get_language_profile.return_value = SimpleNamespace(learning_language="en")
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_learner_profile_snapshot_service] = lambda: snapshots
    app.dependency_overrides[get_learner_model_service] = lambda: model
    try:
        yield SimpleNamespace(client=TestClient(app), headers={"Authorization": "Bearer owner.test.jwt"},
                              snapshots=snapshots, model=model)
    finally:
        app.dependency_overrides.clear()


URL = "/api/v1/v3/learner/me/profile-snapshot"


def test_the_snapshot_route_needs_a_signed_in_learner(api):
    assert api.client.get(URL).status_code == 401


def test_the_snapshot_defaults_to_the_learning_language_and_ignores_an_identity_query(api):
    body = api.client.get(f"{URL}?user_id={uuid4()}", headers=api.headers).json()
    assert body["language_code"] == "en" and body["unavailable"] == ["review"] and len(body["version"]) == 16
    assert api.snapshots.snapshot.call_args.args[0] == USER


def test_the_snapshot_can_be_asked_for_another_language(api):
    assert api.client.get(f"{URL}?language=zh", headers=api.headers).json()["language_code"] == "zh"


def test_a_malformed_language_is_rejected_and_a_missing_profile_is_a_conflict(api):
    assert api.client.get(f"{URL}?language=EN;drop", headers=api.headers).status_code == 422
    api.model.get_language_profile.return_value = SimpleNamespace(learning_language=None)
    response = api.client.get(URL, headers=api.headers)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "language_profile_required"

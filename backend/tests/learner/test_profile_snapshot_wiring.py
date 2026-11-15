from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4


from app.bootstrap.wiring.learner_profile import Grammar, Signals, Usage, Vocabulary, DeclaredLevel
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.domain.agent_signals import SignalKind
from app.modules.learner.domain.profile_snapshot import VocabularySection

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
    """The practice module's grammar overview: banks exist for one language only."""

    def __init__(self, language="en"):
        self.language = language

    def overview(self, user_id, language, level=None):
        if language != self.language:
            return {"levels": [], "points": []}
        if level is None:
            return {"levels": ["A1", "A2"], "points": []}
        points = {"A1": [{"attempts": 2}, {"attempts": 0}], "A2": [{"attempts": 1}]}[level]
        return {"levels": ["A1", "A2"], "points": points}


def test_grammar_counts_points_practised_at_least_once_across_levels():
    section = Grammar(_Catalog()).grammar_summary(USER, "en")
    assert (section.practised_points, section.total_points, section.practised_by_level) == (2, 3, {"A1": 1, "A2": 1})


def test_grammar_of_a_language_without_approved_banks_is_unavailable():
    assert Grammar(_Catalog(language="zh")).grammar_summary(USER, "en") is None

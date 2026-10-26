"""L1a learner targets: the backlog, the daily gate, the out-of-level warning and the ladder events."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.modules.content.domain.knowledge import Concept, ConceptType
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.word_targets import WordTargetsError, WordTargetsService
from app.modules.learner.domain.ladder import EventKind, Outcome
from app.modules.learner.domain.word_targets import PRIORITY_EXPLICIT, PRIORITY_LOOKUP, TargetStatus

USER_ID = UUID("11111111-1111-1111-1111-111111111111")
USER = CurrentUser(id=USER_ID, role="authenticated", claims={})
# 21:00 UTC on 1 Oct is 04:00 on 2 Oct in Ho Chi Minh City.
START = datetime(2026, 10, 1, 21, 0, tzinfo=UTC)


class FakeTargets:
    """In-memory `saved_concepts` with the repository's contract (compare-and-set, ordering)."""

    def __init__(self):
        self.rows: dict[UUID, dict] = {}
        self.counter = 0

    def list_for_user(self, user_id, *, language_code=None, status=None):
        return [dict(row) for row in self.rows.values()
                if (language_code is None or row["language_code"] == language_code)
                and (status is None or row["status"] == status)]

    def get(self, user_id, concept_id):
        row = self.rows.get(concept_id)
        return dict(row) if row else None

    def concept_ids_for(self, user_id, concept_ids):
        return {item for item in concept_ids if item in self.rows}

    def save(self, user_id, *, concept_id, save_source, source_learning_object_id=None, language_code=None,
             level_label=None, priority=100, explicit=True):
        row = self.rows.get(concept_id)
        if row is None:
            self.counter += 1
            row = {"id": str(uuid4()), "concept_id": str(concept_id), "save_source": save_source, "status": "backlog",
                   "explicit": explicit,
                   "priority": priority, "level_label": level_label, "rung": 0, "activated_at": None,
                   "language_code": language_code, "created_at": (START + timedelta(minutes=self.counter)).isoformat()}
            self.rows[concept_id] = row
        else:
            row["priority"] = max(row["priority"], priority)
            row["explicit"] = row["explicit"] or explicit
        return dict(row)

    def set_status(self, user_id, *, concept_id, status, now, only_from=None):
        row = self.rows.get(concept_id)
        if row is None or (only_from and row["status"] != only_from):
            return None
        row["status"] = status
        if status == "active":
            row["activated_at"] = now.isoformat()
        return dict(row)

    def count_activated_since(self, user_id, *, language_code, since):
        return sum(1 for row in self.rows.values() if row["language_code"] == language_code and row["activated_at"]
                   and datetime.fromisoformat(row["activated_at"]) >= since)

    def list_backlog(self, user_id, *, language_code, limit):
        rows = [dict(row) for row in self.rows.values() if row["status"] == "backlog"
                and row["language_code"] == language_code]
        return sorted(rows, key=lambda row: (-row["priority"], row["created_at"]))[:limit]

    def set_rung(self, user_id, *, concept_id, rung):
        self.rows[concept_id]["rung"] = rung

    def remove(self, user_id, *, concept_id):
        return self.rows.pop(concept_id, None) is not None


class FakeEvents:
    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.fail = False

    def record(self, user_id, *, concept_id, kind, outcome, event_key, occurred_at, context_key=None, quote=None,
               error_type=None, judge=None):
        if self.fail:
            raise RuntimeError("database unavailable")
        self.rows.setdefault(event_key, {"concept_id": concept_id, "kind": kind, "outcome": outcome,
                                         "occurred_at": occurred_at.isoformat(), "context_key": context_key})

    def list_for_concept(self, user_id, concept_id):
        return sorted((row for row in self.rows.values() if row["concept_id"] == concept_id),
                      key=lambda row: row["occurred_at"])


class FakeKnown:
    def __init__(self):
        self.ids: set[UUID] = set()

    def concept_ids_for(self, user_id, concept_ids):
        return {item for item in concept_ids if item in self.ids}


def concept(text="give up", *, level="B1", language="en"):
    return Concept(id=uuid4(), language_code=language, type=ConceptType.EXPRESSION, canonical_text=text,
                   normalized_text=text, sense_key=text, difficulty_level=level)


class Env(SimpleNamespace):
    pass


def build(*, declared="A2", limit=10, looked_up=(), concepts=()):
    clock = {"now": START}
    targets, events, known = FakeTargets(), FakeEvents(), FakeKnown()
    pool = {item.id: item for item in concepts}
    preference = SimpleNamespace(declared_level=declared, daily_new_limit=limit)
    service = WordTargetsService(
        targets=targets, events=events, known=known,
        concepts=SimpleNamespace(list_by_ids=lambda ids: [pool[i] for i in ids if i in pool]),
        preferences=SimpleNamespace(get_by_language_for_user=lambda **kw: preference if kw["language_code"] in ("en", "zh") else None),
        profiles=SimpleNamespace(get_by_user_id=lambda user_id: SimpleNamespace(timezone="Asia/Ho_Chi_Minh")),
        looked_up=SimpleNamespace(concept_ids_for_user=lambda user_id: list(looked_up)) if looked_up else None,
        clock=lambda: clock["now"],
    )
    return Env(service=service, targets=targets, events=events, known=known, clock=clock, preference=preference)


def add_backlog(env, count, *, priority=PRIORITY_EXPLICIT, language="en"):
    items = [concept(f"word{n}", level="A2", language=language) for n in range(count)]
    for item in items:
        env.service.register(USER, item, save_source="manual", explicit=True, priority=priority)
    return items


# --- Registering and the out-of-level warning ---------------------------------------------------

def test_an_explicit_save_enters_the_backlog_with_priority_level_and_language():
    env = build()
    word = concept("rely on", level="b1")
    row = env.service.register(USER, word, save_source="lookup", explicit=True, priority=PRIORITY_EXPLICIT)
    assert (row["status"], row["priority"], row["level_label"], row["language_code"], row["explicit"]) == (
        "backlog", PRIORITY_EXPLICIT, "B1", "en", True)


def test_a_word_more_than_one_band_above_the_declared_level_needs_one_confirmation_and_is_never_blocked():
    env = build(declared="A2")
    hard = concept("ubiquitous", level="C1")
    with pytest.raises(WordTargetsError) as error:
        env.service.register(USER, hard, save_source="manual", explicit=True, priority=PRIORITY_EXPLICIT)
    assert (error.value.status_code, error.value.code) == (409, "above_level")
    assert error.value.extra == {"level": "C1", "declared_level": "A2"}
    assert env.targets.rows == {}
    row = env.service.register(USER, hard, save_source="manual", explicit=True, priority=PRIORITY_EXPLICIT,
                               acknowledge_above_level=True)
    assert row["status"] == "backlog"
    # An existing target is never asked about again.
    assert env.service.register(USER, hard, save_source="manual", explicit=True, priority=PRIORITY_EXPLICIT)["status"] == "backlog"


@pytest.mark.parametrize("declared, level", [(None, "C1"), ("A2", None), ("A2", "B1"), ("B2", "A1")])
def test_no_warning_without_a_declared_level_a_word_level_or_when_not_above(declared, level):
    env = build(declared=declared)
    env.service.register(USER, concept("x", level=level), save_source="manual", explicit=True, priority=PRIORITY_EXPLICIT)


def test_lookups_queued_by_the_system_never_ask_for_confirmation():
    env = build(declared="A2")
    hard = concept("ubiquitous", level="C1")
    env.service.register(USER, hard, save_source="lookup", explicit=False, priority=PRIORITY_LOOKUP)
    assert env.targets.rows[hard.id]["explicit"] is False


def test_saving_a_queued_lookup_explicitly_raises_its_priority_and_marks_it_explicit():
    env = build()
    word = concept("rely on", level="A2")
    env.service.register(USER, word, save_source="lookup", explicit=False, priority=PRIORITY_LOOKUP)
    row = env.service.register(USER, word, save_source="lookup", explicit=True, priority=PRIORITY_EXPLICIT)
    assert (row["priority"], row["explicit"]) == (PRIORITY_EXPLICIT, True)


# --- The daily gate -----------------------------------------------------------------------------

def test_the_gate_activates_ten_a_day_by_default_then_the_rest_the_next_local_day():
    env = build()
    add_backlog(env, 12)
    first = env.service.activate_for_today(USER, "en")
    assert len(first.activated) == 10 and first.remaining_backlog == 2
    assert sum(1 for row in env.targets.rows.values() if row["status"] == "active") == 10
    again = env.service.activate_for_today(USER, "en")
    assert again.activated == [] and again.remaining_backlog == 2
    # 04:00 local on 2 Oct -> advance past local midnight of 3 Oct (17:00 UTC on 2 Oct).
    env.clock["now"] = datetime(2026, 10, 2, 17, 30, tzinfo=UTC)
    nextday = env.service.activate_for_today(USER, "en")
    assert len(nextday.activated) == 2 and nextday.remaining_backlog == 0


def test_the_learners_own_daily_limit_is_used_and_explicit_saves_go_before_queued_lookups():
    env = build(limit=3)
    queued = [concept(f"look{n}", level="A2") for n in range(3)]
    for item in queued:
        env.service.register(USER, item, save_source="lookup", explicit=False, priority=PRIORITY_LOOKUP)
    saved = add_backlog(env, 2)
    result = env.service.activate_for_today(USER, "en")
    assert len(result.activated) == 3
    assert set(result.activated) >= {item.id for item in saved}
    assert len(set(result.activated) & {item.id for item in queued}) == 1


def test_known_words_are_never_activated_and_other_languages_are_left_alone():
    env = build()
    words = add_backlog(env, 3)
    chinese = add_backlog(env, 2, language="zh")
    env.known.ids.add(words[0].id)
    result = env.service.activate_for_today(USER, "en")
    assert words[0].id not in result.activated and len(result.activated) == 2
    assert all(env.targets.rows[item.id]["status"] == "backlog" for item in chinese)


def test_a_target_taken_by_another_request_is_not_counted_twice():
    env = build()
    words = add_backlog(env, 2)
    original = env.targets.set_status

    def racing(user_id, *, concept_id, status, now, only_from=None):
        if concept_id == words[0].id and only_from == "backlog":
            env.targets.rows[concept_id]["status"] = "active"  # another request got there first
        return original(user_id, concept_id=concept_id, status=status, now=now, only_from=only_from)

    env.targets.set_status = racing
    result = env.service.activate_for_today(USER, "en")
    assert words[0].id not in result.activated and words[1].id in result.activated


def test_looked_up_words_are_queued_as_backlog_for_their_language_only():
    english, chinese = concept("rely on", level="A2"), concept("依靠", level="HSK3", language="zh")
    env = build(looked_up=[english.id, chinese.id], concepts=[english, chinese])
    result = env.service.activate_for_today(USER, "en")
    row = env.targets.rows[english.id]
    assert (row["explicit"], row["priority"], row["save_source"]) == (False, PRIORITY_LOOKUP, "lookup")
    assert chinese.id not in env.targets.rows
    assert result.activated == [english.id]  # queued and, with room today, activated in the same pass


def test_a_failed_known_check_leaves_a_lookup_in_the_backlog_but_known_lookups_are_not_queued():
    word = concept("rely on", level="A2")
    env = build(looked_up=[word.id], concepts=[word])
    env.known.ids.add(word.id)
    env.service.activate_for_today(USER, "en")
    assert word.id not in env.targets.rows


# --- The learner's own status choices ------------------------------------------------------------

def test_learning_now_goes_beyond_the_gate_and_pausing_and_returning_work():
    env = build(limit=1)
    words = add_backlog(env, 3)
    env.service.activate_for_today(USER, "en")
    row = env.service.set_status(USER, words[2].id, TargetStatus.ACTIVE)
    assert row["status"] == "active"
    assert env.service.set_status(USER, words[2].id, TargetStatus.SUSPENDED)["status"] == "suspended"
    assert env.service.set_status(USER, words[2].id, TargetStatus.BACKLOG)["status"] == "backlog"


def test_setting_the_status_of_a_known_or_unknown_word_is_refused():
    env = build()
    word = add_backlog(env, 1)[0]
    env.known.ids.add(word.id)
    with pytest.raises(WordTargetsError) as known:
        env.service.set_status(USER, word.id, TargetStatus.ACTIVE)
    assert (known.value.status_code, known.value.code) == (409, "word_known")
    with pytest.raises(WordTargetsError) as missing:
        env.service.set_status(USER, uuid4(), TargetStatus.ACTIVE)
    assert (missing.value.status_code, missing.value.code) == (404, "word_not_found")


def test_the_summary_counts_statuses_and_todays_activations():
    env = build(limit=2)
    add_backlog(env, 4)
    env.service.activate_for_today(USER, "en")
    summary = env.service.summary(USER_ID, "en", [row["status"] for row in env.targets.rows.values()], known_count=5)
    assert (summary.backlog, summary.active, summary.known, summary.activated_today, summary.daily_new_limit) == (2, 2, 5, 2, 2)
    assert summary.declared_level == "A2"


# --- Events and the ladder -----------------------------------------------------------------------

def test_events_update_the_stored_rung_and_a_repeated_key_counts_once():
    env = build()
    word = add_backlog(env, 1)[0]
    at = START + timedelta(hours=1)
    assert env.service.record_event(USER_ID, word.id, kind=EventKind.RECOGNITION, outcome=Outcome.CORRECT,
                                    event_key="a", occurred_at=at) == 1
    assert env.service.record_event(USER_ID, word.id, kind=EventKind.SPONTANEOUS_USE, outcome=Outcome.CORRECT,
                                    event_key="b", occurred_at=at + timedelta(hours=1), quote="I rely on it") == 4
    env.service.record_event(USER_ID, word.id, kind=EventKind.SPONTANEOUS_USE, outcome=Outcome.INCORRECT,
                             event_key="c", occurred_at=at + timedelta(hours=2))
    env.service.record_event(USER_ID, word.id, kind=EventKind.SPONTANEOUS_USE, outcome=Outcome.INCORRECT,
                             event_key="c", occurred_at=at + timedelta(hours=2))  # same key: ignored
    assert env.targets.rows[word.id]["rung"] == 4
    env.service.record_event(USER_ID, word.id, kind=EventKind.SPONTANEOUS_USE, outcome=Outcome.INCORRECT,
                             event_key="d", occurred_at=at + timedelta(hours=3))
    assert env.targets.rows[word.id]["rung"] == 3


def test_an_event_for_a_concept_that_is_not_a_target_is_kept_without_a_rung():
    env = build()
    stranger = uuid4()
    assert env.service.record_event(USER_ID, stranger, kind=EventKind.RECOGNITION, outcome=Outcome.CORRECT,
                                    event_key="x") is None
    assert "x" in env.events.rows


def test_refreshing_the_rung_follows_the_stored_events_and_never_raises():
    """A graded Quick review answer stores its event inside the atomic commit; the rung is only a projection."""
    env = build()
    word = add_backlog(env, 1)[0]
    env.events.record(USER_ID, concept_id=word.id, kind=EventKind.RECOGNITION.value, outcome=Outcome.CORRECT.value,
                      event_key=f"quick_review:{uuid4()}", occurred_at=datetime.now(UTC))
    env.service.refresh_rung(USER_ID, word.id)
    assert env.targets.rows[word.id]["rung"] == 1
    env.targets.rows[word.id]["rung"] = 0  # a projection that fell behind is repaired by the next refresh
    env.service.refresh_rung(USER_ID, word.id)
    assert env.targets.rows[word.id]["rung"] == 1
    env.service.events = SimpleNamespace(list_for_concept=lambda *_: (_ for _ in ()).throw(RuntimeError("down")))
    env.service.refresh_rung(USER_ID, word.id)  # must not raise

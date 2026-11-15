"""What the learner has done, summed from the learning log and the review states (PRD 8.10, TARGET_DESIGN section 8).

Pure arithmetic over rows of one learner. The same rows in, the same numbers out; nothing here reads a store or
writes a result.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict

WINDOW_DAYS = 365
GRADED_OUTCOMES = frozenset({"correct", "incorrect", "partial"})
MAX_WEAK_WORDS = 10
WEEKS_SHOWN = 26
REGION_KINDS = frozenset({"dictation", "shadowing", "region_question"})
CARD_STATES = ("new", "learning", "review", "relearning")


@dataclass(frozen=True)
class LogRow:
    """The columns of one log row that progress reads."""
    language_code: str
    kind: str
    outcome: str
    occurred_at: datetime
    item_type: str | None = None
    item_id: str | None = None
    source_type: str | None = None
    source_id: str | None = None
    seconds: int | None = None


@dataclass(frozen=True)
class PronunciationRow:
    """One scored practice: the average Azure scores of its turns and the words that were weak. Completeness and
    prosody are empty for rows from before they were kept and for languages Azure does not score them in."""
    occurred_at: datetime
    pronunciation: float | None = None
    accuracy: float | None = None
    fluency: float | None = None
    completeness: float | None = None
    prosody: float | None = None
    weak_words: tuple[str, ...] = ()


@dataclass(frozen=True)
class CardRow:
    language_code: str
    state: str
    due_at: datetime | None


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StreakView(_View):
    current: int
    longest: int
    active_days: int


class HeatDay(_View):
    date: date
    count: int


class DeckProgress(_View):
    language_code: str
    total: int
    due: int
    new: int
    learning: int
    review: int
    relearning: int


class KindAccuracy(_View):
    kind: str
    attempts: int
    correct: int
    accuracy: float  # percent of attempts that were correct


class PronunciationDay(_View):
    """Average of each score over the practices of one day; a score nobody recorded that day is None."""
    date: date
    pronunciation: float | None
    accuracy: float | None
    fluency: float | None
    completeness: float | None
    prosody: float | None
    sessions: int


class GrammarProgress(_View):
    learned: int
    done_correctly: int


class SpeakingWeek(_View):
    week_start: date  # the Monday
    minutes: float


class SpeakingProgress(_View):
    sessions: int
    minutes: float
    weeks: list[SpeakingWeek]  # the last weeks that have speaking time, oldest first


class ProgressView(_View):
    language: str | None  # the filter; None means every language
    languages: list[str]  # the languages the learner studies, for the filter
    utc_offset_minutes: int
    window_days: int
    streak: StreakView
    heatmap: list[HeatDay]  # days with at least one log row, oldest first
    cards: list[DeckProgress]
    accuracy: list[KindAccuracy]
    pronunciation: list[PronunciationDay]  # oldest first
    weak_words: list[str]  # the words most often weak, most frequent first
    grammar: GrammarProgress
    regions_completed: int
    speaking: SpeakingProgress


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _streaks(days: set[date], today: date) -> tuple[int, int]:
    """Current: consecutive days ending today, or yesterday when today has nothing yet. Longest: the best run."""
    current, cursor = 0, today if today in days else today - timedelta(days=1)
    while cursor in days:
        current, cursor = current + 1, cursor - timedelta(days=1)
    longest = run = 0
    previous: date | None = None
    for day in sorted(days):
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest, previous = max(longest, run), day
    return current, longest


def _mean(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return round(sum(present) / len(present), 1) if present else None


def build_progress(rows: list[LogRow], cards: list[CardRow], languages: list[str], *, language: str | None,
                   now: datetime, utc_offset_minutes: int,
                   pronunciation: list[PronunciationRow] | tuple[PronunciationRow, ...] = ()) -> ProgressView:
    offset, now = timedelta(minutes=utc_offset_minutes), as_utc(now)
    today = (now + offset).date()
    first = today - timedelta(days=WINDOW_DAYS - 1)

    def local_day(value: datetime) -> date:
        return (as_utc(value) + offset).date()

    rows = [row for row in rows if first <= local_day(row.occurred_at) <= today]
    per_day = Counter(local_day(row.occurred_at) for row in rows)
    current, longest = _streaks(set(per_day), today)

    graded: dict[str, list[LogRow]] = defaultdict(list)
    for row in rows:
        if row.outcome in GRADED_OUTCOMES:
            graded[row.kind].append(row)
    accuracy = []
    for kind, items in sorted(graded.items()):
        correct = sum(item.outcome == "correct" for item in items)
        accuracy.append(KindAccuracy(kind=kind, attempts=len(items), correct=correct,
                                     accuracy=round(100 * correct / len(items), 1)))

    def points(kind: str, outcome: str | None = None) -> set[tuple[str, str]]:
        return {(row.language_code, row.item_id) for row in rows
                if row.kind == kind and row.item_type == "grammar_point" and row.item_id
                and outcome in (None, row.outcome)}

    sessions = [row for row in rows if row.kind == "speaking_session"]
    week_seconds: Counter = Counter()
    for row in sessions:
        day = local_day(row.occurred_at)
        week_seconds[day - timedelta(days=day.weekday())] += row.seconds or 0

    by_day: dict[date, list[PronunciationRow]] = defaultdict(list)
    weak: Counter = Counter()
    for item in pronunciation:
        if first <= local_day(item.occurred_at) <= today:
            by_day[local_day(item.occurred_at)].append(item)
            weak.update(item.weak_words)
    decks: dict[str, Counter] = defaultdict(Counter)
    for card in cards:
        deck = decks[card.language_code]
        deck["total"] += 1
        deck[card.state if card.state in CARD_STATES else "new"] += 1
        if card.due_at is not None and as_utc(card.due_at) <= now:
            deck["due"] += 1
    return ProgressView(
        language=language,
        languages=languages,
        utc_offset_minutes=utc_offset_minutes,
        window_days=WINDOW_DAYS,
        streak=StreakView(current=current, longest=longest, active_days=len(per_day)),
        heatmap=[HeatDay(date=day, count=count) for day, count in sorted(per_day.items())],
        cards=[DeckProgress(language_code=code, total=deck["total"], due=deck["due"], new=deck["new"],
                            learning=deck["learning"], review=deck["review"], relearning=deck["relearning"])
               for code, deck in sorted(decks.items())],
        accuracy=accuracy,
        pronunciation=[PronunciationDay(date=day, pronunciation=_mean([i.pronunciation for i in items]),
                                        accuracy=_mean([i.accuracy for i in items]),
                                        fluency=_mean([i.fluency for i in items]),
                                        completeness=_mean([i.completeness for i in items]),
                                        prosody=_mean([i.prosody for i in items]), sessions=len(items))
                       for day, items in sorted(by_day.items())],
        weak_words=[word for word, _ in sorted(weak.items(), key=lambda pair: (-pair[1], pair[0]))[:MAX_WEAK_WORDS]],
        grammar=GrammarProgress(learned=len(points("grammar_lesson")),
                                done_correctly=len(points("grammar_exercise", "correct"))),
        regions_completed=len({(row.language_code, row.source_id) for row in rows
                               if row.source_type == "video_region" and row.source_id and row.kind in REGION_KINDS}),
        speaking=SpeakingProgress(sessions=len(sessions),
                                  minutes=round(sum(row.seconds or 0 for row in sessions) / 60, 1),
                                  weeks=[SpeakingWeek(week_start=week, minutes=round(seconds / 60, 1))
                                         for week, seconds in sorted(week_seconds.items())[-WEEKS_SHOWN:]]),
    )

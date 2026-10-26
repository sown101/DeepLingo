"""M1 S4 practice log values: what the learner practised in one Library video.

Practice only. These summaries feed later turns of the companion and the learner's own history;
they never become Attempts, Evidence, mastery, skills or review scheduling. Dictation is re-checked
here against the server's transcript with the same rules as the web panel (words, or characters in
unspaced languages; case and punctuation ignored); the client's own result is never trusted.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any
from uuid import UUID

from app.modules.learning.domain.speaking import primary_language

UNSPACED_LANGUAGES = frozenset({"zh", "ja", "th"})
MAX_ANSWER_CHARS = 600
MAX_MISSED_WORDS = 5
MAX_LOOKUP_CHARS = 40
RECENT_EVENTS = 5
# M1 S7: a session is a run of practice in one video with no pause longer than this.
SESSION_GAP = timedelta(minutes=30)
MAX_SUMMARY_LOOKUPS = 5

_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")


class PracticeKind(str, Enum):
    DICTATION_CHECKED = "dictation_checked"
    SHADOWING_ATTEMPTED = "shadowing_attempted"
    WORD_LOOKUP = "word_lookup"
    REGION_QUESTION_ANSWERED = "region_question_answered"  # M1 S6, server-checked
    # M1 S7: session boundaries and companion activity, for the summary and the pilot measurement.
    REGION_OPENED = "region_opened"
    SESSION_SUMMARIZED = "session_summarized"
    COMPANION_TURN = "companion_turn"  # no sentence when no part was chosen yet


# What the companion reads back as "recent practice"; boundaries and its own turns are not practice.
COMPANION_VISIBLE_KINDS = (
    PracticeKind.DICTATION_CHECKED, PracticeKind.SHADOWING_ATTEMPTED, PracticeKind.WORD_LOOKUP,
    PracticeKind.REGION_QUESTION_ANSWERED,
)
TOOL_KINDS = frozenset({
    PracticeKind.DICTATION_CHECKED, PracticeKind.SHADOWING_ATTEMPTED, PracticeKind.REGION_QUESTION_ANSWERED,
})


class PracticeOrigin(str, Enum):
    OBSERVED = "observed"  # the server saw or recomputed it
    INFERRED = "inferred"  # a model's summary: a hypothesis, never a fact


@dataclass(frozen=True)
class PracticeEvent:
    id: UUID
    user_id: UUID
    library_item_id: UUID
    kind: PracticeKind
    origin: PracticeOrigin
    transcript_id: UUID | None
    segment_id: UUID | None
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


def is_unspaced(language_code: str) -> bool:
    return primary_language(language_code) in UNSPACED_LANGUAGES


def dictation_tokens(text: str, unspaced: bool) -> list[str]:
    """Words to write: whole words, or single letters/digits in unspaced languages."""
    if unspaced:
        return [char for char in text if char.isalnum()]
    return _WORD.findall(text)


def _normalize(token: str) -> str:
    return unicodedata.normalize("NFKC", token).casefold().replace("’", "'")


def dictation_diff(expected: list[str], answered: list[str]) -> list[tuple[str, str | None, str | None]]:
    """(kind, expected, answered) items: correct, wrong, missing or extra (LCS alignment, as on the web)."""
    a, b = [_normalize(token) for token in expected], [_normalize(token) for token in answered]
    table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            table[i][j] = table[i + 1][j + 1] + 1 if a[i] == b[j] else max(table[i + 1][j], table[i][j + 1])
    items: list[tuple[str, str | None, str | None]] = []
    i = j = 0
    while i < len(a) or j < len(b):
        if i < len(a) and j < len(b) and a[i] == b[j]:
            items.append(("correct", expected[i], answered[j]))
            i, j = i + 1, j + 1
        elif i < len(a) and j < len(b) and table[i + 1][j + 1] == table[i][j]:
            items.append(("wrong", expected[i], answered[j]))
            i, j = i + 1, j + 1
        elif j < len(b) and (i >= len(a) or table[i][j + 1] >= table[i + 1][j]):
            items.append(("extra", None, answered[j]))
            j += 1
        else:
            items.append(("missing", expected[i], None))
            i += 1
    return items


def dictation_summary(reference: str, answer: str, *, unspaced: bool, level: str, hint_shown: bool) -> dict[str, Any]:
    """The stored summary of one checked answer: counts and a few missed words, never the answer."""
    expected = dictation_tokens(reference, unspaced)
    items = dictation_diff(expected, dictation_tokens(answer[:MAX_ANSWER_CHARS], unspaced))
    missed = [token for kind, token, _ in items if kind in ("missing", "wrong") and token]
    return {
        "total": len(expected),
        "correct": sum(1 for kind, _, _ in items if kind == "correct"),
        "missed": list(dict.fromkeys(missed))[:MAX_MISSED_WORDS],
        "extra": sum(1 for kind, _, _ in items if kind == "extra"),
        "level": level,
        # Reported by the client, kept as such: the server cannot see whether a hint was open.
        "client_reported": {"hint_shown": hint_shown},
    }


def practice_line(event: PracticeEvent, ref: str | None) -> str | None:
    """One bounded, factual line for the companion prompt; None for events it should not see."""
    if event.origin != PracticeOrigin.OBSERVED:
        return None
    where = ref or "another part of the video"
    payload = event.payload
    if event.kind == PracticeKind.DICTATION_CHECKED:
        missed = ", ".join(str(word) for word in payload.get("missed", [])[:MAX_MISSED_WORDS])
        line = f"dictation of {where}: {payload.get('correct', 0)} of {payload.get('total', 0)} right"
        return f"{line}; missed: {missed}" if missed else line
    if event.kind == PracticeKind.SHADOWING_ATTEMPTED:
        return f"shadowing of {where}"
    if event.kind == PracticeKind.WORD_LOOKUP and payload.get("text"):
        return f'looked up "{str(payload["text"])[:MAX_LOOKUP_CHARS]}" in {where}'
    if event.kind == PracticeKind.REGION_QUESTION_ANSWERED and isinstance(payload.get("correct"), bool):
        result = "right" if payload["correct"] else "wrong"
        return f"comprehension question answered from {where}: {result}"
    return None


def current_session(events: list[PracticeEvent], *, now: datetime) -> list[PracticeEvent]:
    """The events of the session still going on: oldest first, no gap over SESSION_GAP, after the
    last summary. Empty when the learner has not practised in the last SESSION_GAP."""
    ordered = sorted((event for event in events if event.created_at is not None), key=lambda event: event.created_at)
    session: list[PracticeEvent] = []
    following = now
    for event in reversed(ordered):
        if event.kind == PracticeKind.SESSION_SUMMARIZED or following - event.created_at > SESSION_GAP:
            break
        session.append(event)
        following = event.created_at
    return list(reversed(session))


def session_counts(events: list[PracticeEvent]) -> dict[str, Any]:
    """What one session practised, from server-observed events only (bounded, no learner text
    beyond looked-up words)."""
    observed = [event for event in events if event.origin == PracticeOrigin.OBSERVED]

    def of(kind: PracticeKind) -> list[PracticeEvent]:
        return [event for event in observed if event.kind == kind]

    dictation = of(PracticeKind.DICTATION_CHECKED)
    answers = of(PracticeKind.REGION_QUESTION_ANSWERED)
    lookups = [str(event.payload.get("text", ""))[:MAX_LOOKUP_CHARS] for event in of(PracticeKind.WORD_LOOKUP)]
    counts = {
        "dictation_sentences": len({event.segment_id for event in dictation}),
        "dictation_checks": len(dictation),
        "dictation_words_right": sum(int(event.payload.get("correct", 0)) for event in dictation),
        "dictation_words_total": sum(int(event.payload.get("total", 0)) for event in dictation),
        "dictation_hints": sum(1 for event in dictation
                               if (event.payload.get("client_reported") or {}).get("hint_shown") is True),
        "shadowing_sentences": len({event.segment_id for event in of(PracticeKind.SHADOWING_ATTEMPTED)}),
        "questions_answered": len(answers),
        "questions_right": sum(1 for event in answers if event.payload.get("correct") is True),
        "lookups": len(lookups),
        "looked_up": list(dict.fromkeys(text for text in lookups if text))[:MAX_SUMMARY_LOOKUPS],
        "companion_turns": len(of(PracticeKind.COMPANION_TURN)),
        "parts_opened": len(of(PracticeKind.REGION_OPENED)),
    }
    # The pilot's "went all the way": a tool used or three companion turns, then this summary.
    counts["completed"] = any(event.kind in TOOL_KINDS for event in observed) or counts["companion_turns"] >= 3
    return counts

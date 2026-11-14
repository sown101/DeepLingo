"""Proactive scaffolding (PRD 8.10, TARGET_DESIGN §7): the agent helps when the learner hesitates.

After the agent asks a question, a stall is five seconds of silence, an utterance of fillers only ("um", "嗯"),
or the learner saying they cannot say it. Each stall raises the hint one step: 1 a guiding question and words,
2 adds a sentence frame, 3 adds a model answer. At most three steps per question; when the learner really
answers, the ladder goes back to 0. The Hint button climbs the same ladder. No clock is read directly, so tests
drive time with a fake clock.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from app.modules.learning.domain.realtime import filler_only, says_stuck

SILENCE_SECONDS = 5.0
MAX_LEVEL = 3


def asks_question(text: str) -> bool:
    """The agent's turn ends by asking the learner something."""
    tail = " ".join(text.split())[-3:]
    return any(mark in tail for mark in ("?", "？", "吗", "呢"))


class Scaffolding:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic, silence_seconds: float = SILENCE_SECONDS):
        self.clock = clock
        self.silence_seconds = silence_seconds
        self.level = 0  # the highest hint step reached for the current question
        self.waiting_since: float | None = None
        self.auto_hints = 0

    def agent_turn(self, text: str) -> None:
        """The agent finished speaking. A question, or any turn while a hint is still climbing, starts the silence
        timer; the ladder itself is kept until the learner really answers."""
        self.waiting_since = self.clock() if asks_question(text) or 0 < self.level < MAX_LEVEL else None

    def pause(self) -> None:
        """Someone is speaking (the learner, or the agent answering a cue): no stall is measured meanwhile."""
        self.waiting_since = None

    def learner_said(self, text: str, language_code: str) -> int | None:
        """The learner's utterance ended. Fillers or "I can't say it" raise the hint (returned); a real answer
        resets the ladder."""
        if filler_only(text, language_code) or says_stuck(text, language_code):
            return self._raise()
        self.level, self.waiting_since = 0, None
        return None

    def tick(self) -> int | None:
        """Called often while the session runs: a hint step when the silence after a question has lasted."""
        if self.waiting_since is None or self.clock() - self.waiting_since < self.silence_seconds:
            return None
        return self._raise()

    def tapped(self) -> int:
        """The learner pressed Hint: one step up the same ladder (it stays at the top)."""
        self.level = min(self.level + 1, MAX_LEVEL)
        self.waiting_since = None
        return self.level

    def _raise(self) -> int | None:
        if self.level >= MAX_LEVEL:
            self.waiting_since = None
            return None
        self.level += 1
        self.auto_hints += 1
        # The next stall is measured from now: another five seconds of silence raises the hint again.
        self.waiting_since = self.clock()
        return self.level

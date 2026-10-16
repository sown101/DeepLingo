"""Realtime voice companion rules (ADR-022): limits and the post-turn transcript checks.

Speech in a realtime session cannot be validated before the learner hears it, so the server checks
each companion transcript after the turn and ends the session on a breach. Nothing here touches
learner state.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.learning.domain.companion import reply_in_learning_script
from app.modules.learning.domain.speaking import primary_language

INPUT_SAMPLE_RATE = 16_000
MAX_FRAME_BYTES = INPUT_SAMPLE_RATE * 2  # at most one second of 16-bit mono audio per client frame


@dataclass(frozen=True)
class RealtimeLimits:
    max_session_seconds: int = 600
    daily_seconds_per_learner: int = 1800
    max_concurrent_sessions: int = 3
    end_of_turn_silence_ms: int = 1500


_CJK = re.compile(r"[一-鿿㐀-䶿]")
_GRADING = re.compile(
    r"\b(score|scores|grade|graded|points?|mastery|mastered|level up)\b|\b\d+\s*/\s*10\b|\bout of (10|ten)\b"
    r"|满分|分数|得分|打分", re.IGNORECASE)


def transcript_breach(reply: str, language_code: str) -> str | None:
    """A stable code when a companion utterance breaks the realtime policy, else None."""
    text = " ".join(reply.split())
    if not text:
        return None
    if _GRADING.search(text):
        return "grading_claim"
    if not reply_in_learning_script(text):
        return "support_language"
    is_chinese = primary_language(language_code) == "zh"
    if is_chinese and not _CJK.search(text):
        return "wrong_language"
    if not is_chinese and _CJK.search(text):
        return "wrong_language"
    return None


def valid_audio_frame(frame: bytes) -> bool:
    """16-bit little-endian mono PCM: whole samples, bounded size."""
    return 0 < len(frame) <= MAX_FRAME_BYTES and len(frame) % 2 == 0
